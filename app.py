"""FITTAU - studio management system (Flask).

Run locally:   python app.py
Run on a PaaS: point the WSGI server at  app:app

All the pages (routes) are in this file; the business rules are in the other modules:
subscriptions.py, trainings.py, staff.py, reports.py, users.py. Database access is in db.py.
"""
from datetime import timedelta

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

import clock
import config
import db
import reports
import security
import staff
import subscriptions
import trainings
import users
from errors import RuleError
from formtools import parse_date, parse_int, parse_money

app = Flask(__name__)
app.config.from_object(config)
db.init_app(app)
app.before_request(security.check_csrf)
app.jinja_env.globals.update(csrf_token=security.csrf_token, studio=config.STUDIO_NAME)


# ===========================================================================
# Template helpers and error pages
# ===========================================================================
@app.context_processor
def inject_user():
    return {"role": session.get("role"), "user_name": session.get("name"), "now_text": clock.now()}


@app.template_filter("money")
def money(value):
    return "{:,.2f}".format(float(value or 0))

@app.template_filter("dmy")
def dmy(value):
    return clock.to_date(value).strftime("%d/%m/%Y")

@app.template_filter("longdate")
def longdate(value):
    d = clock.to_date(value)
    return "%s, %s" % (clock.WEEKDAY_NAMES[clock.weekday_number(d)], d.strftime("%d/%m/%Y"))

@app.template_filter("hm")
def hm(value):
    return clock.to_time(value).strftime("%H:%M")

@app.template_filter("dayname")
def dayname(number):
    return clock.WEEKDAY_NAMES[number]


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error, "description", "")), 400

@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", code=403, message="This page is not available for your account."), 403

@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="We could not find this page."), 404

@app.errorhandler(500)
def server_error(error):
    return render_template("error.html", code=500,
                           message="Something went wrong. Please try again."), 500


# ===========================================================================
# Everybody: home, login, logout, registration
# ===========================================================================
@app.route("/")
def home():
    role = session.get("role")
    if role == "manager":
        return redirect(url_for("manager_dashboard"))
    if role == "trainee":
        return redirect(url_for("trainee_dashboard"))
    return render_template("home.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user, role = users.find_user(email)
        if user is None or user["password"] != password:
            flash("Incorrect email or password.", "error")
            return render_template("login.html", email=email)
        if role == "manager":
            security.login_user("manager", user["m_id"], user["full_name"])
            return redirect(url_for("manager_dashboard"))
        security.login_user("trainee", user["trainee_id"], user["full_name"])
        if not user["manager_approval"]:
            flash("Your registration is waiting for manager approval. You will be able to buy a "
                  "subscription as soon as a manager approves your account.", "info")
        return redirect(url_for("trainee_dashboard"))
    return render_template("login.html", email="")


@app.route("/logout", methods=["POST"])
def logout():
    security.logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        try:
            users.create_trainee(request.form)
        except RuleError as error:
            flash(str(error), "error")
            return render_template("register.html", form=request.form)
        flash("Thank you for registering! A manager has to approve your account before you can "
              "buy a subscription. You can log in now.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", form={})


# ===========================================================================
# Trainee pages (/trainee/...)
# ===========================================================================
@app.route("/trainee/")
@security.trainee_required
def trainee_dashboard():
    return render_template("trainee/dashboard.html", trainee=g.trainee, status=g.status,
                           reason=security.inactive_reason(g.status))


@app.route("/trainee/declaration", methods=["POST"])
@security.trainee_required
def sign_declaration():
    db.execute("UPDATE Trainees SET h_declaration = TRUE WHERE trainee_id = %s", (g.trainee["trainee_id"],))
    flash("Thank you - your health declaration is signed.", "success")
    return redirect(url_for("trainee_dashboard"))


# ---------------------------------------------------------------------------
# Subscription
# ---------------------------------------------------------------------------
@app.route("/trainee/subscription")
@security.trainee_required
def subscription():
    plans = db.fetch_all("SELECT * FROM Subscription ORDER BY dur_month")
    purchases = subscriptions.purchases_of(g.trainee["trainee_id"])
    return render_template("trainee/subscription.html", plans=plans, status=g.status,
                           trainee=g.trainee, history=list(reversed(purchases)))


@app.route("/trainee/subscription/buy", methods=["POST"])
@security.trainee_required
def buy_subscription():
    sub_name = request.form.get("sub_name", "")
    try:
        if not g.trainee["manager_approval"]:
            raise RuleError("Your registration is still waiting for manager approval, "
                            "so you cannot buy a subscription yet.")
        if request.form.get("confirm") != "1":              # step 1: show the price and dates
            plan, period = subscriptions.preview_period(g.trainee["trainee_id"], sub_name, clock.now())
            return render_template("trainee/confirm_purchase.html", plan=plan, period=period)
        period = subscriptions.buy(g.trainee["trainee_id"], sub_name, clock.now(),      # step 2: pay
                                   parse_money(request.form.get("confirmed_price")))
    except RuleError as error:
        flash(str(error), "error")
        return redirect(url_for("subscription"))
    flash("Payment of %.2f received. Your %s subscription is valid from %s to %s."
          % (period["charge"], sub_name, period["start"].strftime("%d/%m/%Y"),
             period["last_day"].strftime("%d/%m/%Y")), "success")
    return redirect(url_for("subscription"))


# ---------------------------------------------------------------------------
# Schedule and registration
# ---------------------------------------------------------------------------
@app.route("/trainee/schedule")
@security.active_required
def schedule():
    now = clock.now()
    window_end = now + timedelta(days=config.REGISTRATION_WINDOW_DAYS)
    rows = [t for t in trainings.list_trainings(now.date(), window_end.date(), g.trainee["trainee_id"])
            if now < t["start"] <= window_end]
    full_weeks, free_used = trainings.quota_hints(g.trainee["trainee_id"], rows)
    for t in rows:
        t["note"], t["can_register"] = describe_for_trainee(t, full_weeks, free_used)
    # filters (GET parameters) - applied after the quota notes, which need the whole window
    f = {"kind": request.args.get("kind", ""), "type": request.args.get("type", ""),
         "trainer": request.args.get("trainer", type=int), "day": request.args.get("day", type=int),
         "time": request.args.get("time", ""), "open": request.args.get("open") == "1"}
    options = {"types": sorted({t["type_name"] for t in rows if t["is_spec"]}),
               "trainers": sorted({(t["trainer_name"], t["trainer_id"]) for t in rows})}
    shown = [t for t in rows if matches_filters(t, f)]
    days = {}
    for t in shown:
        days.setdefault(t["t_date"], []).append(t)
    filtered = any(f.values())
    return render_template("trainee/schedule.html", days=days, window_end=window_end, f=f, options=options,
                           filtered=filtered, shown=len(shown), total=len(rows),
                           weekday_names=clock.WEEKDAY_NAMES, config=config)


def matches_filters(t, f):
    hour = t["start"].hour
    if f["kind"] == "regular" and t["is_spec"]:
        return False
    if f["kind"] == "special" and not t["is_spec"]:
        return False
    if f["type"] and t["type_name"] != f["type"]:
        return False
    if f["trainer"] and t["trainer_id"] != f["trainer"]:
        return False
    if f["day"] and clock.weekday_number(t["t_date"]) != f["day"]:
        return False
    if f["time"] == "morning" and hour >= 12:
        return False
    if f["time"] == "noon" and not 12 <= hour < 17:
        return False
    if f["time"] == "evening" and hour < 17:
        return False
    if f["open"] and not t["can_register"]:
        return False
    return True


def describe_for_trainee(t, full_weeks, free_used):
    """Text next to a training and whether the register button is shown."""
    if t["my_state"] == "registered":
        return "You are registered", False
    if t["my_state"] == "cancelled":
        return "Cancelled - cannot register again", False
    if t["free"] <= 0:
        return "Full", False
    if t["is_spec"]:
        month = clock.month_start(t["t_date"])
        if free_used.get(month, 0) >= config.FREE_SPECIAL_PER_MONTH:
            return "Extra payment: %.2f" % t["extra_price"], True
        return "Free (%d of %d used this month)" % (free_used.get(month, 0), config.FREE_SPECIAL_PER_MONTH), True
    if clock.week_start(t["t_date"]) in full_weeks:
        return "Weekly limit of %d regular trainings reached" % config.MAX_REGULAR_PER_WEEK, False
    return "", True


@app.route("/trainee/register", methods=["POST"])
@security.active_required
def register_training():
    slot_id = request.form.get("slot_id", type=int)
    t_date = parse_date(request.form.get("t_date"))
    confirmed = parse_money(request.form.get("confirmed_price"))
    try:
        if slot_id is None or t_date is None:
            raise RuleError("Training not found.")
        result = trainings.register(g.trainee["trainee_id"], slot_id, t_date, clock.now(), confirmed)
    except RuleError as error:
        flash(str(error), "error")
        return redirect(url_for("schedule"))
    if not result["done"]:                              # a paid registration: ask for approval first
        return render_template("trainee/confirm_payment.html", training=result["training"],
                               price=result["price"])
    t = result["training"]
    flash("You are registered to %s on %s at %s%s." % (
        t["type_name"] or "the regular training", t["t_date"].strftime("%d/%m/%Y"),
        t["start"].strftime("%H:%M"),
        (" - payment of %.2f received" % result["price"]) if result["price"] else ""), "success")
    return redirect(url_for("my_trainings"))


@app.route("/trainee/my-trainings")
@security.active_required
def my_trainings():
    now = clock.now()
    rows = trainings.my_registrations(g.trainee["trainee_id"])
    for r in rows:
        r["can_cancel"] = (not r["my_canceled"]) and r["start"] > now
        r["state"] = "Cancelled" if r["my_canceled"] else ("Upcoming" if r["start"] > now else "Done")
    upcoming = sorted([r for r in rows if r["state"] == "Upcoming"], key=lambda r: r["start"])
    others = [r for r in rows if r["state"] != "Upcoming"]
    return render_template("trainee/my_trainings.html", upcoming=upcoming, others=others)


@app.route("/trainee/cancel", methods=["POST"])
@security.active_required
def cancel_registration():
    slot_id = request.form.get("slot_id", type=int)
    t_date = parse_date(request.form.get("t_date"))
    try:
        if slot_id is None or t_date is None:
            raise RuleError("Registration not found.")
        paid = trainings.cancel(g.trainee["trainee_id"], slot_id, t_date, clock.now())
    except RuleError as error:
        flash(str(error), "error")
    else:
        flash("The registration was cancelled." +
              (" The payment of %.2f for it is not refunded." % paid if paid else ""), "success")
    return redirect(url_for("my_trainings"))


# ===========================================================================
# Manager pages (/manager/...) - every route is protected by @security.manager_required
# ===========================================================================
@app.route("/manager/")
@security.manager_required
def manager_dashboard():
    now = clock.now()
    return render_template("manager/dashboard.html", k=reports.kpis(now), reports=reports.REPORTS)


# ---------------------------------------------------------------------------
# Users and subscribers
# ---------------------------------------------------------------------------
@app.route("/manager/approvals")
@security.manager_required
def approvals():
    pending = [t for t in subscriptions.all_trainees_with_status(clock.today())
               if t["status"]["state"] == "pending"]
    return render_template("manager/approvals.html", pending=sorted(pending, key=lambda t: t["reg_date"]))


@app.route("/manager/approvals/approve", methods=["POST"])
@security.manager_required
def approve():
    try:
        staff.approve_trainee(request.form.get("trainee_id", ""))
        flash("The trainee was approved and can now buy a subscription.", "success")
    except RuleError as error:
        flash(str(error), "error")
    return redirect(url_for("approvals"))


@app.route("/manager/subscribers")
@security.manager_required
def subscribers():
    selected = request.args.get("show", "all")
    query = request.args.get("q", "").strip().lower()
    rows = subscriptions.all_trainees_with_status(clock.today())
    counts = {"all": len(rows)}
    for key in ("active", "inactive", "pending"):
        counts[key] = len([t for t in rows if subscriber_group(t) == key])
    rows = [t for t in rows if (selected == "all" or subscriber_group(t) == selected)
            and (not query or query in t["full_name"].lower() or query in t["email"].lower()
                 or query in t["trainee_id"])]
    return render_template("manager/subscribers.html", rows=rows, selected=selected, q=query, counts=counts)


def subscriber_group(trainee):
    state = trainee["status"]["state"]
    return "active" if state == "active" else ("pending" if state == "pending" else "inactive")


@app.route("/manager/subscribers/<trainee_id>")
@security.manager_required
def subscriber(trainee_id):
    trainee, status = subscriptions.status_for(trainee_id, clock.today())
    if trainee is None:
        abort(404)
    return render_template("manager/subscriber.html", t=trainee, status=status,
                           purchases=list(reversed(subscriptions.purchases_of(trainee_id))),
                           regs=trainings.my_registrations(trainee_id), now=clock.now())


# ---------------------------------------------------------------------------
# Trainers
# ---------------------------------------------------------------------------
@app.route("/manager/trainers", methods=["GET", "POST"])
@security.manager_required
def trainers():
    today = clock.today()
    if request.method == "POST":                                   # add a trainer
        form = request.form
        try:
            staff.add_trainer(form.get("trainer_id", "").strip(), form.get("full_name", ""),
                              form.get("phone_num", ""), parse_date(form.get("b_date")),
                              form.getlist("qualifications"))
            flash("Trainer added.", "success")
            return redirect(url_for("trainers"))
        except RuleError as error:
            flash(str(error), "error")
    return render_template("manager/trainers.html", trainers=staff.list_trainers(today),
                           types=staff.list_types(), form=request.form)


@app.route("/manager/trainers/<trainer_id>", methods=["GET", "POST"])
@security.manager_required
def trainer(trainer_id):
    now = clock.now()
    t = staff.get_trainer(trainer_id, now.date())
    if t is None:
        abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "qualifications":
                staff.set_qualifications(trainer_id, request.form.getlist("qualifications"), now)
                flash("Qualifications updated.", "success")
            elif action == "remove":
                staff.remove_trainer(trainer_id, now.date())
                flash("%s was removed from the studio. Past data is kept; trainings already assigned "
                      "stay as planned unless you replace the trainer." % t["full_name"], "success")
        except RuleError as error:
            flash(str(error), "error")
        return redirect(url_for("trainer", trainer_id=trainer_id))
    upcoming = [x for x in trainings.list_trainings(now.date(), now.date() + timedelta(days=60))
                if x["trainer_id"] == trainer_id and x["start"] > now]
    return render_template("manager/trainer.html", t=t, types=staff.list_types(), upcoming=upcoming)


# ---------------------------------------------------------------------------
# Special training types
# ---------------------------------------------------------------------------
@app.route("/manager/types", methods=["GET", "POST"])
@security.manager_required
def types():
    now = clock.now()
    if request.method == "POST":
        form = request.form
        values = (parse_int(form.get("difficulty")), parse_int(form.get("max_p")), parse_money(form.get("price")))
        try:
            if None in values:
                raise RuleError("Difficulty, maximum participants and price must be numbers.")
            if form.get("action") == "create":
                staff.create_type(form.get("name"), *values)
                flash("Training type created. Qualify trainers for it so it can be scheduled.", "success")
            else:
                staff.update_type(form.get("name"), *values, now)
                flash("Training type updated.", "success")
        except RuleError as error:
            flash(str(error), "error")
        return redirect(url_for("types"))
    return render_template("manager/types.html", types=staff.list_types())


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------
@app.route("/manager/trainings")
@security.manager_required
def manager_schedule():
    now = clock.now()
    date_from = parse_date(request.args.get("from")) or now.date()
    date_to = parse_date(request.args.get("to")) or date_from + timedelta(days=13)
    rows = trainings.list_trainings(date_from, date_to)
    for r in rows:
        r["editable"] = r["start"] > now
    return render_template("manager/trainings.html", rows=rows, date_from=date_from, date_to=date_to, now=now)


@app.route("/manager/trainings/new", methods=["GET", "POST"])
@security.manager_required
def new_training():
    now = clock.now()
    if request.method == "POST":
        form = request.form
        try:
            staff.schedule_training(session["user_id"], form.get("slot_id", type=int),
                                    parse_date(form.get("t_date")), form.get("trainer_id", ""),
                                    form.get("type_name") or None, now)
            flash("The training was added to the schedule.", "success")
            return redirect(url_for("manager_schedule", **{"from": form.get("t_date"), "to": form.get("t_date")}))
        except RuleError as error:
            flash(str(error), "error")
    trainers_list = staff.active_trainers(now.date())
    qualified = {t["trainer_id"]: t["qualifications"] for t in trainers_list}
    return render_template("manager/training_new.html", slots=staff.list_slots(), trainers=trainers_list,
                           types=staff.list_types(), qualified=qualified, form=request.form,
                           weekday_names=clock.WEEKDAY_NAMES, today=now.date())


@app.route("/manager/trainings/<int:slot_id>/<t_date>", methods=["GET", "POST"])
@security.manager_required
def edit_training(slot_id, t_date):
    now = clock.now()
    day = parse_date(t_date)
    training = trainings.get_training(slot_id, day) if day else None
    if training is None:
        abort(404)
    if request.method == "POST":
        try:
            staff.update_training(session["user_id"], slot_id, day, request.form.get("trainer_id", ""),
                                  request.form.get("type_name") or None, now)
            flash("The training was updated.", "success")
            return redirect(url_for("manager_schedule", **{"from": t_date, "to": t_date}))
        except RuleError as error:
            flash(str(error), "error")
    trainers_list = staff.active_trainers(now.date())
    # keep the currently assigned trainer in the list even if he was removed since
    current = staff.get_trainer(training["trainer_id"], now.date())
    if current and not current["active"]:
        trainers_list.append(current)
    return render_template("manager/training_edit.html", t=training, trainers=trainers_list,
                           types=staff.list_types(), qualified={x["trainer_id"]: x["qualifications"] for x in trainers_list},
                           editable=training["start"] > now)


# ---------------------------------------------------------------------------
# Subscription prices
# ---------------------------------------------------------------------------
@app.route("/manager/prices", methods=["GET", "POST"])
@security.manager_required
def prices():
    if request.method == "POST":
        price = parse_money(request.form.get("price"))
        try:
            if price is None:
                raise RuleError("The price must be a number.")
            staff.update_price(request.form.get("sub_name", ""), price)
            flash("The price was updated. Payments that were already made do not change.", "success")
        except RuleError as error:
            flash(str(error), "error")
        return redirect(url_for("prices"))
    return render_template("manager/prices.html", plans=db.fetch_all("SELECT * FROM Subscription ORDER BY dur_month"))


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
@app.route("/manager/reports")
@security.manager_required
def report_index():
    return render_template("manager/reports.html", k=reports.kpis(clock.now()), reports=reports.REPORTS)


@app.route("/manager/reports/<key>")
@security.manager_required
def report(key):
    if key not in reports.REPORTS:
        abort(404)
    definition = reports.REPORTS[key]
    rows = reports.load(key, clock.now())
    top = max([float(r[definition["bar"]] or 0) for r in rows] or [0]) if definition["bar"] else 0
    return render_template("manager/report.html", key=key, d=definition, rows=rows, top=top,
                           reports=reports.REPORTS, now=clock.now())


if __name__ == "__main__":
    app.run(debug=True)

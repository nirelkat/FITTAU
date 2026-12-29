"""FITTAU - subscriptions: periods, status ("active" or not) and purchases.

Rules from the guidelines
  * A trainee is ACTIVE when a health declaration is signed AND a paid period
    covers today.
  * Buying with no unfinished period starts the new period today; otherwise it
    starts right after the last paid period ends.
  * Only a trainee approved by a manager may buy a subscription.
"""
from datetime import timedelta

import clock
import db
from errors import RuleError


def build_periods(purchases):
    """Turn purchases into paid periods.

    `purchases`: rows with date_time, sub_name, dur_month.
    Returns a list of dicts: plan, start (first day), end (day AFTER the last day).
    """
    periods = []
    last_end = None
    for p in sorted(purchases, key=lambda row: row["date_time"]):
        bought_on = clock.to_date(p["date_time"])
        start = bought_on
        if last_end is not None and last_end > bought_on:
            start = last_end                       # previous period still running / booked
        end = clock.add_months(start, p["dur_month"])
        periods.append({"plan": p["sub_name"], "start": start, "end": end,
                        "last_day": end - timedelta(days=1)})
        last_end = end
    return periods


def status_of(trainee, purchases, today):
    """Subscription status of one trainee.

    state is one of: pending, no_declaration, active, expired, none.
    """
    periods = build_periods(purchases)
    current = next((p for p in periods if p["start"] <= today < p["end"]), None)
    upcoming = [p for p in periods if p["start"] > today]
    if not trainee["manager_approval"]:
        state = "pending"
    elif not trainee["h_declaration"]:
        state = "no_declaration"
    elif current:
        state = "active"
    elif periods:
        state = "expired"
    else:
        state = "none"
    return {
        "state": state,
        "active": state == "active",
        "current": current,
        "upcoming": upcoming,
        "paid_until": periods[-1]["last_day"] if periods else None,
        "periods": periods,
    }


PURCHASES_SQL = """
SELECT P.trainee_id, P.sub_name, P.date_time, P.charge, S.dur_month
FROM Purchases AS P
JOIN Subscription AS S ON S.sub_name = P.sub_name
"""


def purchases_of(trainee_id, cur=None):
    sql = PURCHASES_SQL + " WHERE P.trainee_id = %s ORDER BY P.date_time"
    if cur is None:
        return db.fetch_all(sql, (trainee_id,))
    cur.execute(sql, (trainee_id,))
    return cur.fetchall()


def status_for(trainee_id, today=None, cur=None):
    """Load a trainee and compute the status. Returns (trainee_row, status) or (None, None)."""
    today = today or clock.today()
    sql = "SELECT * FROM Trainees WHERE trainee_id = %s"
    if cur is None:
        trainee = db.fetch_one(sql, (trainee_id,))
    else:
        cur.execute(sql, (trainee_id,))
        trainee = cur.fetchone()
    if trainee is None:
        return None, None
    return trainee, status_of(trainee, purchases_of(trainee_id, cur), today)


def all_trainees_with_status(today=None):
    """Every trainee with his status (one query for trainees, one for purchases)."""
    today = today or clock.today()
    trainees = db.fetch_all("SELECT * FROM Trainees ORDER BY full_name")
    by_trainee = {}
    for p in db.fetch_all(PURCHASES_SQL + " ORDER BY P.date_time"):
        by_trainee.setdefault(p["trainee_id"], []).append(p)
    for t in trainees:
        t["status"] = status_of(t, by_trainee.get(t["trainee_id"], []), today)
    return trainees


def buy(trainee_id, sub_name, now, confirmed_price=None):
    """Record a purchase. Returns the paid period (dict with start / last_day).

    `confirmed_price` is the price the trainee saw and approved on the confirmation
    page. If the manager changed the price in the meantime, nothing is saved and the
    trainee has to approve the new price first (the same idea as the extra payment
    for a special training)."""
    with db.transaction() as cur:
        cur.execute("SELECT * FROM Trainees WHERE trainee_id = %s FOR UPDATE", (trainee_id,))
        trainee = cur.fetchone()
        if trainee is None:
            raise RuleError("Trainee not found.")
        if not trainee["manager_approval"]:
            raise RuleError("Your registration is still waiting for manager approval, "
                            "so you cannot buy a subscription yet.")
        cur.execute("SELECT * FROM Subscription WHERE sub_name = %s", (sub_name,))
        plan = cur.fetchone()
        if plan is None:
            raise RuleError("Unknown subscription plan.")
        if confirmed_price is None or float(confirmed_price) != float(plan["price"]):
            raise RuleError("The price of the %s plan changed to %.2f. Nothing was charged - "
                            "please review the new price and approve the payment again."
                            % (sub_name, float(plan["price"])))
        before = purchases_of(trainee_id, cur)
        if any(str(p["date_time"])[:19] == str(now)[:19] for p in before):
            raise RuleError("A purchase was just made - please wait a moment and try again.")
        cur.execute("INSERT INTO Purchases (trainee_id, sub_name, date_time, charge) "
                    "VALUES (%s, %s, %s, %s)", (trainee_id, sub_name, now, plan["price"]))
        periods = build_periods(before + [{"date_time": now, "sub_name": sub_name,
                                           "dur_month": plan["dur_month"]}])
        return periods[-1] | {"charge": plan["price"]}


def preview_period(trainee_id, sub_name, now):
    """The plan and the dates a purchase made right now would get (confirmation page)."""
    plan = db.fetch_one("SELECT * FROM Subscription WHERE sub_name = %s", (sub_name,))
    if plan is None:
        raise RuleError("Unknown subscription plan.")
    planned = purchases_of(trainee_id) + [{"date_time": now, "sub_name": sub_name,
                                           "dur_month": plan["dur_month"]}]
    return plan, build_periods(planned)[-1]

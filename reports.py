"""FITTAU - management reports.

The five reports of Part A (plus a KPI summary and a revenue report).  A training
counts as "held" when its start time is already in the past; cancelled registrations
are never counted as participants, but their payment is kept (it is not refunded).

The queries are the Part A queries.  Instead of NOW() / CURDATE() they receive the
studio's current time as a parameter, so the reports always use the studio clock.
"""
from collections import OrderedDict

import clock
import config
import db
import subscriptions

# "the training already started": date in the past, or today with an earlier start time
HELD = "({d} < %s OR ({d} = %s AND {t} < %s))"


def held(date_col, time_col):
    return HELD.format(d=date_col, t=time_col)


def held_params(now):
    return [now.date(), now.date(), now.strftime("%H:%M:%S")]


# ---------------------------------------------------------------------------
# Report 1 - occupancy per fixed slot
# ---------------------------------------------------------------------------
def occupancy_by_slot(now):
    sql = """
    SELECT WTS.weekday, WTS.start_time,
           CASE WHEN WTS.is_spec = TRUE THEN 'special' ELSE 'regular' END AS t_type,
           COUNT(DISTINCT T.t_date) AS trainings_amount,
           SUM(CASE WHEN TR.is_canceled = FALSE THEN 1 ELSE 0 END) * 1.0
               / NULLIF(COUNT(DISTINCT T.t_date), 0) AS avg_parts
    FROM Weekly_Time_Slot AS WTS
    LEFT JOIN Trainings AS T ON T.slot_id = WTS.slot_id AND """ + held("T.t_date", "WTS.start_time") + """
    LEFT JOIN Trainings_Register AS TR ON TR.slot_id = T.slot_id AND TR.t_date = T.t_date
    GROUP BY WTS.slot_id, WTS.weekday, WTS.start_time, WTS.is_spec
    ORDER BY avg_parts DESC, WTS.weekday, WTS.start_time"""
    rows = db.fetch_all(sql, held_params(now))
    for r in rows:
        r["weekday"] = clock.WEEKDAY_NAMES[r["weekday"]]
        r["start_time"] = clock.to_time(r["start_time"])
        r["avg_parts"] = float(r["avg_parts"]) if r["avg_parts"] is not None else 0.0
    return rows


# ---------------------------------------------------------------------------
# Report 2 - preferences by age group
# ---------------------------------------------------------------------------
AGE_GROUPS = ["Up to 25", "26 - 35", "36 - 45", "46 - 55", "56 and over"]


def age_groups(now):
    today = now.date()
    # age <= 25  <=>  born after (today - 26 years), and so on
    cutoffs = [clock.add_months(today, -12 * years) for years in (26, 36, 46, 56)]
    sql = """
    SELECT AG.group_no,
           COUNT(DISTINCT TR.trainee_id) AS trainees_amount,
           COUNT(*) AS reg_amount,
           SUM(CASE WHEN WTS.is_spec = TRUE THEN 1 ELSE 0 END) AS spec_amount,
           SUM(CASE WHEN WTS.start_time < '12:00:00' THEN 1 ELSE 0 END) AS morning_amount,
           SUM(CASE WHEN WTS.start_time >= '12:00:00' AND WTS.start_time < '17:00:00' THEN 1 ELSE 0 END) AS noon_amount,
           SUM(CASE WHEN WTS.start_time >= '17:00:00' THEN 1 ELSE 0 END) AS evening_amount,
           SUM(TR.charge) AS total_charge
    FROM (SELECT trainee_id,
                 CASE WHEN b_date > %s THEN 1 WHEN b_date > %s THEN 2 WHEN b_date > %s THEN 3
                      WHEN b_date > %s THEN 4 ELSE 5 END AS group_no
          FROM Trainees) AS AG
    JOIN Trainings_Register AS TR ON TR.trainee_id = AG.trainee_id
    JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = TR.slot_id
    WHERE TR.is_canceled = FALSE AND """ + held("TR.t_date", "WTS.start_time") + """
    GROUP BY AG.group_no ORDER BY AG.group_no"""
    found = {r["group_no"]: r for r in db.fetch_all(sql, cutoffs + held_params(now))}
    rows = []
    for no, label in enumerate(AGE_GROUPS, start=1):          # groups with no data are shown with zeros
        r = found.get(no, {})
        rows.append({"age_group": label, **{k: r.get(k) or 0 for k in
                     ("trainees_amount", "reg_amount", "spec_amount", "morning_amount",
                      "noon_amount", "evening_amount", "total_charge")}})
    return rows


# ---------------------------------------------------------------------------
# Report 3 - trainer activity
# ---------------------------------------------------------------------------
def trainer_activity(now):
    sql = """
    SELECT TR.trainer_id, TR.full_name,
           SUM(CASE WHEN X.is_spec = FALSE THEN 1 ELSE 0 END) AS regular_trainings,
           SUM(CASE WHEN X.is_spec = FALSE THEN X.regs ELSE 0 END) AS regular_reg_amount,
           SUM(CASE WHEN X.is_spec = TRUE THEN 1 ELSE 0 END) AS special_trainings,
           SUM(CASE WHEN X.is_spec = TRUE THEN X.regs ELSE 0 END) AS spec_reg_amount
    FROM (SELECT T.slot_id, T.t_date, T.trainer_id, WTS.is_spec, COUNT(T_REG.trainee_id) AS regs
          FROM Trainings AS T
          JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = T.slot_id
          LEFT JOIN Trainings_Register AS T_REG ON T_REG.slot_id = T.slot_id AND T_REG.t_date = T.t_date
                                               AND T_REG.is_canceled = FALSE
          WHERE """ + held("T.t_date", "WTS.start_time") + """
          GROUP BY T.slot_id, T.t_date, T.trainer_id, WTS.is_spec) AS X
    JOIN Trainer AS TR ON TR.trainer_id = X.trainer_id
    GROUP BY TR.trainer_id, TR.full_name
    ORDER BY regular_trainings + special_trainings DESC, TR.full_name"""
    return db.fetch_all(sql, held_params(now))


# ---------------------------------------------------------------------------
# Report 4 - use of the free special trainings, per trainee and month
# ---------------------------------------------------------------------------
def special_entitlement(now):
    sql = """
    SELECT X.trainee_id, T.full_name, X.t_year, X.t_month,
           SUM(CASE WHEN X.is_canceled = FALSE THEN 1 ELSE 0 END) AS amount_active_reg,
           SUM(CASE WHEN X.charge = 0 AND X.is_canceled = FALSE THEN 1 ELSE 0 END) AS free_reg,
           SUM(CASE WHEN X.charge > 0 THEN 1 ELSE 0 END) AS paid_reg,
           SUM(X.charge) AS total_charge
    FROM (SELECT R.trainee_id, YEAR(R.t_date) AS t_year, MONTH(R.t_date) AS t_month,
                 R.is_canceled, R.charge
          FROM Trainings_Register AS R
          JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = R.slot_id
          WHERE WTS.is_spec = TRUE AND """ + held("R.t_date", "WTS.start_time") + """) AS X
    JOIN Trainees AS T ON T.trainee_id = X.trainee_id
    GROUP BY X.trainee_id, T.full_name, X.t_year, X.t_month
    ORDER BY X.t_year DESC, X.t_month DESC, T.full_name"""
    return db.fetch_all(sql, held_params(now))


# ---------------------------------------------------------------------------
# Report 5 - daily summary
# ---------------------------------------------------------------------------
def daily_summary(now):
    sql = """
    SELECT T.t_date, COUNT(DISTINCT T.slot_id) AS daily_tr,
           SUM(CASE WHEN T_REG.is_canceled = FALSE THEN 1 ELSE 0 END) AS amount_active_reg,
           SUM(CASE WHEN T_REG.is_canceled = TRUE THEN 1 ELSE 0 END) AS amount_cancel_reg,
           COALESCE(SUM(T_REG.charge), 0) AS total_charge
    FROM Trainings AS T
    JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = T.slot_id
    LEFT JOIN Trainings_Register AS T_REG ON T_REG.slot_id = T.slot_id AND T_REG.t_date = T.t_date
    WHERE """ + held("T.t_date", "WTS.start_time") + """
    GROUP BY T.t_date ORDER BY T.t_date DESC"""
    rows = db.fetch_all(sql, held_params(now))
    for r in rows:
        r["t_date"] = clock.to_date(r["t_date"])
    return rows


# ---------------------------------------------------------------------------
# Revenue by month (subscriptions vs extra payments for special trainings)
# ---------------------------------------------------------------------------
def revenue_by_month():
    subs = db.fetch_all(
        "SELECT YEAR(date_time) AS y, MONTH(date_time) AS m, COUNT(*) AS purchases, SUM(charge) AS revenue "
        "FROM Purchases GROUP BY YEAR(date_time), MONTH(date_time)")
    extra = db.fetch_all(
        "SELECT YEAR(t_date) AS y, MONTH(t_date) AS m, COUNT(*) AS paid_regs, SUM(charge) AS revenue "
        "FROM Trainings_Register WHERE charge > 0 GROUP BY YEAR(t_date), MONTH(t_date)")
    months = OrderedDict()
    for key, rows in (("sub", subs), ("extra", extra)):
        for r in rows:
            m = months.setdefault((r["y"], r["m"]), {"sub_count": 0, "sub_revenue": 0.0,
                                                       "extra_count": 0, "extra_revenue": 0.0})
            m[key + "_revenue"] = float(r["revenue"])
            m[key + "_count"] = r["purchases" if key == "sub" else "paid_regs"]
    result = []
    for (y, m), v in sorted(months.items(), reverse=True):
        result.append({"month": "%04d-%02d" % (y, m), **v, "total": v["sub_revenue"] + v["extra_revenue"]})
    return result


# ---------------------------------------------------------------------------
# KPI summary (manager dashboard)
# ---------------------------------------------------------------------------
def kpis(now):
    trainees = subscriptions.all_trainees_with_status(now.date())
    pending = [t for t in trainees if t["status"]["state"] == "pending"]
    active = [t for t in trainees if t["status"]["active"]]
    regs = db.fetch_one(
        "SELECT COALESCE(SUM(CASE WHEN is_canceled = FALSE THEN 1 ELSE 0 END), 0) AS active_regs, "
        "COALESCE(SUM(CASE WHEN is_canceled = TRUE THEN 1 ELSE 0 END), 0) AS cancelled_regs, "
        "COALESCE(SUM(charge), 0) AS extra_revenue FROM Trainings_Register")
    subs = db.fetch_one("SELECT COALESCE(SUM(charge), 0) AS revenue, COUNT(*) AS purchases FROM Purchases")
    plans = db.fetch_all("SELECT sub_name, COUNT(*) AS purchases, SUM(charge) AS revenue "
                         "FROM Purchases GROUP BY sub_name ORDER BY revenue DESC")
    fill = db.fetch_all("""
        SELECT X.is_spec, COUNT(*) AS trainings, SUM(X.taken) AS taken, SUM(X.capacity) AS capacity
        FROM (SELECT W.is_spec,
                     (SELECT COUNT(*) FROM Trainings_Register AS R WHERE R.slot_id = T.slot_id
                        AND R.t_date = T.t_date AND R.is_canceled = FALSE) AS taken,
                     CASE WHEN W.is_spec = TRUE THEN ST.max_p ELSE %s END AS capacity
              FROM Trainings AS T
              JOIN Weekly_Time_Slot AS W ON W.slot_id = T.slot_id
              LEFT JOIN Special AS S ON S.slot_id = T.slot_id AND S.s_date = T.t_date
              LEFT JOIN Special_Type AS ST ON ST.name = S.name
              WHERE """ + held("T.t_date", "W.start_time") + """) AS X
        GROUP BY X.is_spec""", [config.REGULAR_CAPACITY] + held_params(now))
    fill_by = {bool(r["is_spec"]): r for r in fill}

    def pct(row):
        return round(100.0 * float(row["taken"]) / float(row["capacity"]), 1) if row and row["capacity"] else 0.0
    total_taken = sum(float(r["taken"]) for r in fill)
    total_cap = sum(float(r["capacity"]) for r in fill)
    return {
        "active_subscribers": len(active),
        "inactive_subscribers": len(trainees) - len(active) - len(pending),
        "pending_approval": len(pending),
        "active_regs": int(regs["active_regs"]), "cancelled_regs": int(regs["cancelled_regs"]),
        "subscription_revenue": float(subs["revenue"]), "subscription_purchases": subs["purchases"],
        "extra_revenue": float(regs["extra_revenue"]),
        "plans": plans,
        "fill_regular": pct(fill_by.get(False)), "fill_special": pct(fill_by.get(True)),
        "fill_all": round(100.0 * total_taken / total_cap, 1) if total_cap else 0.0,
        "held_trainings": sum(r["trainings"] for r in fill),
    }


# ---------------------------------------------------------------------------
# Registry used by the pages: key -> title, description, loader, columns
# column = (label, key, kind); kinds: text int money time float
# ---------------------------------------------------------------------------
REPORTS = OrderedDict([
    ("occupancy", {
        "title": "Occupancy by fixed slot",
        "about": "For every weekly slot: how many trainings were held and the average number of "
                 "participants (active registrations), from the most to the least in demand.",
        "load": occupancy_by_slot, "bar": "avg_parts",
        "columns": [("Day", "weekday", "text"), ("Start", "start_time", "time"), ("Type", "t_type", "text"),
                    ("Trainings held", "trainings_amount", "int"), ("Avg. participants", "avg_parts", "float")]}),
    ("age", {
        "title": "Preferences by age group",
        "about": "Active registrations to trainings that were held, by the trainee's age group.",
        "load": age_groups, "bar": "reg_amount",
        "columns": [("Age group", "age_group", "text"), ("Different trainees", "trainees_amount", "int"),
                    ("Registrations", "reg_amount", "int"), ("Special", "spec_amount", "int"),
                    ("Morning", "morning_amount", "int"), ("Noon", "noon_amount", "int"),
                    ("Evening", "evening_amount", "int"), ("Extra payments", "total_charge", "money")]}),
    ("trainers", {
        "title": "Trainer activity",
        "about": "Trainings each trainer actually held, split to regular and special, with the active "
                 "registrations to them.",
        "load": trainer_activity, "bar": None,
        "columns": [("Trainer", "full_name", "text"), ("Regular trainings", "regular_trainings", "int"),
                    ("Regular registrations", "regular_reg_amount", "int"),
                    ("Special trainings", "special_trainings", "int"),
                    ("Special registrations", "spec_reg_amount", "int")]}),
    ("entitlement", {
        "title": "Use of free special trainings",
        "about": "Per trainee and month: special registrations, how many were free, how many were paid "
                 "(cancelled paid registrations included) and the extra payment.",
        "load": special_entitlement, "bar": None,
        "columns": [("Trainee", "full_name", "text"), ("Year", "t_year", "plain"), ("Month", "t_month", "plain"),
                    ("Active", "amount_active_reg", "int"), ("Free", "free_reg", "int"),
                    ("Paid", "paid_reg", "int"), ("Extra payment", "total_charge", "money")]}),
    ("daily", {
        "title": "Daily summary",
        "about": "For every day with trainings: trainings held, active and cancelled registrations, and the "
                 "extra payments (cancelled included - payments are not refunded).",
        "load": daily_summary, "bar": None,
        "columns": [("Date", "t_date", "date"), ("Trainings held", "daily_tr", "int"),
                    ("Active registrations", "amount_active_reg", "int"),
                    ("Cancelled", "amount_cancel_reg", "int"), ("Extra payments", "total_charge", "money")]}),
    ("revenue", {
        "title": "Revenue by month",
        "about": "Income from subscriptions (by purchase month) and from extra payments for special "
                 "trainings (by the month of the training; not refunded when cancelled).",
        "load": lambda now: revenue_by_month(), "bar": "total",
        "columns": [("Month", "month", "plain"), ("Subscriptions sold", "sub_count", "int"),
                    ("Subscription revenue", "sub_revenue", "money"), ("Paid special registrations", "extra_count", "int"),
                    ("Extra payments", "extra_revenue", "money"), ("Total", "total", "money")]}),
])


def load(key, now):
    return REPORTS[key]["load"](now)

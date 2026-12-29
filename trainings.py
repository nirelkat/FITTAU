"""FITTAU - the training schedule: listing, registering and cancelling.

Business rules enforced here (the schema cannot express them):
  * registration only for trainings that have not started and start within the
    next 14 days (the registration window);
  * capacity: 20 for a regular training, Special_Type.max_p for a special one;
  * at most 3 ACTIVE regular registrations per Sunday-Saturday week
    (counted by the training date);
  * 2 free special registrations per calendar month (by the training date),
    every further one is paid; the payment is kept when the registration is
    cancelled, so a cancelled paid registration does not free a free place;
  * a cancelled registration stays in the table and cannot be redone.
"""
from datetime import timedelta

import clock
import config
import db
import subscriptions
from errors import RuleError

# One training with everything the screens need (trainer, type, taken places)
TRAINING_SELECT = """
SELECT T.slot_id, T.t_date, T.trainer_id, TR.full_name AS trainer_name,
       W.weekday, W.start_time, W.is_spec,
       S.name AS type_name, ST.difficulty, ST.price AS extra_price,
       CASE WHEN W.is_spec = TRUE THEN ST.max_p ELSE %s END AS capacity,
       (SELECT COUNT(*) FROM Trainings_Register AS R
         WHERE R.slot_id = T.slot_id AND R.t_date = T.t_date AND R.is_canceled = FALSE) AS taken
       {extra_columns}
FROM Trainings AS T
JOIN Weekly_Time_Slot AS W ON W.slot_id = T.slot_id
JOIN Trainer AS TR ON TR.trainer_id = T.trainer_id
LEFT JOIN Special AS S ON S.slot_id = T.slot_id AND S.s_date = T.t_date
LEFT JOIN Special_Type AS ST ON ST.name = S.name
{extra_joins}
"""


def decorate(row):
    """Add start / end / free places to a training row."""
    row["is_spec"] = bool(row["is_spec"])
    row["start"] = clock.start_of(row["t_date"], row["start_time"])
    row["end"] = clock.end_of(row["t_date"], row["start_time"])
    row["t_date"] = clock.to_date(row["t_date"])
    row["free"] = row["capacity"] - row["taken"]
    return row


def list_trainings(date_from, date_to, trainee_id=None):
    """Trainings between two dates (inclusive). With trainee_id each row also says
    whether this trainee is registered (my_state: registered / cancelled / None)."""
    params = [config.REGULAR_CAPACITY]
    extra_cols = extra_joins = ""
    if trainee_id is not None:
        extra_cols = ", R.is_canceled AS my_canceled, R.charge AS my_charge, R.trainee_id AS my_id"
        extra_joins = ("LEFT JOIN Trainings_Register AS R ON R.slot_id = T.slot_id "
                       "AND R.t_date = T.t_date AND R.trainee_id = %s")
        params.append(trainee_id)
    sql = (TRAINING_SELECT.format(extra_columns=extra_cols, extra_joins=extra_joins) +
           " WHERE T.t_date BETWEEN %s AND %s ORDER BY T.t_date, W.start_time")
    rows = [decorate(r) for r in db.fetch_all(sql, params + [date_from, date_to])]
    for r in rows:
        if trainee_id is not None:
            r["my_state"] = None if r["my_id"] is None else ("cancelled" if r["my_canceled"] else "registered")
    return rows


def get_training(slot_id, t_date, cur=None, lock=False):
    sql = (TRAINING_SELECT.format(extra_columns="", extra_joins="") +
           " WHERE T.slot_id = %s AND T.t_date = %s" + (" FOR UPDATE" if lock else ""))
    params = (config.REGULAR_CAPACITY, slot_id, t_date)
    if cur is None:
        row = db.fetch_one(sql, params)
    else:
        cur.execute(sql, params)
        row = cur.fetchone()
    return decorate(row) if row else None


# ---------------------------------------------------------------------------
# Quotas
# ---------------------------------------------------------------------------
def count_regular_in_week(cur, trainee_id, t_date):
    week_from = clock.week_start(t_date)
    cur.execute(
        "SELECT COUNT(*) AS n FROM Trainings_Register AS R "
        "JOIN Weekly_Time_Slot AS W ON W.slot_id = R.slot_id "
        "WHERE R.trainee_id = %s AND R.is_canceled = FALSE AND W.is_spec = FALSE "
        "AND R.t_date BETWEEN %s AND %s",
        (trainee_id, week_from, week_from + timedelta(days=6)))
    return cur.fetchone()["n"]


def count_free_special_in_month(cur, trainee_id, t_date):
    first = clock.month_start(t_date)
    next_first = clock.add_months(first, 1)
    cur.execute(
        "SELECT COUNT(*) AS n FROM Trainings_Register AS R "
        "JOIN Weekly_Time_Slot AS W ON W.slot_id = R.slot_id "
        "WHERE R.trainee_id = %s AND R.is_canceled = FALSE AND W.is_spec = TRUE "
        "AND R.charge = 0 AND R.t_date >= %s AND R.t_date < %s",
        (trainee_id, first, next_first))
    return cur.fetchone()["n"]


def quota_hints(trainee_id, trainings):
    """For the schedule page: which weeks are full, and which special trainings are
    free / paid for this trainee.  Returns (full_weeks, free_used_by_month)."""
    if not trainings:
        return set(), {}
    with db.db_cursor() as cur:
        full_weeks, free_used = set(), {}
        for t in trainings:
            week = clock.week_start(t["t_date"])
            if not t["is_spec"] and week not in full_weeks:
                if count_regular_in_week(cur, trainee_id, t["t_date"]) >= config.MAX_REGULAR_PER_WEEK:
                    full_weeks.add(week)
            month = clock.month_start(t["t_date"])
            if t["is_spec"] and month not in free_used:
                free_used[month] = count_free_special_in_month(cur, trainee_id, t["t_date"])
    return full_weeks, free_used


# ---------------------------------------------------------------------------
# Register / cancel
# ---------------------------------------------------------------------------
def register(trainee_id, slot_id, t_date, now, confirmed_price=None):
    """Register a trainee to a training.

    Returns {"done": True, "price": x} when registered.  When the registration is
    a paid one and `confirmed_price` is not the current price, nothing is saved and
    {"done": False, "price": x} asks the trainee to approve the payment first.
    """
    with db.transaction() as cur:
        # lock the trainee first: two requests of the same trainee run one after the other,
        # so the weekly / monthly quotas below cannot be exceeded by a double click
        cur.execute("SELECT trainee_id FROM Trainees WHERE trainee_id = %s FOR UPDATE", (trainee_id,))
        trainee, status = subscriptions.status_for(trainee_id, now.date(), cur)
        if trainee is None or not status["active"]:
            raise RuleError("You need an active subscription (approved account, signed health "
                            "declaration and a paid period) to register for trainings.")
        training = get_training(slot_id, t_date, cur, lock=True)
        if training is None:
            raise RuleError("This training is not in the schedule.")
        if training["start"] <= now:
            raise RuleError("This training has already started - registration is closed.")
        if training["start"] > now + timedelta(days=config.REGISTRATION_WINDOW_DAYS):
            raise RuleError("You can register only for trainings in the next %d days."
                            % config.REGISTRATION_WINDOW_DAYS)

        cur.execute("SELECT is_canceled FROM Trainings_Register "
                    "WHERE slot_id = %s AND t_date = %s AND trainee_id = %s",
                    (slot_id, t_date, trainee_id))
        existing = cur.fetchone()
        if existing:
            raise RuleError("You cancelled this registration, so you cannot register to this "
                            "training again." if existing["is_canceled"]
                            else "You are already registered to this training.")
        if training["taken"] >= training["capacity"]:
            raise RuleError("This training is full.")

        price = 0
        if training["is_spec"]:
            if count_free_special_in_month(cur, trainee_id, training["t_date"]) >= config.FREE_SPECIAL_PER_MONTH:
                price = training["extra_price"]
        elif count_regular_in_week(cur, trainee_id, training["t_date"]) >= config.MAX_REGULAR_PER_WEEK:
            raise RuleError("You already have %d regular trainings in that week (Sunday-Saturday)."
                            % config.MAX_REGULAR_PER_WEEK)

        if price > 0 and (confirmed_price is None or float(confirmed_price) != float(price)):
            return {"done": False, "price": price, "training": training}
        cur.execute("INSERT INTO Trainings_Register (slot_id, t_date, trainee_id, charge, is_canceled) "
                    "VALUES (%s, %s, %s, %s, FALSE)", (slot_id, t_date, trainee_id, price))
        return {"done": True, "price": price, "training": training}


def cancel(trainee_id, slot_id, t_date, now):
    """Cancel a registration to a training that has not started. The row stays
    (is_canceled = TRUE) and the charge is not refunded. Returns the charge that was paid."""
    with db.transaction() as cur:
        cur.execute("SELECT is_canceled, charge FROM Trainings_Register "
                    "WHERE slot_id = %s AND t_date = %s AND trainee_id = %s FOR UPDATE",
                    (slot_id, t_date, trainee_id))
        reg = cur.fetchone()
        if reg is None:
            raise RuleError("Registration not found.")
        if reg["is_canceled"]:
            raise RuleError("This registration is already cancelled.")
        training = get_training(slot_id, t_date, cur)
        if training["start"] <= now:
            raise RuleError("This training has already started - it can no longer be cancelled.")
        cur.execute("UPDATE Trainings_Register SET is_canceled = TRUE "
                    "WHERE slot_id = %s AND t_date = %s AND trainee_id = %s",
                    (slot_id, t_date, trainee_id))
        return reg["charge"]


def my_registrations(trainee_id):
    """All registrations of a trainee (newest training first), active and cancelled."""
    sql = (TRAINING_SELECT.format(
        extra_columns=", R.is_canceled AS my_canceled, R.charge AS my_charge",
        extra_joins="JOIN Trainings_Register AS R ON R.slot_id = T.slot_id "
                    "AND R.t_date = T.t_date AND R.trainee_id = %s") +
        " ORDER BY T.t_date DESC, W.start_time DESC")
    return [decorate(r) for r in db.fetch_all(sql, (config.REGULAR_CAPACITY, trainee_id))]

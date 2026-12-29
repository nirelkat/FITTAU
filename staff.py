"""FITTAU - manager actions: trainers, special types, scheduling, prices, approvals.

Every function validates the business rules and raises RuleError (nothing saved)
when one is broken.  "Active trainer" = never removed, or removal date in the future.
"""
import re

import clock
import config
import db
import trainings
from errors import RuleError

ID_PATTERN = re.compile(r"^[0-9]{9}$")


# ---------------------------------------------------------------------------
# Trainers
# ---------------------------------------------------------------------------
def list_trainers(today):
    """All trainers with their qualifications and number of future trainings."""
    rows = db.fetch_all("SELECT * FROM Trainer ORDER BY (remove_date IS NOT NULL), full_name")
    quals = {}
    for q in db.fetch_all("SELECT name, trainer_id FROM Qualification ORDER BY name"):
        quals.setdefault(q["trainer_id"], []).append(q["name"])
    for t in rows:
        t["qualifications"] = quals.get(t["trainer_id"], [])
        t["active"] = t["remove_date"] is None or clock.to_date(t["remove_date"]) > today
    return rows


def active_trainers(today):
    return [t for t in list_trainers(today) if t["active"]]


def qualified_trainers(type_name, today):
    return [t for t in active_trainers(today) if type_name in t["qualifications"]]


def get_trainer(trainer_id, today):
    return next((t for t in list_trainers(today) if t["trainer_id"] == trainer_id), None)


def add_trainer(trainer_id, full_name, phone, b_date, qualifications):
    if not ID_PATTERN.match(trainer_id or ""):
        raise RuleError("ID must be exactly 9 digits.")
    if not full_name or not phone:
        raise RuleError("Full name and phone are required.")
    if b_date is None or b_date >= clock.today():
        raise RuleError("Please enter a valid birth date.")
    with db.transaction() as cur:
        cur.execute("SELECT 1 AS x FROM Trainer WHERE trainer_id = %s", (trainer_id,))
        if cur.fetchone():
            raise RuleError("A trainer with this ID already exists.")
        cur.execute("INSERT INTO Trainer (trainer_id, full_name, phone_num, b_date, remove_date) "
                    "VALUES (%s, %s, %s, %s, NULL)", (trainer_id, full_name.strip(), phone.strip(), b_date))
        _check_types_exist(cur, qualifications)
        for name in qualifications:
            cur.execute("INSERT INTO Qualification (name, trainer_id) VALUES (%s, %s)", (name, trainer_id))


def _check_types_exist(cur, names):
    for name in names:
        cur.execute("SELECT 1 AS x FROM Special_Type WHERE name = %s", (name,))
        if cur.fetchone() is None:
            raise RuleError("Unknown special training type: %s." % name)


def remove_trainer(trainer_id, today):
    """Mark the trainer as removed. His data and past trainings stay; he cannot be
    assigned to new trainings. Trainings he is already assigned to stay as planned."""
    trainer = get_trainer(trainer_id, today)
    if trainer is None:
        raise RuleError("Trainer not found.")
    if not trainer["active"]:
        raise RuleError("This trainer was already removed.")
    if today <= clock.to_date(trainer["b_date"]):
        raise RuleError("Invalid removal date.")
    db.execute("UPDATE Trainer SET remove_date = %s WHERE trainer_id = %s", (today, trainer_id))


def future_special_trainings(cur, trainer_id, type_name, now):
    """Special trainings of this type that the trainer is assigned to and that have not started."""
    cur.execute(
        "SELECT T.slot_id, T.t_date, W.start_time FROM Trainings AS T "
        "JOIN Special AS S ON S.slot_id = T.slot_id AND S.s_date = T.t_date "
        "JOIN Weekly_Time_Slot AS W ON W.slot_id = T.slot_id "
        "WHERE T.trainer_id = %s AND S.name = %s AND T.t_date >= %s",
        (trainer_id, type_name, now.date()))
    return [r for r in cur.fetchall() if clock.start_of(r["t_date"], r["start_time"]) > now]


def set_qualifications(trainer_id, wanted, now):
    """Replace the set of special types a trainer is qualified for.
    A qualification cannot be removed while the trainer is assigned to a future
    special training of that type (replace the trainer there first)."""
    wanted = set(wanted)
    with db.transaction() as cur:
        cur.execute("SELECT * FROM Trainer WHERE trainer_id = %s FOR UPDATE", (trainer_id,))
        if cur.fetchone() is None:
            raise RuleError("Trainer not found.")
        _check_types_exist(cur, wanted)
        cur.execute("SELECT name FROM Qualification WHERE trainer_id = %s", (trainer_id,))
        current = {r["name"] for r in cur.fetchall()}
        for name in sorted(current - wanted):
            blocking = future_special_trainings(cur, trainer_id, name, now)
            if blocking:
                dates = ", ".join(clock.to_date(b["t_date"]).strftime("%d/%m") for b in blocking[:4])
                raise RuleError("Cannot remove the %s qualification: the trainer is assigned to %d future "
                                "%s training(s) (%s). Replace the trainer there first."
                                % (name, len(blocking), name, dates))
        for name in sorted(current - wanted):
            cur.execute("DELETE FROM Qualification WHERE name = %s AND trainer_id = %s", (name, trainer_id))
        for name in sorted(wanted - current):
            cur.execute("INSERT INTO Qualification (name, trainer_id) VALUES (%s, %s)", (name, trainer_id))


# ---------------------------------------------------------------------------
# Special training types
# ---------------------------------------------------------------------------
def list_types():
    return db.fetch_all(
        "SELECT ST.*, (SELECT COUNT(*) FROM Qualification AS Q WHERE Q.name = ST.name) AS trainers "
        "FROM Special_Type AS ST ORDER BY ST.name")


def _check_type_values(difficulty, max_p, price):
    if not 1 <= difficulty <= 5:
        raise RuleError("Difficulty must be a whole number between 1 and 5.")
    if not 1 <= max_p <= 20:
        raise RuleError("Maximum participants must be a whole number between 1 and 20.")
    if price <= 0:
        raise RuleError("The price must be greater than 0.")


def create_type(name, difficulty, max_p, price):
    name = (name or "").strip()
    if not name:
        raise RuleError("Please enter a name for the training type.")
    _check_type_values(difficulty, max_p, price)
    if db.fetch_one("SELECT 1 AS x FROM Special_Type WHERE name = %s", (name,)):
        raise RuleError("A training type with this name already exists.")
    db.execute("INSERT INTO Special_Type (name, difficulty, max_p, price) VALUES (%s, %s, %s, %s)",
               (name, difficulty, max_p, price))


def update_type(name, difficulty, max_p, price, now):
    """Update a type. Prices never change payments that were already made.
    The capacity cannot drop below the active registrations of a future training."""
    _check_type_values(difficulty, max_p, price)
    with db.transaction() as cur:
        cur.execute("SELECT * FROM Special_Type WHERE name = %s FOR UPDATE", (name,))
        if cur.fetchone() is None:
            raise RuleError("Training type not found.")
        cur.execute(
            "SELECT S.s_date, W.start_time, COUNT(*) AS taken FROM Special AS S "
            "JOIN Weekly_Time_Slot AS W ON W.slot_id = S.slot_id "
            "JOIN Trainings_Register AS R ON R.slot_id = S.slot_id AND R.t_date = S.s_date "
            "WHERE S.name = %s AND R.is_canceled = FALSE AND S.s_date >= %s "
            "GROUP BY S.slot_id, S.s_date, W.start_time", (name, now.date()))
        # only trainings that have not started yet count: a training that already took place today is over
        upcoming = [r["taken"] for r in cur.fetchall() if clock.start_of(r["s_date"], r["start_time"]) > now]
        busiest = max(upcoming, default=0)
        if busiest > max_p:
            raise RuleError("A future %s training already has %d registrations - the maximum "
                            "cannot be lower than that." % (name, busiest))
        cur.execute("UPDATE Special_Type SET difficulty = %s, max_p = %s, price = %s WHERE name = %s",
                    (difficulty, max_p, price, name))


# ---------------------------------------------------------------------------
# Scheduling trainings
# ---------------------------------------------------------------------------
def list_slots():
    rows = db.fetch_all("SELECT * FROM Weekly_Time_Slot ORDER BY weekday, start_time")
    for r in rows:
        r["is_spec"] = bool(r["is_spec"])
        r["start_time"] = clock.to_time(r["start_time"])
    return rows


def _check_trainer_for(cur, trainer_id, type_name, today):
    """The trainer must exist, be active, and (special training) be qualified."""
    cur.execute("SELECT * FROM Trainer WHERE trainer_id = %s", (trainer_id,))
    trainer = cur.fetchone()
    if trainer is None:
        raise RuleError("Please choose a trainer.")
    if trainer["remove_date"] is not None and clock.to_date(trainer["remove_date"]) <= today:
        raise RuleError("%s was removed from the studio and cannot be assigned." % trainer["full_name"])
    if type_name:
        cur.execute("SELECT 1 AS x FROM Qualification WHERE name = %s AND trainer_id = %s",
                    (type_name, trainer_id))
        if cur.fetchone() is None:
            raise RuleError("%s is not qualified for %s." % (trainer["full_name"], type_name))


def schedule_training(manager_id, slot_id, t_date, trainer_id, type_name, now):
    """Create a training: a fixed slot + a date + a trainer (+ a type for special slots)."""
    with db.transaction() as cur:
        cur.execute("SELECT * FROM Weekly_Time_Slot WHERE slot_id = %s", (slot_id,))
        slot = cur.fetchone()
        if slot is None:
            raise RuleError("Please choose a time slot.")
        if t_date is None:
            raise RuleError("Please choose a date.")
        if clock.weekday_number(t_date) != slot["weekday"]:
            raise RuleError("The date is a %s but the chosen slot is on %s."
                            % (clock.WEEKDAY_NAMES[clock.weekday_number(t_date)],
                               clock.WEEKDAY_NAMES[slot["weekday"]]))
        if clock.start_of(t_date, slot["start_time"]) <= now:
            raise RuleError("A training can only be scheduled for a time that has not started yet.")
        cur.execute("SELECT 1 AS x FROM Trainings WHERE slot_id = %s AND t_date = %s", (slot_id, t_date))
        if cur.fetchone():
            raise RuleError("A training is already scheduled for this slot on this date.")
        if slot["is_spec"]:
            if not type_name:
                raise RuleError("Please choose the special training type.")
            _check_types_exist(cur, [type_name])
        else:
            type_name = None
        _check_trainer_for(cur, trainer_id, type_name, now.date())
        cur.execute("INSERT INTO Trainings (slot_id, t_date, trainer_id, assign_m_id) VALUES (%s, %s, %s, %s)",
                    (slot_id, t_date, trainer_id, manager_id))
        if type_name:
            cur.execute("INSERT INTO Special (slot_id, s_date, name) VALUES (%s, %s, %s)",
                        (slot_id, t_date, type_name))


def update_training(manager_id, slot_id, t_date, trainer_id, type_name, now):
    """Change the trainer and / or the special type of a training that has not started.

    * a new trainer is saved together with the manager who made the change;
    * registrations stay when the trainer changes;
    * the special type can change only while the training has no active registrations.
    """
    with db.transaction() as cur:
        training = trainings.get_training(slot_id, t_date, cur, lock=True)
        if training is None:
            raise RuleError("Training not found.")
        if training["start"] <= now:
            raise RuleError("This training has already started and can no longer be changed.")
        new_type = type_name if training["is_spec"] else None
        type_changed = training["is_spec"] and new_type != training["type_name"]
        trainer_changed = trainer_id != training["trainer_id"]
        if not type_changed and not trainer_changed:
            raise RuleError("Nothing was changed.")
        if type_changed:
            _check_types_exist(cur, [new_type])
            if training["taken"] > 0:
                raise RuleError("The type cannot be changed: the training already has %d active "
                                "registration(s)." % training["taken"])
        _check_trainer_for(cur, trainer_id, new_type or training["type_name"], now.date())
        if type_changed:
            cur.execute("UPDATE Special SET name = %s WHERE slot_id = %s AND s_date = %s",
                        (new_type, slot_id, t_date))
        if trainer_changed:
            cur.execute("UPDATE Trainings SET trainer_id = %s, assign_m_id = %s "
                        "WHERE slot_id = %s AND t_date = %s", (trainer_id, manager_id, slot_id, t_date))


# ---------------------------------------------------------------------------
# Prices and approvals
# ---------------------------------------------------------------------------
def update_price(sub_name, price):
    if price <= 0:
        raise RuleError("The price must be greater than 0.")
    # check that the plan exists with a SELECT: MySQL reports 0 changed rows when the new price equals the
    # old one, and that must not be mistaken for "plan not found"
    if db.fetch_one("SELECT sub_name FROM Subscription WHERE sub_name = %s", (sub_name,)) is None:
        raise RuleError("Unknown subscription plan.")
    db.execute("UPDATE Subscription SET price = %s WHERE sub_name = %s", (price, sub_name))


def approve_trainee(trainee_id):
    changed = db.execute("UPDATE Trainees SET manager_approval = TRUE "
                         "WHERE trainee_id = %s AND manager_approval = FALSE", (trainee_id,))
    if changed == 0:
        raise RuleError("This trainee was not found or is already approved.")

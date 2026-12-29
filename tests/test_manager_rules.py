"""Manager actions: scheduling, replacing trainers, qualifications, removal, types, prices."""
import config
import db
from conftest import query
from helpers import make_trainee, reg_row, register_url

YOGA_TRAINER = "359809530"        # Daniel: Spinning, HIIT, Yoga
OTHER_YOGA = "384355024"          # Neta: Yoga, Pilates, TRX, Spinning
NOT_YOGA = "217955268"            # Uriel: Boxing, CrossFit, HIIT
ERAN, EILI = "229080464", "375875986"


def training(app, slot, day):
    return query(app, "SELECT T.*, S.name AS type_name FROM Trainings T LEFT JOIN Special S "
                      "ON S.slot_id = T.slot_id AND S.s_date = T.t_date WHERE T.slot_id = %s AND T.t_date = %s",
                 (slot, day))


def schedule(admin, slot, day, trainer, type_name=""):
    return admin.post("/manager/trainings/new", {"slot_id": slot, "t_date": day, "trainer_id": trainer,
                                                 "type_name": type_name})


def test_schedule_special_training(admin, app):
    r = schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga")                 # Monday 10:00 special slot
    assert b"added to the schedule" in r.data
    row = training(app, 7, "2027-02-08")[0]
    assert row["trainer_id"] == YOGA_TRAINER and row["assign_m_id"] == ERAN and row["type_name"] == "Yoga"


def test_schedule_regular_training_has_no_special_row(admin, app):
    # Monday 08:00 regular slot, a date after the seeded schedule
    assert b"added to the schedule" in schedule(admin, 6, "2027-02-08", NOT_YOGA, "Yoga").data
    row = training(app, 6, "2027-02-08")[0]
    assert row["type_name"] is None


def test_schedule_validation(admin, app):
    assert b"is not qualified for Yoga" in schedule(admin, 7, "2027-02-08", NOT_YOGA, "Yoga").data
    assert b"Please choose the special training type" in schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "").data
    assert b"The date is a Sunday" in schedule(admin, 7, "2027-02-07", YOGA_TRAINER, "Yoga").data
    assert b"already scheduled" in schedule(admin, 7, "2027-01-25", YOGA_TRAINER, "Yoga").data
    assert b"has not started yet" in schedule(admin, 11, "2026-12-29", YOGA_TRAINER, "Yoga").data     # 09:00 today
    assert b"has not started yet" in schedule(admin, 7, "2026-12-07", YOGA_TRAINER, "Yoga").data
    assert training(app, 7, "2027-02-08") == []


def test_removed_trainer_cannot_be_assigned_but_keeps_trainings(admin, app):
    before = query(app, "SELECT COUNT(*) n FROM Trainings WHERE trainer_id = %s", (YOGA_TRAINER,))[0]["n"]
    r = admin.post("/manager/trainers/%s" % YOGA_TRAINER, {"action": "remove"})
    assert b"was removed from the studio" in r.data
    t = query(app, "SELECT remove_date FROM Trainer WHERE trainer_id = %s", (YOGA_TRAINER,))[0]
    assert str(t["remove_date"]) == "2026-12-29"
    assert query(app, "SELECT COUNT(*) n FROM Trainings WHERE trainer_id = %s", (YOGA_TRAINER,))[0]["n"] == before
    assert b"was removed from the studio and cannot be assigned" in schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga").data
    assert b"already removed" in admin.post("/manager/trainers/%s" % YOGA_TRAINER, {"action": "remove"}).data


def test_replace_trainer_saves_the_replacing_manager(admin, app):
    schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga")                     # assigned by Eran
    admin.post("/logout")
    admin.login("eili.regonis@fittau.example", "Eili1234!")
    r = admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": OTHER_YOGA, "type_name": "Yoga"})
    assert b"The training was updated" in r.data
    row = training(app, 7, "2027-02-08")[0]
    assert row["trainer_id"] == OTHER_YOGA and row["assign_m_id"] == EILI
    assert b"is not qualified" in admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": NOT_YOGA, "type_name": "Yoga"}).data
    assert b"Nothing was changed" in admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": OTHER_YOGA, "type_name": "Yoga"}).data


def test_replacing_trainer_keeps_registrations(admin, app):
    schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga")
    with app.app_context():
        db.execute("INSERT INTO Trainings_Register VALUES (7, '2027-02-08', '258679665', 0, FALSE)")
    admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": OTHER_YOGA, "type_name": "Yoga"})
    assert reg_row(app, "258679665", 7, "2027-02-08")["is_canceled"] == 0


def test_special_type_changes_only_without_registrations(admin, app):
    schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga")
    # no registrations: change to Spinning (Daniel is qualified)
    assert b"The training was updated" in admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": YOGA_TRAINER, "type_name": "Spinning"}).data
    assert training(app, 7, "2027-02-08")[0]["type_name"] == "Spinning"
    with app.app_context():
        db.execute("INSERT INTO Trainings_Register VALUES (7, '2027-02-08', '258679665', 0, FALSE)")
    assert b"already has 1 active" in admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": YOGA_TRAINER, "type_name": "Yoga"}).data
    assert training(app, 7, "2027-02-08")[0]["type_name"] == "Spinning"
    # cancelled registrations do not block a change
    with app.app_context():
        db.execute("UPDATE Trainings_Register SET is_canceled = TRUE WHERE slot_id = 7 AND t_date = '2027-02-08'")
    assert b"The training was updated" in admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": YOGA_TRAINER, "type_name": "Yoga"}).data


def test_started_training_cannot_be_changed(admin, app):
    r = admin.post("/manager/trainings/11/2026-12-29", {"trainer_id": OTHER_YOGA, "type_name": "Yoga"})
    assert b"already started" in r.data


def test_qualification_cannot_be_removed_while_assigned_to_future_training(admin, app):
    schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Yoga")
    keep = ["Spinning", "HIIT"]                                                   # drop Yoga
    r = admin.post("/manager/trainers/%s" % YOGA_TRAINER, {"action": "qualifications", "qualifications": keep})
    assert b"Cannot remove the Yoga qualification" in r.data
    assert "Yoga" in [q["name"] for q in query(app, "SELECT name FROM Qualification WHERE trainer_id = %s", (YOGA_TRAINER,))]
    # replace the trainer first, then it works
    admin.post("/manager/trainings/7/2027-02-08", {"trainer_id": OTHER_YOGA, "type_name": "Yoga"})
    with app.app_context():                                                       # other seeded Yoga trainings of Daniel are in the past or reassigned
        db.execute("UPDATE Trainings SET trainer_id = %s WHERE trainer_id = %s AND t_date > '2026-12-29' "
                   "AND slot_id IN (SELECT slot_id FROM Weekly_Time_Slot WHERE is_spec = TRUE) "
                   "AND EXISTS (SELECT 1 FROM Special S WHERE S.slot_id = Trainings.slot_id AND S.s_date = Trainings.t_date AND S.name = 'Yoga')",
                   (OTHER_YOGA, YOGA_TRAINER))
    r = admin.post("/manager/trainers/%s" % YOGA_TRAINER, {"action": "qualifications", "qualifications": keep})
    assert b"Qualifications updated" in r.data


def test_add_qualification_and_new_trainer(admin, app):
    r = admin.post("/manager/trainers/%s" % NOT_YOGA, {"action": "qualifications",
                                                       "qualifications": ["Boxing", "CrossFit", "HIIT", "Yoga"]})
    assert b"Qualifications updated" in r.data
    r = admin.post("/manager/trainers", {"trainer_id": "123456782", "full_name": "New Coach", "phone_num": "050-1111111",
                                         "b_date": "1990-01-01", "qualifications": ["Pilates"]})
    assert b"Trainer added" in r.data
    assert query(app, "SELECT name FROM Qualification WHERE trainer_id = '123456782'") == [{"name": "Pilates"}]
    assert b"already exists" in admin.post("/manager/trainers", {"trainer_id": "123456782", "full_name": "X",
                                           "phone_num": "1234567", "b_date": "1990-01-01"}).data
    assert b"exactly 9 digits" in admin.post("/manager/trainers", {"trainer_id": "12", "full_name": "X",
                                           "phone_num": "1234567", "b_date": "1990-01-01"}).data


def test_special_types(admin, app):
    r = admin.post("/manager/types", {"action": "create", "name": "Zumba", "difficulty": "2", "max_p": "20", "price": "33"})
    assert b"Training type created" in r.data
    assert b"already exists" in admin.post("/manager/types", {"action": "create", "name": "Zumba", "difficulty": "2", "max_p": "20", "price": "33"}).data
    assert b"between 1 and 5" in admin.post("/manager/types", {"action": "create", "name": "A", "difficulty": "6", "max_p": "5", "price": "9"}).data
    assert b"between 1 and 20" in admin.post("/manager/types", {"action": "create", "name": "B", "difficulty": "3", "max_p": "21", "price": "9"}).data
    assert b"greater than 0" in admin.post("/manager/types", {"action": "create", "name": "C", "difficulty": "3", "max_p": "5", "price": "0"}).data
    # nobody is qualified yet -> it cannot be scheduled
    assert b"is not qualified for Zumba" in schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Zumba").data
    admin.post("/manager/trainers/%s" % YOGA_TRAINER, {"action": "qualifications", "qualifications": ["Spinning", "HIIT", "Yoga", "Zumba"]})
    assert b"added to the schedule" in schedule(admin, 7, "2027-02-08", YOGA_TRAINER, "Zumba").data
    assert b"Training type updated" in admin.post("/manager/types", {"action": "update", "name": "Zumba", "difficulty": "4", "max_p": "18", "price": "40"}).data


def test_price_change_does_not_touch_old_payments(admin, app):
    before = query(app, "SELECT SUM(charge) s FROM Purchases")[0]["s"]
    assert b"The price was updated" in admin.post("/manager/prices", {"sub_name": "Monthly", "price": "300"}).data
    assert float(query(app, "SELECT price FROM Subscription WHERE sub_name = 'Monthly'")[0]["price"]) == 300
    assert query(app, "SELECT SUM(charge) s FROM Purchases")[0]["s"] == before
    assert b"greater than 0" in admin.post("/manager/prices", {"sub_name": "Monthly", "price": "-5"}).data
    admin.post("/logout")
    make_trainee(app, "666666666", "p@fittau.example", plan=None)
    admin.login("p@fittau.example", "Secret#1")
    admin.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1", "confirmed_price": "300"})
    assert float(query(app, "SELECT charge FROM Purchases WHERE trainee_id = '666666666'")[0]["charge"]) == 300


def test_special_price_change_applies_to_new_paid_registrations(admin, app):
    name = query(app, "SELECT name FROM Special WHERE slot_id = 16 AND s_date = '2027-01-06'")[0]["name"]
    admin.post("/manager/types", {"action": "update", "name": name, "difficulty": "3", "max_p": "20", "price": "77"})
    admin.post("/logout")
    make_trainee(app, "777777777", "q@fittau.example")
    admin.login("q@fittau.example", "Secret#1")
    register_url(admin, 7, "2027-01-04"); register_url(admin, 9, "2027-01-04")      # the two free ones of January
    r = register_url(admin, 16, "2027-01-06")
    assert b"77.00" in r.data


def test_capacity_cannot_drop_below_registrations_of_future_training(admin, app):
    row = query(app, "SELECT S.name, COUNT(*) n FROM Special S JOIN Trainings_Register R ON R.slot_id = S.slot_id "
                     "AND R.t_date = S.s_date WHERE S.s_date >= '2026-12-29' AND R.is_canceled = FALSE "
                     "GROUP BY S.slot_id, S.s_date, S.name ORDER BY n DESC")[0]
    r = admin.post("/manager/types", {"action": "update", "name": row["name"], "difficulty": "3",
                                      "max_p": str(row["n"] - 1), "price": "30"})
    assert b"cannot be lower" in r.data


def test_capacity_check_ignores_a_training_that_already_took_place_today(admin, app, monkeypatch):
    # Wednesday 30/12, slot 18 (20:00) has 4 active registrations; make it a Yoga training
    with app.app_context():
        db.execute("UPDATE Special SET name = 'Yoga' WHERE slot_id = 18 AND s_date = '2026-12-30'")
    update = {"action": "update", "name": "Yoga", "difficulty": "2", "max_p": "2", "price": "30"}
    monkeypatch.setattr(config, "FAKE_NOW", "2026-12-30 19:00:00")                 # before the 20:00 training
    assert b"cannot be lower" in admin.post("/manager/types", update).data
    monkeypatch.setattr(config, "FAKE_NOW", "2026-12-30 23:00:00")                 # it is over, only later Yoga trainings count
    assert b"Training type updated" in admin.post("/manager/types", update).data
    assert float(query(app, "SELECT max_p FROM Special_Type WHERE name = 'Yoga'")[0]["max_p"]) == 2


def test_saving_the_same_subscription_price_is_not_an_error(admin, app, monkeypatch):
    """MySQL reports 0 changed rows when the price stays the same - that is not 'unknown plan'."""
    real_execute = db.execute
    monkeypatch.setattr(db, "execute", lambda sql, params=(): 0 if sql.startswith("UPDATE Subscription") and real_execute(sql, params) is not None else real_execute(sql, params))
    price = float(query(app, "SELECT price FROM Subscription WHERE sub_name = 'Monthly'")[0]["price"])
    r = admin.post("/manager/prices", {"sub_name": "Monthly", "price": str(price)})
    assert b"The price was updated" in r.data and b"Unknown subscription plan" not in r.data
    assert b"Unknown subscription plan" in admin.post("/manager/prices", {"sub_name": "Nope", "price": "10"}).data


def test_subscribers_view_filters(admin):
    assert b"Active (50)" in admin.get("/manager/subscribers").data
    assert b"Inactive (6)" in admin.get("/manager/subscribers").data
    assert b"Waiting for approval (4)" in admin.get("/manager/subscribers?show=pending").data
    assert b"Inbar Katz" in admin.get("/manager/subscribers?q=inbar").data
    assert b"Inbar Katz" not in admin.get("/manager/subscribers?show=pending").data
    assert b"Paid periods" in admin.get("/manager/subscribers/258679665").data
    assert admin.get("/manager/subscribers/000000000").status_code == 404

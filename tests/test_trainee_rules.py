"""Business rules of the trainee side: subscription, registration window, quotas, payments."""
import db
from helpers import make_trainee, reg_row, register_url

# Fixed 'now' of the tests: Tuesday 2026-12-29 11:00. Registration window ends 2027-01-12 11:00.
# Weekly table: 22 regular + 4 special trainings. Slots used here:
#   regular: 1 = Sun 07:00, 6 = Mon 08:00, 8 = Mon 18:00, 11 = Tue 09:00, 13 = Tue 17:00, 15 = Wed 08:00, 17 = Wed 18:00
#   special: 7 = Mon 10:00, 9 = Mon 20:00, 16 = Wed 10:00, 18 = Wed 20:00


def login_new(client, app, **kw):
    email, pw = make_trainee(app, **kw)
    client.login(email, pw)
    return "111111111"


def test_registration_and_cancel_keep_the_row(client, app):
    tid = login_new(client, app)
    r = register_url(client, 15, "2026-12-30")
    assert b"You are registered to" in r.data
    assert reg_row(app, tid, 15, "2026-12-30")["charge"] == 0
    assert b"already registered" in register_url(client, 15, "2026-12-30").data

    r = client.post("/trainee/cancel", {"slot_id": 15, "t_date": "2026-12-30"})
    assert b"The registration was cancelled" in r.data
    row = reg_row(app, tid, 15, "2026-12-30")
    assert row is not None and row["is_canceled"] == 1                    # the registration is kept
    assert b"cannot register to this training again" in register_url(client, 15, "2026-12-30").data


def test_three_regular_trainings_per_week(client, app):
    login_new(client, app)
    for slot, day in ((6, "2027-01-04"), (8, "2027-01-04"), (15, "2027-01-06")):     # week 3-9 January
        assert b"You are registered to" in register_url(client, slot, day).data
    assert b"already have 3 regular trainings" in register_url(client, 17, "2027-01-06").data
    # the next week is a different quota
    assert b"You are registered to" in register_url(client, 6, "2027-01-11").data
    # a 4th regular training of the same week (Sun 3/1) is refused; special trainings do not count
    assert b"already have 3 regular trainings" in register_url(client, 1, "2027-01-03").data
    assert reg_row(app, "111111111", 1, "2027-01-03") is None
    assert b"You are registered to" in register_url(client, 7, "2027-01-04").data          # Mon 10:00 special
    # cancelling frees a place in the quota
    client.post("/trainee/cancel", {"slot_id": 6, "t_date": "2027-01-04"})
    assert b"You are registered to" in register_url(client, 17, "2027-01-06").data


def test_regular_quota_is_counted_per_training_date(client, app):
    """Two regular trainings this week do not use the quota of next week."""
    login_new(client, app)
    register_url(client, 15, "2026-12-30")
    register_url(client, 17, "2026-12-30")
    for slot, day in ((6, "2027-01-04"), (8, "2027-01-04"), (15, "2027-01-06")):
        assert b"You are registered to" in register_url(client, slot, day).data


def test_registration_window(client, app):
    login_new(client, app)
    assert b"next 14 days" in register_url(client, 15, "2027-01-13").data         # Wed 13/1 08:00 is beyond the window
    assert b"You are registered to" in register_url(client, 8, "2027-01-11").data    # Mon 11/1 18:00 is inside


def test_cannot_register_to_started_training(client, app):
    login_new(client, app)
    assert b"already started" in register_url(client, 11, "2026-12-29").data      # Tuesday 09:00, now is 11:00
    assert b"You are registered to" in register_url(client, 13, "2026-12-29").data   # Tuesday 17:00


def test_unknown_training_is_rejected(client, app):
    login_new(client, app)
    assert b"not in the schedule" in register_url(client, 6, "2027-03-01").data   # nothing scheduled that far


def test_special_two_free_then_paid_and_cancel_rules(client, app):
    tid = login_new(client, app)
    # January 2027 special trainings in the registration window: Mon 4th (slots 7, 9), Wed 6th (slots 16, 18), Mon 11th (slots 7, 9)
    assert b"You are registered to" in register_url(client, 7, "2027-01-04").data
    assert b"You are registered to" in register_url(client, 9, "2027-01-04").data
    assert reg_row(app, tid, 7, "2027-01-04")["charge"] == 0

    # third one of the month needs a payment: first only a confirmation page, nothing is saved
    r = register_url(client, 16, "2027-01-06")
    assert b"needs an extra payment" in r.data
    assert reg_row(app, tid, 16, "2027-01-06") is None
    # a wrong confirmed price is not accepted - it asks again
    assert b"needs an extra payment" in register_url(client, 16, "2027-01-06", confirmed_price="1").data
    price = float(client_price(app, 16, "2027-01-06"))
    r = register_url(client, 16, "2027-01-06", confirmed_price=str(price))
    assert b"payment of" in r.data
    assert float(reg_row(app, tid, 16, "2027-01-06")["charge"]) == price

    # cancelling a FREE registration frees one of the two free places; the paid one is not refunded
    client.post("/trainee/cancel", {"slot_id": 7, "t_date": "2027-01-04"})
    assert float(reg_row(app, tid, 16, "2027-01-06")["charge"]) == price
    assert b"You are registered to" in register_url(client, 18, "2027-01-06").data
    assert reg_row(app, tid, 18, "2027-01-06")["charge"] == 0
    # ... and now both free places are used again
    assert b"needs an extra payment" in register_url(client, 7, "2027-01-11").data


def client_price(app, slot_id, t_date):
    with app.app_context():
        return db.fetch_one("SELECT ST.price FROM Special S JOIN Special_Type ST ON ST.name = S.name "
                            "WHERE S.slot_id = %s AND S.s_date = %s", (slot_id, t_date))["price"]


def test_free_special_quota_is_per_calendar_month_of_the_training(client, app):
    login_new(client, app)
    # Wed 30/12 (December) and Mon 4/1, Wed 6/1 (January) belong to different months
    assert b"You are registered to" in register_url(client, 16, "2026-12-30").data
    assert b"You are registered to" in register_url(client, 18, "2026-12-30").data         # two free ones in December
    assert b"You are registered to" in register_url(client, 7, "2027-01-04").data          # January is a new month
    assert b"You are registered to" in register_url(client, 9, "2027-01-04").data
    assert b"needs an extra payment" in register_url(client, 16, "2027-01-06").data     # third in January


def test_full_training(client, app):
    with app.app_context():
        taken = db.fetch_one("SELECT COUNT(*) n FROM Trainings_Register WHERE slot_id = 7 AND t_date = '2027-01-04' "
                             "AND is_canceled = FALSE")["n"]
        name = db.fetch_one("SELECT name FROM Special WHERE slot_id = 7 AND s_date = '2027-01-04'")["name"]
        db.execute("UPDATE Special_Type SET max_p = %s WHERE name = %s", (max(taken + 1, 1), name))
    login_new(client, app)
    assert b"You are registered to" in register_url(client, 7, "2027-01-04").data      # the last free place
    make_trainee(app, "222222222", "second@fittau.example")
    client.post("/logout")
    client.login("second@fittau.example", "Secret#1")
    assert b"This training is full" in register_url(client, 7, "2027-01-04").data


def test_schedule_shows_only_the_registration_window(client, app):
    login_new(client, app)
    html = client.get("/trainee/schedule").data.decode()
    assert "29/12/2026" in html                  # today (trainings that did not start yet)
    assert "12/01/2027" in html                  # the last day of the window
    assert "13/01/2027" not in html and "28/12/2026" not in html
    assert "09:00 - 10:00" not in html.split("Tuesday, 29/12/2026")[1].split("Wednesday")[0]   # 09:00 already started


def test_schedule_shows_free_places_and_trainer(client, app):
    login_new(client, app)
    html = client.get("/trainee/schedule").data.decode()
    assert "Free places" in html and "Difficulty" in html and "Regular training" in html


def test_inactive_trainees_cannot_use_trainings(client, app):
    make_trainee(app, "333333333", "nodecl@fittau.example", declaration=False)
    client.login("nodecl@fittau.example", "Secret#1")
    assert b"sign the health declaration" in client.get("/trainee/schedule").data
    assert b"sign the health declaration" in register_url(client, 15, "2026-12-30").data
    assert reg_row(app, "333333333", 15, "2026-12-30") is None
    client.post("/trainee/declaration")
    assert b"You are registered to" in register_url(client, 15, "2026-12-30").data


def test_expired_subscription(client, app):
    make_trainee(app, "444444444", "old@fittau.example", plan=None)
    with app.app_context():
        from datetime import datetime
        db.execute("INSERT INTO Purchases VALUES ('444444444', 'Monthly', %s, 249)", (datetime(2026, 10, 1, 9, 0),))
    client.login("old@fittau.example", "Secret#1")
    assert b"subscription has ended" in client.get("/trainee/schedule").data


def test_registration_to_approval_to_purchase_flow(client, app, monkeypatch):
    form = {"full_name": "Dana Levi", "trainee_id": "555555555", "phone_num": "052-1234567", "b_date": "1999-03-04",
            "email": "dana@example.com", "password": "pass1234", "password2": "pass1234", "city": "Tel Aviv",
            "street": "Dizengoff", "house_num": "10"}                      # no health declaration
    r = client.post("/register", form)
    assert b"A manager has to approve" in r.data
    r = client.login("dana@example.com", "pass1234")
    assert b"waiting for manager approval" in r.data
    assert b"waiting for manager approval" in client.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1"}).data
    assert b"waiting for manager approval" in client.get("/trainee/schedule").data

    client.post("/logout")
    client.login("eran.tascesme@fittau.example", "Eran1234!")
    assert b"Dana Levi" in client.get("/manager/approvals").data
    client.post("/manager/approvals/approve", {"trainee_id": "555555555"})
    assert b"Dana Levi" not in client.get("/manager/approvals").data

    client.post("/logout")
    client.login("dana@example.com", "pass1234")
    r = client.post("/trainee/subscription/buy", {"sub_name": "Monthly"})            # step 1: confirmation only
    assert b"Confirm your purchase" in r.data
    with app.app_context():
        assert db.fetch_one("SELECT COUNT(*) n FROM Purchases WHERE trainee_id = '555555555'")["n"] == 0
    assert b'name="confirmed_price" value="249' in r.data                              # the price that was shown
    r = client.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1", "confirmed_price": "249"})
    assert b"valid from 29/12/2026 to 28/01/2027" in r.data
    assert b"sign the health declaration" in client.get("/trainee/schedule").data    # paid, but no declaration
    client.post("/trainee/declaration")
    assert client.get("/trainee/schedule").status_code == 200
    assert b"Trainings you can register" in client.get("/trainee/schedule").data

    # a second purchase starts right after the first period ends (the test clock moves 5 seconds)
    import config
    monkeypatch.setattr(config, "FAKE_NOW", "2026-12-29 11:00:05")
    yearly = float(query_price(app, "Yearly"))
    r = client.post("/trainee/subscription/buy", {"sub_name": "Yearly", "confirm": "1", "confirmed_price": str(yearly)})
    assert b"valid from 29/01/2027 to 28/01/2028" in r.data


def test_registration_validation(client):
    base = {"full_name": "Dana Levi", "trainee_id": "555555555", "phone_num": "052-1234567", "b_date": "1999-03-04",
            "email": "dana@example.com", "password": "pass1234", "password2": "pass1234", "city": "Tel Aviv",
            "street": "Dizengoff", "house_num": "10"}
    for change, message in (({"trainee_id": "123"}, b"9 digits"), ({"email": "nope"}, b"valid email"),
                            ({"password2": "x"}, b"not the same"), ({"house_num": "0"}, b"positive"),
                            ({"b_date": "2999-01-01"}, b"valid birth date"),
                            ({"email": "member1@fittau.example"}, b"email already exists"),
                            ({"trainee_id": "258679665"}, b"ID number already exists"),
                            ({"email": "eran.tascesme@fittau.example"}, b"email already exists")):
        r = client.post("/register", {**base, **change})
        assert message in r.data, change


def test_wrong_password(client):
    assert b"Incorrect email or password" in client.login("member1@fittau.example", "nope").data
    assert b"Incorrect email or password" in client.login("nobody@fittau.example", "x").data


def query_price(app, plan):
    with app.app_context():
        return db.fetch_one("SELECT price FROM Subscription WHERE sub_name = %s", (plan,))["price"]


def test_subscription_price_changed_after_confirmation_page(client, app):
    """The trainee approved 249; the manager raised the price meanwhile - nothing may be charged."""
    email, password = make_trainee(app, "777777777", "late@fittau.example", plan=None)
    client.login(email, password)
    shown = query_price(app, "Monthly")
    assert b"Confirm your purchase" in client.post("/trainee/subscription/buy", {"sub_name": "Monthly"}).data
    with app.app_context():
        db.execute("UPDATE Subscription SET price = %s WHERE sub_name = 'Monthly'", (float(shown) + 51,))
    r = client.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1", "confirmed_price": str(shown)})
    assert b"price of the Monthly plan changed" in r.data
    with app.app_context():
        assert db.fetch_one("SELECT COUNT(*) n FROM Purchases WHERE trainee_id = '777777777'")["n"] == 0
    # approving the new price works, and the charge equals the approved price
    new_price = float(shown) + 51
    r = client.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1", "confirmed_price": str(new_price)})
    assert b"Payment of" in r.data
    with app.app_context():
        assert float(db.fetch_one("SELECT charge FROM Purchases WHERE trainee_id = '777777777'")["charge"]) == new_price
    # a request without any confirmed price is also refused
    client.post("/logout")
    email2, password2 = make_trainee(app, "888888888", "late2@fittau.example", plan=None)
    client.login(email2, password2)
    client.post("/trainee/subscription/buy", {"sub_name": "Monthly", "confirm": "1"})
    with app.app_context():
        assert db.fetch_one("SELECT COUNT(*) n FROM Purchases WHERE trainee_id = '888888888'")["n"] == 0


def test_schedule_filters(member):
    base = member.get("/trainee/schedule").data.decode()
    assert "Showing" not in base
    special = member.get("/trainee/schedule?kind=special").data.decode()
    regular = member.get("/trainee/schedule?kind=regular").data.decode()
    assert "Regular training</strong>" not in special and "Special</span>" in special
    assert "Special</span>" not in regular and "Regular training</strong>" in regular
    assert "Showing" in special and "Clear filters" in special
    # a day filter keeps only that weekday (2027-01-04 is a Monday)
    monday = member.get("/trainee/schedule?day=2").data.decode()
    assert "Monday, 04/01/2027" in monday and "Tuesday, " not in monday
    # nothing matches -> a clear message, not an error
    none = member.get("/trainee/schedule?kind=regular&type=Yoga").data.decode()
    assert "No trainings match these filters" in none


def test_schedule_trainer_filter(member):
    """Trainer ids are 9-digit strings (VARCHAR) - filtering by one must keep his trainings."""
    import re
    page = member.get("/trainee/schedule").data.decode()
    options = re.findall(r'<option value="(\d{9})"[^>]*>([^<]+)</option>', page)
    assert options, "the trainer drop-down should list trainers"
    trainer_id, name = options[0]
    filtered = member.get("/trainee/schedule?trainer=" + trainer_id).data.decode()
    assert "No trainings match these filters" not in filtered
    assert name in filtered
    # every other trainer's name is absent from the table
    for _, other in options[1:]:
        if other != name:
            assert "<td>%s</td>" % other not in filtered

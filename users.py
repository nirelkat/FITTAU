"""FITTAU - user accounts: finding a user by email and registering a new trainee."""
import re
from datetime import date

import clock
import db
from errors import RuleError

ID_RE = re.compile(r"^[0-9]{9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\- ]{7,15}$")


def find_user(email):
    """Look for the email among managers, then trainees. Returns (row, role)."""
    manager = db.fetch_one("SELECT * FROM Managers WHERE LOWER(email) = %s", (email,))
    if manager:
        return manager, "manager"
    trainee = db.fetch_one("SELECT * FROM Trainees WHERE LOWER(email) = %s", (email,))
    return (trainee, "trainee") if trainee else (None, None)


def create_trainee(form):
    """Validate the registration form and insert a new (not yet approved) trainee."""
    f = {k: form.get(k, "").strip() for k in
         ("trainee_id", "full_name", "phone_num", "b_date", "email", "password", "password2",
          "city", "street", "house_num")}
    f["email"] = f["email"].lower()
    if not ID_RE.match(f["trainee_id"]):
        raise RuleError("ID number must be exactly 9 digits.")
    if len(f["full_name"]) < 2:
        raise RuleError("Please enter your full name.")
    if not PHONE_RE.match(f["phone_num"]):
        raise RuleError("Please enter a valid phone number (digits, up to 15 characters).")
    try:
        b_date = date.fromisoformat(f["b_date"])
    except ValueError:
        raise RuleError("Please enter your birth date.")
    today = clock.today()
    if not date(1900, 1, 1) < b_date < today:
        raise RuleError("Please enter a valid birth date.")
    if not EMAIL_RE.match(f["email"]):
        raise RuleError("Please enter a valid email address.")
    if len(f["password"]) < 6:
        raise RuleError("The password must be at least 6 characters long.")
    if f["password"] != f["password2"]:
        raise RuleError("The two passwords are not the same.")
    if not f["city"] or not f["street"]:
        raise RuleError("Please enter your city and street.")
    if not f["house_num"].isdigit() or int(f["house_num"]) < 1:
        raise RuleError("House number must be a positive number.")
    declaration = form.get("h_declaration") == "on"

    with db.transaction() as cur:
        for table, id_col in (("Managers", "m_id"), ("Trainees", "trainee_id")):
            cur.execute("SELECT 1 AS x FROM %s WHERE %s = %%s" % (table, id_col), (f["trainee_id"],))
            if cur.fetchone():
                raise RuleError("A user with this ID number already exists.")
            cur.execute("SELECT 1 AS x FROM %s WHERE LOWER(email) = %%s" % table, (f["email"],))
            if cur.fetchone():
                raise RuleError("A user with this email already exists.")
        cur.execute(
            "INSERT INTO Trainees (trainee_id, full_name, phone_num, b_date, email, password, city, street, "
            "house_num, reg_date, manager_approval, h_declaration) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE, %s)",
            (f["trainee_id"], f["full_name"], f["phone_num"], b_date, f["email"],
             f["password"], f["city"], f["street"], int(f["house_num"]),
             today, declaration))

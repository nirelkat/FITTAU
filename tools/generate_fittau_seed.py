#!/usr/bin/env python3
"""
FITTAU - seed data generator (Part A / Part B starting data).

Writes sql/data_insert.sql (MySQL INSERT statements) that satisfies the project's
"starting data" section:
  * 2 manager accounts, 5 trainers, 50 active + 10 inactive trainees
  * 7 special training types, 2 subscription plans
  * schedule of 4 weeks before the submission date (11.01.2027) and 2 weeks after
    - all regular + special trainings of the weekly table (26 slots per week),
      a trainer for every training (a qualified one for special trainings)
  * registrations, cancellations and extra payments, so all reports return rows

All rules of the assignment are respected while generating:
  registration window of 14 days, max 3 active regular registrations per
  Sunday-Saturday week, capacity (20 regular / max_p special), 2 free special
  registrations per calendar month (counted on active free ones), cancelled
  registrations keep their charge, one training per (slot, date).

Usage:  python3 generate_fittau_seed.py            (writes sql/data_insert.sql)
        python3 generate_fittau_seed.py 2026-12-25  (reference "today")
Then:   run sql/table_creation.sql and afterwards sql/data_insert.sql
"""
import calendar
import os
import random
import sys
from datetime import date, datetime, timedelta

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
SEED = 2027
TODAY = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 12, 25)
SCHEDULE_START = date(2026, 12, 13)      # Sunday, covers 4 weeks before 11.01.2027
SCHEDULE_END = date(2027, 1, 30)         # Saturday, covers 2 weeks after 11.01.2027
OUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sql", "data_insert.sql")
DB_NAME = "fittau"

# Test accounts for the submission details (change freely)
# Passwords are stored as plain text (the assignment does not ask for encryption):
# every user's password is  <first name>1234!   e.g. Eran1234!  /  Inbar1234!

# Names (English). Change these lists to change who appears in the data.
MANAGERS = [
    ("Eran Tascesme", "eran.tascesme@fittau.example"),
    ("Eili Regonis", "eili.regonis@fittau.example"),
]
# (name, qualified special types)
TRAINERS = [
    ("Yechezkel Shraga Reshef", ["HIIT", "CrossFit", "Boxing", "TRX"]),
    ("Daniel Mobsovitz Davidov", ["Spinning", "HIIT", "Yoga"]),
    ("Neta Rabin", ["Yoga", "Pilates", "TRX", "Spinning"]),
    ("Uriel Efraim Singer", ["Boxing", "CrossFit", "HIIT"]),
    ("Shira Mizrahi", ["Pilates", "Spinning", "Yoga", "CrossFit"]),
]
# (name, difficulty 1-5, max participants 1-20, price)
SPECIAL_TYPES = [
    ("HIIT", 4, 15, 35.00),
    ("Spinning", 3, 20, 30.00),
    ("CrossFit", 5, 12, 45.00),
    ("Boxing", 4, 14, 40.00),
    ("Yoga", 2, 18, 30.00),
    ("Pilates", 2, 16, 35.00),
    ("TRX", 3, 10, 40.00),
]
TYPE_POPULARITY = {"HIIT": 1.2, "Spinning": 1.1, "CrossFit": 0.8, "Boxing": 1.0,
                   "Yoga": 1.1, "Pilates": 0.9, "TRX": 0.8}
SUBSCRIPTIONS = [("Monthly", 249.00, 1), ("Yearly", 2490.00, 12)]

# Weekly schedule (weekday 1 = Sunday ... 7 = Saturday), one hour per training.
# Sun 5 special | Mon 2 regular + 2 special | Tue 5 special | Wed 2 regular + 2 special
# Thu 5 special | Fri 2 special | Sat 1 special  -> 4 regular + 22 special
SCHEDULE = [
    (1, "07:00:00", True), (1, "09:00:00", True), (1, "12:00:00", True), (1, "17:00:00", True), (1, "19:00:00", True),
    (2, "08:00:00", False), (2, "10:00:00", True), (2, "18:00:00", False), (2, "20:00:00", True),
    (3, "07:00:00", True), (3, "09:00:00", True), (3, "12:00:00", True), (3, "17:00:00", True), (3, "19:00:00", True),
    (4, "08:00:00", False), (4, "10:00:00", True), (4, "18:00:00", False), (4, "20:00:00", True),
    (5, "07:00:00", True), (5, "09:00:00", True), (5, "12:00:00", True), (5, "17:00:00", True), (5, "19:00:00", True),
    (6, "08:00:00", True), (6, "10:00:00", True),
    (7, "19:00:00", True),
]

FIRST_NAMES = ["Noa", "Adam", "Tamar", "Yonatan", "Maya", "Omer", "Shir", "Itai", "Lior", "Ron", "Dana", "Amit",
               "Yael", "Eyal", "Roni", "Guy", "Michal", "Nir", "Tal", "Gal", "Hila", "Avi", "Liat", "Ido", "Sivan",
               "Oren", "Keren", "Barak", "Noy", "Alon", "Rotem", "Dor", "Efrat", "Nadav", "Inbar", "Yuval",
               "Moran", "Ben", "Talia", "Erez", "Meital", "Roy", "Lihi", "Asaf", "Ayelet", "Elad", "Renana",
               "Matan", "Orly", "Shahar"]
LAST_NAMES = ["Cohen", "Levi", "Mizrahi", "Peretz", "Biton", "Dahan", "Avraham", "Friedman", "Katz", "Azulay",
              "Shapira", "Golan", "Barak", "Segal", "Weiss", "Harel", "Ben David", "Amar", "Navon", "Sasson",
              "Gabay", "Hadad", "Ohana", "Malka", "Ziv", "Carmi", "Erez", "Shalom", "Raz", "Tzur"]
CITIES = ["Tel Aviv", "Ramat Gan", "Givatayim", "Herzliya", "Petah Tikva", "Holon", "Bat Yam", "Rishon LeZion"]
STREETS = ["Herzl", "Rothschild", "Ben Yehuda", "Dizengoff", "Allenby", "Jabotinsky", "Weizmann", "Begin",
           "Ha'Yarkon", "Ibn Gabirol", "Arlozorov", "Hertzl"]

rng = random.Random(SEED)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def add_months(d, n):
    y, m = divmod(d.year * 12 + (d.month - 1) + n, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def sql_weekday(d):                      # 1 = Sunday ... 7 = Saturday (same as MySQL DAYOFWEEK)
    return (d.weekday() + 1) % 7 + 1


def week_start(d):                       # Sunday of d's Sunday-Saturday week
    return d - timedelta(days=(d.weekday() + 1) % 7)


def rand_date(a, b):
    return a + timedelta(days=rng.randint(0, (b - a).days))


def rand_dt(d):
    return datetime(d.year, d.month, d.day, rng.randint(8, 21), rng.randint(0, 59), rng.randint(0, 59))


_used_ids = set()


def new_id():
    while True:
        v = str(rng.randint(200000000, 399999999))
        if v not in _used_ids:
            _used_ids.add(v)
            return v


def phone():
    return "05%d-%07d" % (rng.randint(0, 8), rng.randint(0, 9999999))


def plain_password(full_name):
    """Test password of a user: first name + 1234!"""
    return full_name.split()[0] + "1234!"


def q(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, datetime):
        return "'%s'" % v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return "'%s'" % v.isoformat()
    if isinstance(v, (int, float)):
        return "%.2f" % v if isinstance(v, float) else str(v)
    return "'%s'" % str(v).replace("\\", "\\\\").replace("'", "''")


def weighted_sample(items, weights, k):
    items, weights, out = list(items), list(weights), []
    for _ in range(min(k, len(items))):
        r = rng.random() * sum(weights)
        acc = 0
        for i, w in enumerate(weights):
            acc += w
            if acc >= r:
                out.append(items.pop(i))
                weights.pop(i)
                break
    return out


# ----------------------------------------------------------------------------
# Staff
# ----------------------------------------------------------------------------
managers = []
for i, (name, email) in enumerate(MANAGERS):
    managers.append(dict(id=new_id(), name=name, phone=phone(), b_date=rand_date(date(1972, 1, 1), date(1986, 12, 31)),
                         email=email, pw=plain_password(name)))

trainers = []
for name, quals in TRAINERS:
    trainers.append(dict(id=new_id(), name=name, phone=phone(), b_date=rand_date(date(1980, 1, 1), date(2000, 12, 31)),
                         quals=quals))

# ----------------------------------------------------------------------------
# Trainees: 50 active + 10 inactive, ages spread over all five report groups
# ----------------------------------------------------------------------------
ages = ([rng.randint(19, 25) for _ in range(8)] + [rng.randint(26, 35) for _ in range(18)] +
        [rng.randint(36, 45) for _ in range(14)] + [rng.randint(46, 55) for _ in range(12)] +
        [rng.randint(56, 68) for _ in range(8)])
rng.shuffle(ages)
name_pool = [(f, l) for f in FIRST_NAMES for l in LAST_NAMES]
rng.shuffle(name_pool)

trainees = []
for i in range(60):
    f, l = name_pool[i]
    age = ages[i]
    b = add_months(TODAY, -12 * age) - timedelta(days=rng.randint(1, 360))
    if i == 0:
        email = "member1@fittau.example"
    elif i == 1:
        email = "member2@fittau.example"
    else:
        email = "%s.%s%d@example.com" % (f.lower(), l.lower().replace(" ", ""), i)
    trainees.append(dict(id=new_id(), name="%s %s" % (f, l), phone=phone(), b_date=b, email=email, pw=plain_password(f),
                         city=rng.choice(CITIES), street=rng.choice(STREETS), house=rng.randint(1, 120),
                         approved=True, h_decl=True, reg_date=None, purchases=[], active=(i < 50),
                         reg_pref=rng.choice([0, 1, 1, 2]), spec_pref=rng.choice([0, 1, 1, 1, 2, 2])))

PLAN = {n: (p, m) for n, p, m in SUBSCRIPTIONS}

# purchases: list of (datetime, plan)
for i, t in enumerate(trainees):
    if i < 10:                                           # active, yearly
        t["purchases"] = [(rand_dt(rand_date(date(2026, 7, 1), date(2026, 12, 10))), "Yearly")]
    elif i < 50:                                         # active, monthly
        ps = [(rand_dt(rand_date(date(2026, 12, 12), date(2026, 12, 24))), "Monthly")]
        if i < 20:                                       # renewed before the previous month ended
            ps.insert(0, (rand_dt(rand_date(date(2026, 11, 13), date(2026, 11, 30))), "Monthly"))
        t["purchases"] = ps
    elif i < 54:                                         # waiting for manager approval
        t["approved"] = False
        t["h_decl"] = (i % 2 == 0)
        t["reg_date"] = rand_date(date(2026, 12, 18), date(2026, 12, 24))
    elif i < 56:                                         # approved, no health declaration, no purchase
        t["h_decl"] = False
        t["reg_date"] = rand_date(date(2026, 12, 1), date(2026, 12, 15))
    else:                                                # subscription expired
        t["purchases"] = [(rand_dt(rand_date(date(2026, 8, 5), date(2026, 10, 15))), "Monthly")]
    if t["reg_date"] is None:
        first = min(p[0] for p in t["purchases"]).date()
        t["reg_date"] = first - timedelta(days=rng.randint(1, 45))

# subscription intervals: new period starts on purchase day, or right after the last period ends
for t in trainees:
    t["intervals"] = []
    last_end = None
    for dt, plan in sorted(t["purchases"]):
        start = dt.date()
        if last_end is not None and last_end > start:
            start = last_end
        end = add_months(start, PLAN[plan][1])           # exclusive
        t["intervals"].append((start, end))
        last_end = end


def valid_on(t, d):
    return t["approved"] and t["h_decl"] and any(a <= d < b for a, b in t["intervals"])


# ----------------------------------------------------------------------------
# Weekly slots and trainings
# ----------------------------------------------------------------------------
slots = [dict(id=i + 1, weekday=w, start=s, is_spec=sp) for i, (w, s, sp) in enumerate(SCHEDULE)]
types = {n: dict(name=n, diff=d, max_p=m, price=p) for n, d, m, p in SPECIAL_TYPES}


def popularity(slot):
    h = int(slot["start"][:2])
    if h >= 17:
        base = 1.0
    elif h >= 12:
        base = 0.5
    elif h < 10:
        base = 0.7
    else:
        base = 0.6
    return base * (0.8 if slot["weekday"] in (6, 7) else 1.0)


trainings = []
d = SCHEDULE_START
while d <= SCHEDULE_END:
    for s in slots:
        if s["weekday"] == sql_weekday(d):
            tr = dict(slot=s, date=d, type=None, regs=[], start_dt=datetime.combine(d, datetime.strptime(s["start"], "%H:%M:%S").time()))
            if s["is_spec"]:
                names = list(types)
                tr["type"] = weighted_sample(names, [TYPE_POPULARITY[n] for n in names], 1)[0]
                pool = [t for t in trainers if tr["type"] in t["quals"]]
                tr["cap"] = types[tr["type"]]["max_p"]
            else:
                pool = trainers
                tr["cap"] = 20
            tr["trainer"] = rng.choice(pool)
            tr["manager"] = rng.choice(managers)
            tr["pop"] = popularity(s) * (TYPE_POPULARITY[tr["type"]] if tr["type"] else 1.0)
            trainings.append(tr)
    d += timedelta(days=1)

empty = set(rng.sample(range(len(trainings)), 8))         # a few trainings nobody registers to

# ----------------------------------------------------------------------------
# Registrations (candidate pairs first, then applied in chronological order)
# ----------------------------------------------------------------------------
window_end = TODAY + timedelta(days=14)
by_week = {}
for idx, tr in enumerate(trainings):
    by_week.setdefault(week_start(tr["date"]), []).append(idx)

pairs = []
for t in trainees:
    if not t["intervals"]:
        continue
    for w, idxs in sorted(by_week.items()):
        cand = [i for i in idxs if i not in empty and trainings[i]["date"] <= window_end
                and valid_on(t, trainings[i]["date"])]
        reg_c = [i for i in cand if not trainings[i]["slot"]["is_spec"]]
        spc_c = [i for i in cand if trainings[i]["slot"]["is_spec"]]
        k_reg = max(0, min(3, t["reg_pref"] + rng.choice([-1, 0, 0, 1])))
        k_spc = max(0, t["spec_pref"] + rng.choice([-1, 0, 0, 1]))
        for i in weighted_sample(reg_c, [trainings[j]["pop"] for j in reg_c], k_reg):
            pairs.append((i, t))
        for i in weighted_sample(spc_c, [trainings[j]["pop"] for j in spc_c], k_spc):
            pairs.append((i, t))

pairs.sort(key=lambda p: (trainings[p[0]]["start_dt"], rng.random()))
active_reg_week = {}                                      # (trainee id, week) -> active regular count
active_free_month = {}                                    # (trainee id, year, month) -> active free special
registrations = []
for i, t in pairs:
    tr = trainings[i]
    active = sum(1 for r in tr["regs"] if not r["canceled"])
    if active >= tr["cap"]:
        continue
    is_spec = tr["slot"]["is_spec"]
    canceled = rng.random() < 0.12
    if is_spec:
        key = (t["id"], tr["date"].year, tr["date"].month)
        charge = 0.0 if active_free_month.get(key, 0) < 2 else types[tr["type"]]["price"]
    else:
        key = (t["id"], week_start(tr["date"]))
        if active_reg_week.get(key, 0) >= 3 and not canceled:
            continue
        charge = 0.0
    if not canceled:
        if is_spec and charge == 0.0:
            active_free_month[key] = active_free_month.get(key, 0) + 1
        elif not is_spec:
            active_reg_week[key] = active_reg_week.get(key, 0) + 1
    r = dict(training=tr, trainee=t, charge=charge, canceled=canceled)
    tr["regs"].append(r)
    registrations.append(r)

# ----------------------------------------------------------------------------
# Write SQL
# ----------------------------------------------------------------------------
lines = ["-- FITTAU seed data (generated by generate_fittau_seed.py, reference date %s)" % TODAY.isoformat(),
         "USE %s;" % DB_NAME, ""]


def insert(table, cols, rows):
    if not rows:
        return
    lines.append("-- %s (%d rows)" % (table, len(rows)))
    for k in range(0, len(rows), 100):
        chunk = rows[k:k + 100]
        lines.append("INSERT INTO %s (%s) VALUES" % (table, ", ".join(cols)))
        lines.append(",\n".join("  (" + ", ".join(q(v) for v in r) + ")" for r in chunk) + ";")
    lines.append("")


insert("Managers", ["m_id", "full_name", "phone_num", "b_date", "email", "password"],
       [(m["id"], m["name"], m["phone"], m["b_date"], m["email"], m["pw"]) for m in managers])
insert("Trainer", ["trainer_id", "full_name", "phone_num", "b_date", "remove_date"],
       [(t["id"], t["name"], t["phone"], t["b_date"], None) for t in trainers])
insert("Special_Type", ["name", "difficulty", "max_p", "price"],
       [(v["name"], v["diff"], v["max_p"], float(v["price"])) for v in types.values()])
insert("Qualification", ["name", "trainer_id"], [(n, t["id"]) for t in trainers for n in t["quals"]])
insert("Subscription", ["sub_name", "price", "dur_month"], [(n, float(p), m) for n, p, m in SUBSCRIPTIONS])
insert("Weekly_Time_Slot", ["slot_id", "weekday", "start_time", "is_spec"],
       [(s["id"], s["weekday"], s["start"], s["is_spec"]) for s in slots])
insert("Trainees", ["trainee_id", "full_name", "phone_num", "b_date", "email", "password", "city", "street",
                    "house_num", "reg_date", "manager_approval", "h_declaration"],
       [(t["id"], t["name"], t["phone"], t["b_date"], t["email"], t["pw"], t["city"], t["street"], t["house"],
         t["reg_date"], t["approved"], t["h_decl"]) for t in trainees])
insert("Purchases", ["trainee_id", "sub_name", "date_time", "charge"],
       [(t["id"], plan, dt, float(PLAN[plan][0])) for t in trainees for dt, plan in sorted(t["purchases"])])
insert("Trainings", ["slot_id", "t_date", "trainer_id", "assign_m_id"],
       [(tr["slot"]["id"], tr["date"], tr["trainer"]["id"], tr["manager"]["id"]) for tr in trainings])
insert("Special", ["slot_id", "s_date", "name"],
       [(tr["slot"]["id"], tr["date"], tr["type"]) for tr in trainings if tr["type"]])
insert("Trainings_Register", ["slot_id", "t_date", "trainee_id", "charge", "is_canceled"],
       [(r["training"]["slot"]["id"], r["training"]["date"], r["trainee"]["id"], float(r["charge"]), r["canceled"])
        for r in registrations])

with open(OUT_FILE, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print("wrote", OUT_FILE)
print("managers %d, trainers %d, trainees %d (active %d), special types %d, trainings %d, registrations %d (cancelled %d)" % (
    len(managers), len(trainers), len(trainees), sum(1 for t in trainees if t["active"]), len(types), len(trainings),
    len(registrations), sum(1 for r in registrations if r["canceled"])))

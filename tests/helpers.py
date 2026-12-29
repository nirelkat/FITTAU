"""Shared helpers for the rule tests."""
from datetime import datetime


import db


def make_trainee(app, trainee_id="111111111", email="new@fittau.example", plan="Yearly", declaration=True,
                 approved=True, password="Secret#1"):
    """Insert an approved trainee with an active (yearly) subscription and no registrations."""
    with app.app_context():
        db.execute("INSERT INTO Trainees (trainee_id, full_name, phone_num, b_date, email, password, city, street, "
                   "house_num, reg_date, manager_approval, h_declaration) VALUES "
                   "(%s, 'Test Person', '050-0000000', '1995-05-05', %s, %s, 'Haifa', 'Main', 5, '2026-12-01', %s, %s)",
                   (trainee_id, email, password, approved, declaration))
        if plan:
            db.execute("INSERT INTO Purchases (trainee_id, sub_name, date_time, charge) VALUES (%s, %s, %s, 100)",
                       (trainee_id, plan, datetime(2026, 12, 20, 9, 0)))
    return email, password


def register_url(client, slot_id, t_date, **extra):
    return client.post("/trainee/register", {"slot_id": slot_id, "t_date": t_date, **extra})


def reg_row(app, trainee_id, slot_id, t_date):
    with app.app_context():
        return db.fetch_one("SELECT * FROM Trainings_Register WHERE trainee_id = %s AND slot_id = %s AND t_date = %s",
                            (trainee_id, slot_id, t_date))

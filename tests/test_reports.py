"""The reports of the web site give the same numbers as the Part A reports (reference time 25/12/2026 12:00)."""
import config
import reports
from conftest import NOW


def at(monkeypatch, app, when):
    monkeypatch.setattr(config, "FAKE_NOW", when)
    import clock
    return clock.now()


def test_age_report_matches_part_a(app, monkeypatch):
    now = at(monkeypatch, app, "2026-12-25 12:00:00")
    with app.app_context():
        rows = reports.age_groups(now)
    assert [r["age_group"] for r in rows] == reports.AGE_GROUPS
    assert [r["trainees_amount"] for r in rows] == [8, 14, 9, 12, 4]
    assert [r["reg_amount"] for r in rows] == [16, 41, 30, 40, 19]
    assert [r["spec_amount"] for r in rows] == [0, 6, 8, 4, 3]
    assert [(r["morning_amount"], r["noon_amount"], r["evening_amount"]) for r in rows][0] == (7, 0, 9)
    assert sum(r["reg_amount"] for r in rows) == 146
    assert sum(float(r["total_charge"]) for r in rows) == 225


def test_occupancy_report_matches_part_a(app, monkeypatch):
    now = at(monkeypatch, app, "2026-12-25 12:00:00")
    with app.app_context():
        rows = reports.occupancy_by_slot(now)
    assert len(rows) == 26
    top = rows[0]
    assert (top["weekday"], str(top["start_time"])[:5], top["t_type"], top["avg_parts"]) == ("Wednesday", "08:00:00"[:5], "regular", 10.5)
    assert rows[1]["avg_parts"] == 9.5
    assert [r["avg_parts"] for r in rows] == sorted((r["avg_parts"] for r in rows), reverse=True)
    assert all(r["trainings_amount"] in (1, 2) for r in rows)


def test_reports_only_count_held_trainings_and_active_registrations(app, monkeypatch):
    early = at(monkeypatch, app, "2026-12-14 00:00:00")          # the schedule starts on 13/12
    with app.app_context():
        daily = reports.daily_summary(early)
        assert [str(r["t_date"]) for r in daily] == ["2026-12-13"]
        later = at(monkeypatch, app, "2026-12-31 23:00:00")
        total_active = sum(r["amount_active_reg"] for r in reports.daily_summary(later))
        trainers = reports.trainer_activity(later)
        assert sum(r["regular_reg_amount"] + r["spec_reg_amount"] for r in trainers) == total_active
        cancelled = sum(r["amount_cancel_reg"] for r in reports.daily_summary(later))
    assert cancelled > 0


def test_entitlement_report_counts_paid_registrations_even_if_cancelled(app, monkeypatch):
    now = at(monkeypatch, app, "2026-12-31 23:00:00")
    with app.app_context():
        rows = reports.special_entitlement(now)
    assert rows and all(r["free_reg"] <= 2 for r in rows)
    assert all(float(r["total_charge"]) >= 0 for r in rows)
    assert any(r["paid_reg"] > 0 for r in rows)


def test_revenue_report(app):
    with app.app_context():
        rows = reports.revenue_by_month()
        k = reports.kpis(__import__("clock").now())
    assert abs(sum(r["sub_revenue"] for r in rows) - k["subscription_revenue"]) < 0.01
    assert abs(sum(r["extra_revenue"] for r in rows) - k["extra_revenue"]) < 0.01
    assert k["active_subscribers"] == 50 and k["pending_approval"] == 4


def test_report_pages_render_with_decimal_numbers(admin, monkeypatch):
    """MySQL returns SUM() as Decimal; the report pages must not choke on it (Decimal * float fails)."""
    from decimal import Decimal
    import reports

    def wrap(loader):
        def load(now):
            return [{k: (Decimal(v) if isinstance(v, int) and not isinstance(v, bool) else v) for k, v in r.items()}
                    for r in loader(now)]
        return load
    for key in reports.REPORTS:
        monkeypatch.setitem(reports.REPORTS[key], "load", wrap(reports.REPORTS[key]["load"]))
    for key in reports.REPORTS:
        response = admin.get("/manager/reports/%s" % key)
        assert response.status_code == 200, key

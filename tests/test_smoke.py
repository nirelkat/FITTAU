"""Every page loads for the right user, and the seed data gives the expected picture."""
import pytest

from conftest import query

MANAGER_PAGES = ["/manager/", "/manager/approvals", "/manager/subscribers", "/manager/subscribers?show=active",
                 "/manager/trainers", "/manager/types", "/manager/trainings", "/manager/trainings/new",
                 "/manager/prices", "/manager/reports"]
REPORT_KEYS = ["occupancy", "age", "trainers", "entitlement", "daily", "revenue"]


def test_home_and_login_pages(client):
    for url in ("/", "/login", "/register"):
        assert client.get(url).status_code == 200


@pytest.mark.parametrize("url", MANAGER_PAGES + ["/manager/reports/%s" % k for k in REPORT_KEYS])
def test_manager_pages_load(admin, url):
    r = admin.get(url)
    assert r.status_code == 200, url
    assert b"Traceback" not in r.data


@pytest.mark.parametrize("url", ["/trainee/", "/trainee/subscription", "/trainee/schedule", "/trainee/my-trainings"])
def test_trainee_pages_load(member, url):
    assert member.get(url).status_code == 200


def test_pages_are_protected(client, member):
    anon = client
    anon.post("/logout")
    r = anon.get("/manager/")
    assert b"Please log in as a manager" in r.data
    r = anon.get("/trainee/schedule")
    assert b"Please log in as a trainee" in r.data


def test_trainee_cannot_open_manager_pages(member):
    assert member.get("/manager/").status_code == 403
    assert member.get("/manager/reports").status_code == 403


def test_manager_cannot_open_trainee_pages(admin):
    r = admin.get("/trainee/schedule")
    assert b"Please log in as a trainee" in r.data


def test_csrf_is_required(app):
    c = app.test_client()
    r = c.post("/login", data={"email": "x@y.zz", "password": "p"})
    assert r.status_code == 400


def test_seed_matches_requirements(app):
    n = lambda sql: query(app, sql)[0]["n"]
    assert n("SELECT COUNT(*) n FROM Managers") >= 2
    assert n("SELECT COUNT(*) n FROM Trainer") >= 5
    assert n("SELECT COUNT(*) n FROM Special_Type") == 7


def test_status_counts_from_seed(admin):
    html = admin.get("/manager/reports").data.decode()
    # 50 active, 6 inactive (4 expired + 2 without declaration), 4 waiting for approval
    import re
    nums = re.findall(r'<span class="num">([^<]+)</span><span>(Active subscribers|Inactive subscribers|Waiting for approval)', html)
    assert dict((b, a) for a, b in nums) == {"Active subscribers": "50", "Inactive subscribers": "6", "Waiting for approval": "4"}


def test_every_manager_route_is_protected(app):
    """No manager page may be reachable without a manager login (all routes start with /manager)."""
    client = app.test_client()
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/manager") and "GET" in rule.methods:
            url = rule.rule.replace("<int:slot_id>", "1").replace("<t_date>", "2026-12-30") \
                .replace("<trainee_id>", "x").replace("<trainer_id>", "x").replace("<key>", "occupancy")
            response = client.get(url)
            assert response.status_code == 302 and "/login" in response.headers["Location"], rule.rule


def test_all_endpoints_used_in_templates_exist(app):
    import glob, re
    endpoints = {r.endpoint for r in app.url_map.iter_rules()}
    names = set()
    for path in glob.glob("templates/**/*.html", recursive=True) + ["security.py", "app.py"]:
        names |= set(re.findall(r"url_for\(\s*['\"]([a-z_]+)['\"]", open(path).read()))
    assert names - endpoints == set()

import os
import shutil
import sys

import pytest

HERE = os.path.dirname(__file__)
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import config                                           # noqa: E402
import db                                               # noqa: E402
import sqlite_shim                                      # noqa: E402

NOW = "2026-12-29 11:00:00"                              # a Tuesday


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("db") / "template.sqlite")
    sqlite_shim.build_database(path, os.path.join(ROOT, "sql", "table_creation.sql"), os.path.join(ROOT, "sql", "data_insert.sql"))
    return path


@pytest.fixture
def app(template_db, tmp_path, monkeypatch):
    """A fresh copy of the seeded database for every test, and a fixed 'now'."""
    path = str(tmp_path / "test.sqlite")
    shutil.copy(template_db, path)
    monkeypatch.setattr(config, "FAKE_NOW", NOW)
    monkeypatch.setattr(db, "connect", lambda: sqlite_shim.FakeConnection(path))
    import app as app_module
    application = app_module.app
    application.config["TESTING"] = True
    return application


class Client:
    """Test client that adds the CSRF token to every POST."""
    def __init__(self, flask_client):
        self.c = flask_client

    def token(self):
        with self.c.session_transaction() as s:
            if "csrf_token" not in s:
                self.c.get("/login")
        with self.c.session_transaction() as s:
            return s["csrf_token"]

    def get(self, url, **kw):
        return self.c.get(url, follow_redirects=kw.pop("follow", True), **kw)

    def post(self, url, data=None, follow=True):
        data = dict(data or {})
        data["csrf_token"] = self.token()
        return self.c.post(url, data=data, follow_redirects=follow)

    def login(self, email, password):
        return self.post("/login", {"email": email, "password": password})


@pytest.fixture
def client(app):
    return Client(app.test_client())


@pytest.fixture
def member(client):
    client.login("member1@fittau.example", "Inbar1234!")
    return client


@pytest.fixture
def admin(client):
    client.login("eran.tascesme@fittau.example", "Eran1234!")
    return client


def query(app, sql, params=()):
    with app.app_context():
        return db.fetch_all(sql, params)

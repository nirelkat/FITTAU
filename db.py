"""FITTAU - database access (MySQL through mysql-connector-python).

Pattern from the course (exercise 6):
  * one connection per request, kept on Flask's `g` and closed automatically
    when the request ends (teardown_appcontext);
  * a `with` helper that gives a dictionary cursor.

Added for this project: `transaction()` for actions that must succeed or fail
as a whole (registering to a training, buying a subscription, ...), and a few
shortcuts (`fetch_all`, `fetch_one`, `execute`) so routes stay short.
All SQL uses %s placeholders - values are never pasted into the query text.
"""
from contextlib import contextmanager

from flask import current_app, g


def connect():
    """Open a new MySQL connection with the settings from config.py."""
    import mysql.connector                      # imported here so tests can run without it

    cfg = current_app.config
    return mysql.connector.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        charset="utf8mb4",
        autocommit=True,                        # single statements are saved immediately
    )


def get_db():
    """The connection of the current request (opened on first use)."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


@contextmanager
def db_cursor():
    """`with db_cursor() as cur:` - a cursor whose rows are dictionaries."""
    cur = get_db().cursor(dictionary=True, buffered=True)
    try:
        yield cur
    finally:
        cur.close()


@contextmanager
def transaction():
    """All statements inside the `with` block are committed together, or none.

    Rows read with `SELECT ... FOR UPDATE` stay locked until the block ends, which
    stops two trainees from taking the last free place at the same time.
    """
    conn = get_db()
    cur = conn.cursor(dictionary=True, buffered=True)
    conn.start_transaction()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


# ---------------------------------------------------------------------------
# Shortcuts for single statements
# ---------------------------------------------------------------------------
def fetch_all(sql, params=()):
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(sql, params=()):
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql, params=()):
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount

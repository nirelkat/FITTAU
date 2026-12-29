"""Lets the test-suite run the real application code without a MySQL server.

The schema (with its CHECK constraints) and the seed data are loaded into a SQLite
file, and this wrapper makes sqlite3 look like the small part of mysql-connector
that db.py uses (dictionary cursors, %s placeholders, start_transaction, ...).
It is used by the tests only - the application itself always talks to MySQL.
"""
import re
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

# MySQL-like types: dates as date objects, TIME as timedelta, DECIMAL as Decimal
sqlite3.register_adapter(date, lambda d: d.isoformat())
sqlite3.register_adapter(datetime, lambda d: d.isoformat(" "))
sqlite3.register_adapter(Decimal, float)
sqlite3.register_converter("date", lambda b: date.fromisoformat(b.decode()))
sqlite3.register_converter("datetime", lambda b: datetime.fromisoformat(b.decode()))
sqlite3.register_converter("decimal", lambda b: Decimal(b.decode()))


def _time(b):
    h, m, s = (int(x) for x in b.decode().split(":"))
    return timedelta(hours=h, minutes=m, seconds=s)


sqlite3.register_converter("time", _time)


def _dict_row(cursor, row):
    return {d[0]: v for d, v in zip(cursor.description, row)}


class FakeCursor:
    def __init__(self, conn):
        self._cur = conn.cursor()
        self._cur.row_factory = _dict_row

    @staticmethod
    def translate(sql):
        sql = sql.replace("%s", "?")
        return re.sub(r"\s+FOR UPDATE", "", sql)

    def execute(self, sql, params=()):
        self._cur.execute(self.translate(sql), tuple(params))

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    @property
    def rowcount(self):
        return self._cur.rowcount

    def close(self):
        self._cur.close()


class FakeConnection:
    def __init__(self, path):
        self._conn = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES, isolation_level=None)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.create_function("YEAR", 1, lambda v: int(str(v)[:4]))
        self._conn.create_function("MONTH", 1, lambda v: int(str(v)[5:7]))
        self._conn.create_function("REGEXP", 2, lambda pattern, v: re.search(pattern, v or "") is not None)

    def cursor(self, dictionary=True, buffered=True):
        return FakeCursor(self._conn)

    def start_transaction(self):
        self._conn.execute("BEGIN IMMEDIATE")

    def commit(self):
        if self._conn.in_transaction:
            self._conn.execute("COMMIT")

    def rollback(self):
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    def close(self):
        self._conn.close()


def build_database(path, schema_file, seed_file):
    """Create a SQLite file from the project's MySQL schema + seed scripts."""
    conn = FakeConnection(path)
    for file in (schema_file, seed_file):
        script = open(file, encoding="utf-8").read()
        script = re.sub(r"CREATE DATABASE[^;]*;|USE [^;]*;", "", script)
        conn._conn.executescript(script)
    conn.close()

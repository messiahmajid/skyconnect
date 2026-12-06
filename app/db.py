"""Database access layer (Assignment 3: relational operational store).

All SQL uses parameter binding. Each request gets one connection, closed on teardown.
"""
import os
import sqlite3
from datetime import datetime

from flask import current_app, g

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")
TS_FMT = "%Y-%m-%dT%H:%M:%S"


def now_ts() -> str:
    return datetime.now().strftime(TS_FMT)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(
            current_app.config["DATABASE"],
            timeout=5,
            isolation_level=None,  # we control transactions explicitly
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        g.db = conn
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


class transaction:
    """BEGIN IMMEDIATE ... COMMIT / ROLLBACK as one unit.

    IMMEDIATE takes the write lock at the start, so two requests cannot both
    read "1 seat left" and both take it (Assignment 3, concurrency).
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
        return False


def query_one(sql, params=()):
    return get_db().execute(sql, params).fetchone()


def query_all(sql, params=()):
    return get_db().execute(sql, params).fetchall()


def audit(conn, actor_id, action, entity, entity_id, detail):
    conn.execute(
        "INSERT INTO audit_log (actor_id, action, entity, entity_id, detail, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (actor_id, action, entity, entity_id, detail, now_ts()),
    )


def get_setting(key, default=None):
    row = query_one("SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def is_initialised(path: str) -> bool:
    if not os.path.exists(path):
        return False
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone() is not None
    finally:
        conn.close()


def init_db(path: str):
    """Create a fresh database file with the schema and synthetic seed data."""
    from .seed import seed

    if os.path.exists(path):
        os.remove(path)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        conn.executescript(fh.read())
    seed(conn)
    conn.close()

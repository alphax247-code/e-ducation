"""Thin sqlite3 helpers: plain SQL, no ORM."""
import os
import sqlite3
from contextlib import contextmanager

from .core.context import current_app, g


MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE payments ADD COLUMN confirmed_at INTEGER",
    "ALTER TABLE chat ADD COLUMN nonce TEXT",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_chat_nonce ON chat(lesson_id, user_id, nonce)",
    "ALTER TABLE users ADD COLUMN phone TEXT",
    "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN phone_verified INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT 'en'",
    "ALTER TABLE staff ADD COLUMN last_seen INTEGER NOT NULL DEFAULT 0",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone ON users(phone) WHERE phone IS NOT NULL",
    # v4: gateway, payouts, library rights
    "ALTER TABLE payments ADD COLUMN provider TEXT NOT NULL DEFAULT 'manual'",
    "ALTER TABLE payments ADD COLUMN external_id TEXT",
    "ALTER TABLE payments ADD COLUMN msisdn TEXT",
    "ALTER TABLE payments ADD COLUMN failure TEXT",
    "ALTER TABLE payments ADD COLUMN updated_at INTEGER",
    "ALTER TABLE payouts ADD COLUMN provider TEXT NOT NULL DEFAULT 'manual'",
    "ALTER TABLE payouts ADD COLUMN external_id TEXT",
    "ALTER TABLE payouts ADD COLUMN failure TEXT",
    "ALTER TABLE payouts ADD COLUMN paid_at INTEGER",
    "ALTER TABLE payouts ADD COLUMN needs_review INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE library_items ADD COLUMN price_cents INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE library_items ADD COLUMN rights_class TEXT NOT NULL DEFAULT 'third_party'",
    "ALTER TABLE library_items ADD COLUMN pricing TEXT NOT NULL DEFAULT 'none'",
    "ALTER TABLE library_items ADD COLUMN holder_id INTEGER",
    "ALTER TABLE library_items ADD COLUMN holder_percent INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE library_items ADD COLUMN disputed INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE schools ADD COLUMN predicted_students INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE schools ADD COLUMN plan_tier TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE schools ADD COLUMN plan_max INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE schools ADD COLUMN paid_until INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE payments ADD COLUMN school_id INTEGER",
    "ALTER TABLE payments ADD COLUMN tier TEXT",
    "ALTER TABLE payments ADD COLUMN months INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE courses ADD COLUMN school_id INTEGER",
    "ALTER TABLE courses ADD COLUMN school_class_id INTEGER",
    "ALTER TABLE courses ADD COLUMN school_subject_id INTEGER",
    "ALTER TABLE library_items ADD COLUMN school_id INTEGER",
    "UPDATE library_items SET rights_class='original' WHERE collection='original' AND rights_class='third_party'",
]


def connect(data_dir):
    conn = sqlite3.connect(os.path.join(data_dir, "education.db"), isolation_level=None, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(data_dir):
    os.makedirs(os.path.join(data_dir, "files"), exist_ok=True)
    os.makedirs(os.path.join(data_dir, "recordings"), exist_ok=True)
    conn = connect(data_dir)
    conn.execute("PRAGMA journal_mode = WAL")
    with open(os.path.join(os.path.dirname(__file__), "schema.sql"), encoding="utf-8") as fh:
        conn.executescript(fh.read())
    for statement in MIGRATIONS:  # add columns to databases created by earlier versions
        try:
            conn.execute(statement)
        except sqlite3.OperationalError:
            pass
    conn.close()


def db():
    if "db" not in g:
        g.db = connect(current_app.config["DATA_DIR"])
    return g.db


def close(_exc=None):
    conn = g.pop("db", None)
    if conn:
        conn.close()


def one(sql, *args):
    row = db().execute(sql, args).fetchone()
    return dict(row) if row else None


def many(sql, *args):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def run(sql, *args):
    return db().execute(sql, args)


@contextmanager
def tx():
    """Write transaction. Takes the write lock up front so balance checks cannot race."""
    conn = db()
    if conn.in_transaction:  # nested use joins the outer transaction
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")

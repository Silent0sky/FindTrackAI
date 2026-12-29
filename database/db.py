"""FindTrack AI - database layer.

Raw sqlite3 with a thin helper layer:
- WAL journal, foreign keys ON per connection
- schema.sql initialization + pragma-based migration mechanism
- dict-row access helpers
- parameterized SQL everywhere (no string interpolation of values)
"""
import os
import sqlite3
import threading
from contextlib import contextmanager

from flask import g, current_app

_LOCAL = threading.local()
_WRITE_LOCK = threading.RLock()


def db_path():
    return current_app.config["DATABASE_PATH"]


def _connect(path):
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def get_db():
    """Standalone connection context manager (for threads / scripts)."""
    path = current_app.config["DATABASE_PATH"] if current_app else os.environ.get(
        "FINDTRACK_DB", os.path.join(os.path.dirname(__file__), "findtrack.db"))
    conn = _connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql, params=(), one=False):
    """SELECT helper. Returns dict rows."""
    with get_db() as conn:
        cur = conn.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    """INSERT/UPDATE/DELETE helper. Returns lastrowid."""
    with _WRITE_LOCK, get_db() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid


def executemany(sql, seq):
    with _WRITE_LOCK, get_db() as conn:
        conn.executemany(sql, seq)


# ---------------------------------------------------------------------
# Flask request-scoped connection (unused by worker threads)
# ---------------------------------------------------------------------
def g_db():
    if "db" not in g:
        g.db = _connect(db_path())
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


# ---------------------------------------------------------------------
# Initialization + migrations
# ---------------------------------------------------------------------
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.sql")
MIGRATIONS_DIR = os.path.join(os.path.dirname(__file__), "migrations")


def init_db(path=None):
    """Create schema if absent and apply pending migrations. Safe to re-run."""
    if path is None:
        path = db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _WRITE_LOCK, _connect(path) as conn:
        with open(SCHEMA_FILE, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        applied = conn.execute("PRAGMA user_version").fetchone()[0]
        for mig in sorted(os.listdir(MIGRATIONS_DIR)):
            if not mig.endswith(".sql"):
                continue
            try:
                version = int(mig.split("_")[0])
            except ValueError:
                continue
            if version <= applied:
                continue
            with open(os.path.join(MIGRATIONS_DIR, mig), "r", encoding="utf-8") as f:
                conn.executescript(f.read())
            conn.execute(f"PRAGMA user_version = {version}")


def seed_admin(password_hash):
    """Create default super admin and demo investigator if no users exist."""
    from werkzeug.security import check_password_hash  # noqa: F401  (import guard)
    row = query("SELECT COUNT(*) AS n FROM users", one=True)
    if row and row["n"] > 0:
        return False
    execute(
        "INSERT INTO users (username, email, password_hash, full_name, role) "
        "VALUES (?,?,?,?,?)",
        ("admin", "admin@findtrack.local", password_hash, "System Administrator", "super_admin"))
    return True


def set_setting(key, value):
    execute(
        "INSERT INTO system_settings (key, value, updated_at) VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now')) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, str(value)))


def get_setting(key, default=""):
    row = query("SELECT value FROM system_settings WHERE key=?", (key,), one=True)
    return row["value"] if row else default

"""One place that opens the database.

On your PC it is the small SQLite file (data/inquiries.db), exactly as before.
Online (Vercel) the file cannot be kept, so set DATABASE_URL (a free Neon Postgres) and the same
code saves there instead. The rest of the app does not know the difference.
"""
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "data" / "inquiries.db"


def database_url():
    return (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()


def translate(sql):
    """SQLite words -> Postgres words. Returns (sql, is_insert)."""
    sql = sql.replace("%", "%%").replace("?", "%s")
    sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    is_insert = sql.lstrip().upper().startswith("INSERT") and "RETURNING" not in sql.upper()
    if is_insert:
        sql = sql.rstrip().rstrip(";") + " RETURNING id"
    return sql, is_insert


class PgCursor:
    def __init__(self, cursor, as_dict, is_insert):
        self._cursor, self._as_dict = cursor, as_dict
        self.lastrowid = cursor.fetchone()[0] if is_insert else None
        self.rowcount = cursor.rowcount

    def _row(self, row):
        if row is None or not self._as_dict:
            return row
        return dict(zip([c.name for c in self._cursor.description], row))

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(r) for r in self._cursor.fetchall()]


class PgConnection:
    """Looks like the small part of sqlite3 that this app uses."""
    row_factory = None

    def __init__(self, url):
        import psycopg
        # prepare_threshold=None: Neon's pooled address does not allow prepared statements
        self._conn = psycopg.connect(url, prepare_threshold=None, connect_timeout=8, client_encoding="UTF8")

    def execute(self, sql, params=()):
        sql, is_insert = translate(sql)
        cursor = self._conn.cursor()
        cursor.execute(sql, tuple(params))
        return PgCursor(cursor, self.row_factory is not None, is_insert)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def connect(path=DEFAULT_FILE):
    # Only the real database file goes online. A test that points at its own temporary file stays on SQLite,
    # so running the tests can never touch the online database.
    if database_url() and Path(path) == DEFAULT_FILE:
        return PgConnection(database_url())
    if os.getenv("VERCEL") and Path(path) == DEFAULT_FILE:
        path = Path(tempfile.gettempdir()) / "vani-inquiries.db"     # no DATABASE_URL: works, but is forgotten
    return sqlite3.connect(path)

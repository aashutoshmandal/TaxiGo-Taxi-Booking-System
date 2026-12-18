"""Test-only stand-in for MySQL (used when no MySQL server is available).

``SqliteDatabase`` keeps the *production* ``Database`` code path (transactions,
error translation, ``%s`` placeholders) but runs on SQLite.  The schema is
derived from ``database/taxi_booking.sql`` by ``mysql_to_sqlite`` so both
engines always get the same tables, constraints and foreign keys.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from decimal import Decimal

from config import SQL_SCRIPT, DBSettings
from database import Database
from errors import DatabaseUnavailable

sqlite3.register_adapter(Decimal, str)
sqlite3.register_adapter(datetime, lambda d: d.isoformat(sep=" "))
sqlite3.register_converter("DATETIME", lambda b: datetime.fromisoformat(b.decode()))
sqlite3.register_converter("DECIMAL", lambda b: Decimal(b.decode()))


def mysql_to_sqlite(sql: str) -> list[str]:
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"CREATE DATABASE[^;]*;", "", sql)
    sql = re.sub(r"USE [^;]*;", "", sql)
    sql = sql.replace("INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
    sql = re.sub(r"ENUM\([^)]*\)", "VARCHAR(20)", sql)
    sql = re.sub(r"\)\s*ENGINE=InnoDB", ")", sql)
    sql = re.sub(r",\s*INDEX\s+\w+\s*\([^)]*\)", "", sql)
    return [s.strip() for s in sql.split(";") if s.strip()]


class _FakeMySQLError(Exception):
    pass


class SqliteDatabase(Database):
    def __init__(self, path=":memory:"):
        super().__init__(DBSettings(password="S3cret!"))
        self.path = path

    def _open(self):
        conn = sqlite3.connect(self.path, detect_types=sqlite3.PARSE_DECLTYPES,
                               check_same_thread=False)
        conn.row_factory = lambda cur, row: {d[0]: v for d, v in zip(cur.description, row)}
        conn.execute("PRAGMA foreign_keys=ON")
        if not conn.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone():
            for stmt in mysql_to_sqlite(SQL_SCRIPT.read_text(encoding="utf-8")):
                conn.execute(stmt)
            conn.commit()
        return conn

    def _ping(self):
        pass

    def _prepare(self, sql):
        return sql.replace("%s", "?")

    def _translate(self, exc):
        if isinstance(exc, sqlite3.IntegrityError):
            msg = str(exc)
            if msg.startswith("UNIQUE"):
                return super()._translate(_FakeMySQLError(
                    1062, f"Duplicate entry for key '{msg.split(':')[-1].strip()}'"))
            if "FOREIGN KEY" in msg:
                return super()._translate(_FakeMySQLError(1451, msg))
            return DatabaseUnavailable(f"Constraint violated: {msg}")
        if isinstance(exc, sqlite3.OperationalError) and "unable to open" in str(exc):
            return super()._translate(_FakeMySQLError(2003, str(exc)))
        return super()._translate(exc)


class BrokenDatabase(SqliteDatabase):
    """Simulates MySQL being down."""

    def _open(self):
        raise sqlite3.OperationalError("unable to open database file")

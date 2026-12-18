"""MySQL access layer (PyMySQL).

* Every statement is parameterised (``%s`` placeholders) - no SQL is ever built
  from user text, which prevents SQL injection.
* ``Database.transaction()`` gives an all-or-nothing unit of work.  Models and
  controllers accept either a ``Database`` or the transaction object it yields
  (both expose ``query`` / ``query_one`` / ``execute``).
* Connection problems are converted to ``DatabaseUnavailable`` with a friendly
  message that never contains the password.
"""
from __future__ import annotations

import logging
import re
import threading
from collections import namedtuple
from contextlib import contextmanager

from config import DBSettings, load_db_settings
from errors import (AppError, DatabaseUnavailable, DuplicateError,
                    IntegrityViolation)

log = logging.getLogger(__name__)

Result = namedtuple("Result", "rowcount lastrowid")

_DUPLICATE_MESSAGES = (
    ("username", "That username is already taken."),
    ("email", "That email address is already registered."),
    ("licence", "That driving licence number is already registered."),
    ("vehicle", "That vehicle registration number is already registered."),
    ("ref", "That transaction reference already exists."),
)
_CONNECTION_CODES = {1040, 1044, 1045, 1049, 2002, 2003, 2005, 2006, 2013}


class _Executor:
    """Runs statements on an open connection (inside a transaction)."""

    def __init__(self, db: "Database", conn):
        self._db = db
        self._conn = conn

    def _run(self, sql: str, params):
        cur = self._conn.cursor()
        try:
            cur.execute(self._db._prepare(sql), tuple(params))
        except BaseException:
            cur.close()
            raise
        return cur

    def query(self, sql: str, params=()) -> list[dict]:
        cur = self._run(sql, params)
        try:
            return list(cur.fetchall())
        finally:
            cur.close()

    def query_one(self, sql: str, params=()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params=()) -> Result:
        cur = self._run(sql, params)
        try:
            return Result(cur.rowcount, cur.lastrowid)
        finally:
            cur.close()


class Database(_Executor):
    def __init__(self, settings: DBSettings | None = None):
        self.settings = settings or load_db_settings()
        self._conn = None
        self._depth = 0                      # >0 while a transaction is open
        self._lock = threading.RLock()
        super().__init__(self, None)

    # ------------------------------------------------------------ backend hooks
    def _open(self):
        try:
            import pymysql
            import pymysql.constants.CLIENT as CLIENT
            import pymysql.cursors
        except ImportError as exc:  # pragma: no cover
            raise DatabaseUnavailable(
                "The PyMySQL package is not installed.\n"
                "Run:  pip install -r requirements.txt") from exc
        s = self.settings
        return pymysql.connect(
            host=s.host, port=s.port, user=s.user, password=s.password,
            database=s.database, charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False, connect_timeout=5,
            client_flag=CLIENT.FOUND_ROWS)   # rowcount = rows MATCHED (not only changed)

    def _ping(self):
        self._conn.ping(reconnect=True)

    def _prepare(self, sql: str) -> str:
        return sql

    def _translate(self, exc: Exception) -> Exception:
        """Map driver exceptions to application errors."""
        if isinstance(exc, AppError):
            return exc
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
        message = str(exc)
        if code == 1062:
            match = re.search(r"for key '([^']+)'", message)
            key = match.group(1) if match else ""
            text = "A record with the same value already exists."
            for fragment, friendly in _DUPLICATE_MESSAGES:
                if fragment in key.lower():
                    text = friendly
                    break
            return DuplicateError(text, key)
        if code in (1451, 1452):
            return IntegrityViolation(
                "This record is linked to other records and cannot be changed or removed.")
        if code in _CONNECTION_CODES or isinstance(exc, (ConnectionError, TimeoutError)):
            log.error("Database connection problem (code %s): %s", code, message)
            if code in (1044, 1045):
                text = ("MySQL refused the login. Check DB_USER and DB_PASSWORD "
                        "in your .env file.")
            elif code == 1049:
                text = ("The database does not exist yet. "
                        "Run:  python init_db.py")
            else:
                text = ("Cannot connect to the MySQL server. Make sure MySQL is "
                        "running and DB_HOST / DB_PORT in your .env file are correct.")
            return DatabaseUnavailable(text)
        if type(exc).__module__.startswith(("pymysql", "sqlite3")):
            log.exception("Database error")
            return DatabaseUnavailable(
                "A database error occurred. Details were written to logs/app.log.")
        return exc

    # --------------------------------------------------------------- connection
    def _ensure(self):
        if self._conn is None:
            self._conn = self._open()
        else:
            try:
                self._ping()
            except Exception:
                self._conn = None
                self._conn = self._open()
        return self._conn

    def connect(self) -> None:
        """Open the connection now (raises DatabaseUnavailable on failure)."""
        with self._lock:
            try:
                self._ensure()
            except Exception as exc:
                err = self._translate(exc)
                if err is exc:
                    raise
                raise err from exc

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    # ------------------------------------------------------------- transactions
    @contextmanager
    def transaction(self):
        """All-or-nothing unit of work.  A nested call *joins* the outer one, so
        a helper that uses ``db.query`` inside a transaction can never commit it
        early."""
        with self._lock:
            if self._depth:
                yield _Executor(self, self._conn)
                return
            try:
                conn = self._ensure()
            except Exception as exc:
                err = self._translate(exc)
                if err is exc:
                    raise
                raise err from exc
            self._depth += 1
            try:
                yield _Executor(self, conn)
                conn.commit()
            except BaseException as exc:
                try:
                    conn.rollback()
                except Exception:
                    self._conn = None
                if not isinstance(exc, Exception):
                    raise
                err = self._translate(exc)
                if err is exc:
                    raise
                raise err from exc
            finally:
                self._depth -= 1

    # Convenience single-statement helpers (each is its own transaction).
    def query(self, sql, params=()):
        with self.transaction() as tx:
            return tx.query(sql, params)

    def query_one(self, sql, params=()):
        with self.transaction() as tx:
            return tx.query_one(sql, params)

    def execute(self, sql, params=()):
        with self.transaction() as tx:
            return tx.execute(sql, params)

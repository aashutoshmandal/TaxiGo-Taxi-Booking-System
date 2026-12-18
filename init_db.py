"""Create the ``taxi_booking`` database and all tables from database/taxi_booking.sql.

    python init_db.py            create (safe to re-run: uses IF NOT EXISTS)
    python init_db.py --reset    DROP the database first (asks for confirmation)

Connection settings come from .env / environment variables (see .env.example).
The MySQL user needs permission to CREATE DATABASE.
"""
from __future__ import annotations

import argparse
import re
import sys

from config import SQL_SCRIPT, DBSettings, load_db_settings


def split_statements(sql_text: str) -> list[str]:
    """Split an SQL script on ';' (the script contains no procedures/triggers)."""
    text = re.sub(r"--[^\n]*", "", sql_text)
    return [s.strip() for s in text.split(";") if s.strip()]


def run_script(settings: DBSettings, sql_text: str, drop_first: bool = False) -> None:
    import pymysql
    conn = pymysql.connect(host=settings.host, port=settings.port, user=settings.user,
                           password=settings.password, charset="utf8mb4", connect_timeout=5)
    try:
        with conn.cursor() as cur:
            if drop_first:
                cur.execute(f"DROP DATABASE IF EXISTS `{settings.database}`")
            for stmt in split_statements(sql_text):
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Create the Taxi Booking database.")
    parser.add_argument("--reset", action="store_true",
                        help="drop the existing database first (ALL DATA IS LOST)")
    args = parser.parse_args(argv)
    settings = load_db_settings()
    sql_text = SQL_SCRIPT.read_text(encoding="utf-8")
    if settings.database != "taxi_booking":
        sql_text = sql_text.replace("taxi_booking", settings.database)
    if args.reset:
        answer = input(f"This permanently deletes database '{settings.database}'.\n"
                       f"Type the database name to confirm: ")
        if answer.strip() != settings.database:
            print("Cancelled.")
            return 1
    try:
        run_script(settings, sql_text, drop_first=args.reset)
    except ImportError:
        print("PyMySQL is not installed. Run:  pip install -r requirements.txt")
        return 1
    except Exception as exc:                               # noqa: BLE001
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
        hint = {1045: "Wrong DB_USER / DB_PASSWORD in .env.",
                2003: "MySQL is not running or DB_HOST / DB_PORT are wrong.",
                1044: "This MySQL user may not create databases."}.get(code, str(exc))
        print(f"Could not initialise the database: {hint}")
        return 1
    print(f"Database '{settings.database}' is ready.")
    print("Next step:  python create_admin.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())

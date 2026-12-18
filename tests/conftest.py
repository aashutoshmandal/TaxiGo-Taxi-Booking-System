"""Shared fixtures.

By default the suite runs on an in-memory SQLite copy of the schema.  To run
the very same tests against a REAL MySQL server set:

    TAXI_TEST_MYSQL=1   (and DB_HOST / DB_PORT / DB_USER / DB_PASSWORD as in .env)

A throw-away database called ``taxi_booking_test`` is created and dropped.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import SQL_SCRIPT, load_db_settings                       # noqa: E402
from controllers.admin_controller import AdminController              # noqa: E402
from controllers.auth_controller import AuthController                # noqa: E402
from controllers.base import Session                                  # noqa: E402
from controllers.booking_controller import BookingController          # noqa: E402
from controllers.driver_controller import DriverController            # noqa: E402
from controllers.payment_controller import PaymentController          # noqa: E402
from services import account_service                                  # noqa: E402
from services import security_service                                 # noqa: E402

BACKENDS = ["sqlite"] + (["mysql"] if os.environ.get("TAXI_TEST_MYSQL") else [])


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Fewer PBKDF2 rounds keep the suite fast (format/verification unchanged)."""
    monkeypatch.setattr(security_service, "PBKDF2_ITERATIONS", 1000)
    AuthController.reset_lockouts()


@pytest.fixture(params=BACKENDS)
def db(request):
    if request.param == "sqlite":
        from tests.sqlite_backend import SqliteDatabase
        database = SqliteDatabase()
        yield database
        database.close()
        return
    from database import Database
    from init_db import run_script
    settings = load_db_settings()
    from dataclasses import replace
    test_settings = replace(settings, database="taxi_booking_test")
    run_script(test_settings, SQL_SCRIPT.read_text(encoding="utf-8").replace(
        "taxi_booking", "taxi_booking_test"), drop_first=True)
    database = Database(test_settings)
    yield database
    database.close()
    run_script(test_settings, "SELECT 1", drop_first=True)


class Ctx:
    """One 'running application': a session plus all controllers sharing it."""

    def __init__(self, db):
        self.db = db
        self.session = Session()
        self.auth = AuthController(db, self.session)
        self.booking = BookingController(db, self.session)
        self.driver = DriverController(db, self.session)
        self.payment = PaymentController(db, self.session)
        self.admin = AdminController(db, self.session)

    def login(self, username, password):
        return self.auth.login(username, password)


PASSWORD = "Passw0rd!"


@pytest.fixture
def ctx(db):
    return Ctx(db)


@pytest.fixture
def world(db):
    """An admin, a customer, and one approved+available driver with a taxi."""
    w = type("World", (), {})()
    w.db = db
    admin = dict(full_name="Site Admin", username="admin", email="admin@x.com",
                 phone="9800000000", password=PASSWORD)
    account_service.create_admin(db, account_service.clean_account_fields(admin))

    w.admin = Ctx(db)
    w.admin.login("admin", PASSWORD)

    w.customer = Ctx(db)
    w.customer.auth.register_customer("Asha Karki", "asha", "asha@x.com", "9811111111",
                                      PASSWORD, PASSWORD)
    w.customer.login("asha", PASSWORD)

    w.driver = make_driver(db, w.admin, "Ram Thapa", "ram", "ram@x.com", "9822222222",
                           "12345678901", "BA 1 PA 1234")
    return w


def make_driver(db, admin_ctx, name, username, email, phone, licence, plate):
    d = Ctx(db)
    d.auth.register_driver(name, username, email, phone, licence, PASSWORD, PASSWORD)
    d.login(username, PASSWORD)
    driver = d.driver.get_driver()
    admin_ctx.admin.set_driver_approval(driver.driver_id, "Approved")
    d.driver.add_taxi(plate, "Toyota Prius")
    d.driver.set_availability("Available")
    return d

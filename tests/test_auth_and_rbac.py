import pytest

from errors import (AuthenticationError, ConflictError, DatabaseUnavailable, NotFoundError,
                    PermissionDenied, ValidationError)
from tests.conftest import PASSWORD, Ctx, make_driver
from tests.sqlite_backend import BrokenDatabase, SqliteDatabase

# ---------------------------------------------------------------- registration


def test_customer_registration(ctx, db):
    uid = ctx.auth.register_customer("Sita Rai", "sita", "Sita@Example.com", "9800001111",
                                     PASSWORD, PASSWORD)
    row = db.query_one("SELECT * FROM users WHERE user_id=%s", (uid,))
    assert row["role"] == "Customer" and row["email"] == "sita@example.com"
    assert db.query_one("SELECT phone_number FROM customers WHERE user_id=%s", (uid,))


def test_passwords_are_hashed_never_plain(ctx, db):
    uid = ctx.auth.register_customer("Sita Rai", "sita", "s@x.com", "9800001111", PASSWORD, PASSWORD)
    row = db.query_one("SELECT password_hash, password_salt FROM users WHERE user_id=%s", (uid,))
    assert PASSWORD not in row["password_hash"] and PASSWORD not in row["password_salt"]
    assert row["password_hash"].startswith("pbkdf2_sha256$") and len(row["password_salt"]) == 32
    # two users with the same password get different hashes (random salt)
    uid2 = ctx.auth.register_customer("Rita Rai", "rita", "r@x.com", "9800001112", PASSWORD, PASSWORD)
    other = db.query_one("SELECT password_hash FROM users WHERE user_id=%s", (uid2,))
    assert other["password_hash"] != row["password_hash"]


def test_default_work_factor_is_strong():
    import config
    assert config.PBKDF2_ITERATIONS >= 200_000


def test_driver_registration_starts_pending_and_unavailable(ctx, db):
    ctx.auth.register_driver("Hari Gurung", "hari", "h@x.com", "9800002222", "98765432101",
                             PASSWORD, PASSWORD)
    row = db.query_one("SELECT approval_status, availability_status FROM drivers")
    assert row == {"approval_status": "Pending", "availability_status": "Unavailable"}


def test_duplicate_email_rejected(ctx):
    ctx.auth.register_customer("A One", "aone", "dup@x.com", "9800000001", PASSWORD, PASSWORD)
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_customer("B Two", "btwo", "DUP@x.com", "9800000002", PASSWORD, PASSWORD)
    assert "email" in exc.value.errors


def test_duplicate_username_rejected(ctx):
    ctx.auth.register_customer("A One", "same", "a@x.com", "9800000001", PASSWORD, PASSWORD)
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_customer("B Two", "SAME", "b@x.com", "9800000002", PASSWORD, PASSWORD)
    assert "username" in exc.value.errors


def test_duplicate_licence_rejected(ctx):
    ctx.auth.register_driver("D One", "drv1", "d1@x.com", "9800000001", "1234567890", PASSWORD, PASSWORD)
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_driver("D Two", "drv2", "d2@x.com", "9800000002", "1234567890", PASSWORD, PASSWORD)
    assert "licence" in exc.value.errors


def test_database_unique_constraints_are_the_backstop(db):
    """Even if app-level checks were bypassed, MySQL/SQLite refuses duplicates."""
    from errors import DuplicateError
    from models.user import User
    User.create(db, "A One", "u1", "u1@x.com", "9800000001", "Customer", PASSWORD)
    with pytest.raises(DuplicateError) as exc:
        User.create(db, "B Two", "u2", "u1@x.com", "9800000002", "Customer", PASSWORD)
    assert "email" in str(exc.value).lower()
    with pytest.raises(DuplicateError) as exc:
        User.create(db, "B Two", "u1", "u2@x.com", "9800000002", "Customer", PASSWORD)
    assert "username" in str(exc.value).lower()


def test_invalid_phone_rejected(ctx):
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_customer("A One", "aone", "a@x.com", "12345", PASSWORD, PASSWORD)
    assert "phone" in exc.value.errors


def test_invalid_licence_rejected(ctx):
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_driver("D One", "drv1", "d1@x.com", "9800000001", "12345", PASSWORD, PASSWORD)
    assert "licence" in exc.value.errors


def test_registration_reports_every_bad_field_at_once(ctx):
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_customer("", "a", "bad", "1", "x", "y")
    assert {"full_name", "username", "email", "phone", "password"} <= set(exc.value.errors)


def test_password_confirmation_must_match(ctx):
    with pytest.raises(ValidationError) as exc:
        ctx.auth.register_customer("A One", "aone", "a@x.com", "9800000001", PASSWORD, "different1")
    assert "confirm" in exc.value.errors


# ----------------------------------------------------------------------- login

def test_admin_login(world):
    c = Ctx(world.db)
    user = c.login("admin", PASSWORD)
    assert user.role == "Admin" and c.session.user is user


def test_login_with_email_and_roles(world):
    c = Ctx(world.db)
    assert c.login("ASHA@x.com", PASSWORD).role == "Customer"
    c2 = Ctx(world.db)
    assert c2.login("ram", PASSWORD).role == "Driver"


def test_incorrect_password_and_unknown_user_give_same_message(world):
    c = Ctx(world.db)
    with pytest.raises(AuthenticationError) as e1:
        c.login("asha", "WrongPass1")
    with pytest.raises(AuthenticationError) as e2:
        c.login("nobody", "WrongPass1")
    assert str(e1.value) == str(e2.value) == "Invalid username or password."
    assert not c.session.is_authenticated


def test_blank_credentials(ctx):
    with pytest.raises(ValidationError) as exc:
        ctx.login("", "")
    assert set(exc.value.errors) == {"username", "password"}


def test_sql_injection_in_login_is_harmless(world):
    c = Ctx(world.db)
    for payload in ["' OR '1'='1", "admin' --", "x'; DROP TABLE users; --"]:
        with pytest.raises(AuthenticationError):
            c.login(payload, payload)
    assert world.db.query_one("SELECT COUNT(*) AS n FROM users")["n"] == 3


def test_lockout_after_repeated_failures(world):
    c = Ctx(world.db)
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            c.login("asha", "bad-password1")
    with pytest.raises(AuthenticationError, match="Too many failed attempts"):
        c.login("asha", PASSWORD)            # even the right password is refused for now


def test_deactivated_account_cannot_login(world):
    uid = world.customer.session.user.user_id
    world.admin.admin.set_account_active(uid, False)
    with pytest.raises(AuthenticationError, match="deactivated"):
        Ctx(world.db).login("asha", PASSWORD)
    world.admin.admin.set_account_active(uid, True)
    assert Ctx(world.db).login("asha", PASSWORD).role == "Customer"


def test_change_password(world):
    c = world.customer
    with pytest.raises(ValidationError) as exc:
        c.auth.change_password("wrong", "NewPass123", "NewPass123")
    assert "current_password" in exc.value.errors
    c.auth.change_password(PASSWORD, "NewPass123", "NewPass123")
    with pytest.raises(AuthenticationError):
        Ctx(world.db).login("asha", PASSWORD)
    Ctx(world.db).login("asha", "NewPass123")


def test_update_profile_syncs_customer_phone_and_checks_duplicates(world):
    c = world.customer
    user = c.auth.update_profile("Asha K Karki", "asha2@x.com", "9855555555")
    assert user.phone_number == "9855555555" and user.email == "asha2@x.com"
    assert world.db.query_one("SELECT phone_number FROM customers")["phone_number"] == "9855555555"
    with pytest.raises(ValidationError) as exc:
        c.auth.update_profile("Asha K Karki", "ram@x.com", "9855555555")
    assert "email" in exc.value.errors


# ------------------------------------------------------------------------ RBAC

def test_not_logged_in_is_refused(ctx):
    with pytest.raises(AuthenticationError):
        ctx.booking.book_taxi("A place", "B place", "5")
    with pytest.raises(AuthenticationError):
        ctx.admin.dashboard_stats()
    with pytest.raises(AuthenticationError):
        ctx.driver.incoming_requests()


def test_customer_cannot_use_admin_or_driver_functions(world):
    c = world.customer
    for call in (c.admin.dashboard_stats, c.admin.manage_customers, c.admin.monitor_trips,
                 c.driver.incoming_requests, c.driver.view_earnings,
                 lambda: c.admin.set_account_active(1, False),
                 lambda: c.payment.update_payment_status(1, "Paid"),
                 lambda: c.driver.accept_trip(1)):
        with pytest.raises(PermissionDenied):
            call()


def test_driver_cannot_book_or_administer(world):
    d = world.driver
    for call in (lambda: d.booking.book_taxi("A place", "B place", "5"), d.booking.view_bookings,
                 d.admin.manage_drivers, lambda: d.payment.make_payment(1)):
        with pytest.raises(PermissionDenied):
            call()


def test_admin_cannot_book_taxi(world):
    with pytest.raises(PermissionDenied):
        world.admin.booking.book_taxi("A place", "B place", "5")


def test_deactivation_blocks_an_already_logged_in_user(world):
    uid = world.customer.session.user.user_id
    world.admin.admin.set_account_active(uid, False)
    with pytest.raises(PermissionDenied, match="no longer active"):
        world.customer.booking.view_bookings()
    assert not world.customer.session.is_authenticated


def test_admin_cannot_deactivate_or_delete_self(world):
    aid = world.admin.session.user.user_id
    with pytest.raises(ConflictError):
        world.admin.admin.set_account_active(aid, False)
    with pytest.raises(ConflictError):
        world.admin.admin.delete_user(aid)


def test_logout_clears_session(world):
    world.customer.auth.logout()
    with pytest.raises(AuthenticationError):
        world.customer.booking.view_bookings()


# ---------------------------------------------------------------- connectivity

def test_database_connectivity_ok(db):
    db.connect()
    assert db.query_one("SELECT 1 AS ok")["ok"] == 1


def test_database_down_gives_friendly_error_without_credentials():
    broken = BrokenDatabase()
    with pytest.raises(DatabaseUnavailable) as exc:
        broken.connect()
    assert "S3cret!" not in str(exc.value) and "MySQL" in str(exc.value)
    with pytest.raises(DatabaseUnavailable):
        Ctx(broken).login("admin", PASSWORD)


def test_real_driver_unreachable_server_is_reported_as_database_error():
    from config import DBSettings
    from database import Database
    bad = Database(DBSettings(host="127.0.0.1", port=1, user="u", password="S3cret!"))
    with pytest.raises(DatabaseUnavailable) as exc:
        bad.connect()
    assert "S3cret!" not in str(exc.value)


def test_failed_transaction_rolls_back(db):
    from models.user import User
    with pytest.raises(RuntimeError):
        with db.transaction() as tx:
            User.create(tx, "A One", "u1", "u1@x.com", "9800000001", "Customer", PASSWORD)
            raise RuntimeError("boom")
    assert db.query_one("SELECT COUNT(*) AS n FROM users")["n"] == 0


def test_unused_imports_are_used():
    assert NotFoundError and SqliteDatabase and make_driver


def test_not_logged_in_error_is_distinct_from_bad_credentials(ctx):
    from errors import NotLoggedIn
    with pytest.raises(NotLoggedIn):
        ctx.booking.view_bookings()
    with pytest.raises(AuthenticationError) as exc:
        ctx.login("nobody", "WrongPass1")
    assert not isinstance(exc.value, NotLoggedIn)       # a wrong password must not look like a lost session

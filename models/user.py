"""User (base class), Customer, Driver and Admin - see the UML class diagram.

Instances represent the *logged-in identity* (they never hold a password hash).
Static methods hold the SQL for the ``users`` table.
"""
from __future__ import annotations

from models.common import now
from services import security_service as security


class User:
    role = ""

    def __init__(self, user_id, full_name, username, email, phone_number,
                 is_active=True, created_at=None):
        self.user_id = int(user_id)
        self.full_name = full_name
        self.username = username
        self.email = email
        self.phone_number = phone_number
        self.is_active = bool(is_active)
        self.created_at = created_at

    def __repr__(self) -> str:  # never include secrets
        return f"<{self.role} #{self.user_id} {self.username}>"

    @staticmethod
    def _base(row: dict) -> dict:
        return dict(user_id=row["user_id"], full_name=row["full_name"],
                    username=row["username"], email=row["email"],
                    phone_number=row["phone_number"], is_active=row["is_active"],
                    created_at=row.get("created_at"))

    # ------------------------------------------------------------ persistence
    @staticmethod
    def create(db, full_name, username, email, phone, role, password) -> int:
        pwd_hash, salt = security.hash_password(password)
        res = db.execute(
            "INSERT INTO users (full_name, username, email, phone_number, password_hash,"
            " password_salt, role, is_active, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s)",
            (full_name, username, email, phone, pwd_hash, salt, role, now()))
        return res.lastrowid

    @staticmethod
    def verify_credentials(db, identifier: str, password: str):
        """Return ``{"user_id", "is_active"}`` when the password is right, else None."""
        row = db.query_one(
            "SELECT user_id, password_hash, password_salt, is_active FROM users"
            " WHERE LOWER(username)=LOWER(%s) OR email=%s",
            (identifier, identifier.lower()))
        if row is None:
            security.burn_time(password)
            return None
        if not security.verify_password(password, row["password_hash"], row["password_salt"]):
            return None
        return {"user_id": row["user_id"], "is_active": bool(row["is_active"])}

    @staticmethod
    def find_id(db, identifier: str):
        row = db.query_one(
            "SELECT user_id FROM users WHERE LOWER(username)=LOWER(%s) OR email=%s",
            (identifier, identifier.lower()))
        return row["user_id"] if row else None

    @staticmethod
    def account_active(db, user_id: int) -> bool:
        row = db.query_one("SELECT is_active FROM users WHERE user_id=%s", (user_id,))
        return bool(row and row["is_active"])

    @staticmethod
    def get_row(db, user_id: int):
        return db.query_one(
            "SELECT user_id, full_name, username, email, phone_number, role, is_active,"
            " created_at FROM users WHERE user_id=%s", (user_id,))

    @staticmethod
    def update_basic(db, user_id, full_name, email, phone) -> None:
        db.execute("UPDATE users SET full_name=%s, email=%s, phone_number=%s WHERE user_id=%s",
                   (full_name, email, phone, user_id))

    @staticmethod
    def set_password(db, user_id, password) -> None:
        pwd_hash, salt = security.hash_password(password)
        db.execute("UPDATE users SET password_hash=%s, password_salt=%s WHERE user_id=%s",
                   (pwd_hash, salt, user_id))

    @staticmethod
    def check_password(db, user_id, password) -> bool:
        row = db.query_one("SELECT password_hash, password_salt FROM users WHERE user_id=%s",
                           (user_id,))
        return bool(row) and security.verify_password(
            password, row["password_hash"], row["password_salt"])

    @staticmethod
    def set_active(db, user_id, active: bool) -> None:
        db.execute("UPDATE users SET is_active=%s WHERE user_id=%s", (1 if active else 0, user_id))

    @staticmethod
    def delete(db, user_id) -> None:
        db.execute("DELETE FROM users WHERE user_id=%s", (user_id,))

    @staticmethod
    def find_duplicates(db, username=None, email=None, licence=None, exclude_user_id=0) -> dict:
        """Return ``{field: message}`` for values already used by another user."""
        errors = {}
        if username is not None and db.query_one(
                "SELECT user_id FROM users WHERE LOWER(username)=LOWER(%s) AND user_id<>%s",
                (username, exclude_user_id)):
            errors["username"] = "That username is already taken."
        if email is not None and db.query_one(
                "SELECT user_id FROM users WHERE email=%s AND user_id<>%s",
                (email, exclude_user_id)):
            errors["email"] = "That email address is already registered."
        if licence is not None and db.query_one(
                "SELECT driver_id FROM drivers WHERE licence_number=%s AND user_id<>%s",
                (licence, exclude_user_id)):
            errors["licence"] = "That driving licence number is already registered."
        return errors


class Admin(User):
    """Administrator.  ``admin_id`` equals ``users.user_id`` (see README)."""
    role = "Admin"

    @property
    def admin_id(self) -> int:
        return self.user_id

    @classmethod
    def load(cls, db, user_id):
        row = User.get_row(db, user_id)
        return cls(**User._base(row)) if row and row["role"] == "Admin" else None


class Customer(User):
    role = "Customer"

    def __init__(self, customer_id, **kw):
        super().__init__(**kw)
        self.customer_id = int(customer_id)

    _SELECT = ("SELECT u.user_id, u.full_name, u.username, u.email, u.is_active, u.created_at,"
               " c.customer_id, c.phone_number FROM customers c"
               " JOIN users u ON u.user_id = c.user_id")

    @classmethod
    def load(cls, db, user_id):
        row = db.query_one(cls._SELECT + " WHERE u.user_id=%s", (user_id,))
        return cls(customer_id=row["customer_id"], **User._base(row)) if row else None

    @staticmethod
    def create_profile(db, user_id, phone) -> int:
        return db.execute("INSERT INTO customers (user_id, phone_number) VALUES (%s,%s)",
                          (user_id, phone)).lastrowid

    @staticmethod
    def update_phone(db, user_id, phone) -> None:
        db.execute("UPDATE customers SET phone_number=%s WHERE user_id=%s", (phone, user_id))

    @staticmethod
    def list_rows(db) -> list[dict]:
        rows = db.query(
            "SELECT c.customer_id, u.user_id, u.full_name, u.username, u.email,"
            " c.phone_number, u.is_active, u.created_at,"
            " (SELECT COUNT(*) FROM bookings b WHERE b.customer_id = c.customer_id) AS bookings"
            " FROM customers c JOIN users u ON u.user_id = c.user_id ORDER BY c.customer_id")
        for r in rows:
            r["account"] = "Active" if r["is_active"] else "Inactive"
        return rows


class Driver(User):
    role = "Driver"

    def __init__(self, driver_id, licence_number, availability_status, approval_status, **kw):
        super().__init__(**kw)
        self.driver_id = int(driver_id)
        self.licence_number = licence_number
        self.availability_status = availability_status
        self.approval_status = approval_status

    @property
    def is_approved(self) -> bool:
        return self.approval_status == "Approved"

    _SELECT = ("SELECT u.user_id, u.full_name, u.username, u.email, u.phone_number,"
               " u.is_active, u.created_at, d.driver_id, d.licence_number,"
               " d.availability_status, d.approval_status"
               " FROM drivers d JOIN users u ON u.user_id = d.user_id")

    @classmethod
    def load(cls, db, user_id):
        row = db.query_one(cls._SELECT + " WHERE u.user_id=%s", (user_id,))
        if not row:
            return None
        return cls(driver_id=row["driver_id"], licence_number=row["licence_number"],
                   availability_status=row["availability_status"],
                   approval_status=row["approval_status"], **User._base(row))

    @staticmethod
    def create_profile(db, user_id, licence, approval="Pending") -> int:
        return db.execute(
            "INSERT INTO drivers (user_id, licence_number, availability_status, approval_status)"
            " VALUES (%s,%s,'Unavailable',%s)", (user_id, licence, approval)).lastrowid

    @staticmethod
    def update_licence(db, driver_id, licence) -> None:
        db.execute("UPDATE drivers SET licence_number=%s WHERE driver_id=%s", (licence, driver_id))

    @staticmethod
    def set_availability(db, driver_id, status) -> None:
        db.execute("UPDATE drivers SET availability_status=%s WHERE driver_id=%s",
                   (status, driver_id))

    @staticmethod
    def set_approval(db, driver_id, status) -> int:
        # A driver who is not approved can never stay "Available".
        return db.execute(
            "UPDATE drivers SET approval_status=%s,"
            " availability_status=CASE WHEN %s='Approved' THEN availability_status"
            " ELSE 'Unavailable' END WHERE driver_id=%s",
            (status, status, driver_id)).rowcount

    @staticmethod
    def lock_row(db, driver_id) -> None:
        """Serialises concurrent actions of the same driver inside a transaction."""
        db.execute("UPDATE drivers SET driver_id=driver_id WHERE driver_id=%s", (driver_id,))

    @staticmethod
    def has_active_taxi(db, driver_id) -> bool:
        return db.query_one("SELECT taxi_id FROM taxis WHERE driver_id=%s AND taxi_status='Active'",
                            (driver_id,)) is not None

    @staticmethod
    def has_active_trip(db, driver_id) -> bool:
        return db.query_one(
            "SELECT trip_id FROM trips WHERE driver_id=%s"
            " AND trip_status IN ('Accepted','Arrived','Started')", (driver_id,)) is not None

    @staticmethod
    def list_rows(db) -> list[dict]:
        rows = db.query(
            "SELECT d.driver_id, u.user_id, u.full_name, u.username, u.email, u.phone_number,"
            " d.licence_number, d.availability_status, d.approval_status, u.is_active,"
            " u.created_at,"
            " (SELECT COUNT(*) FROM taxis t WHERE t.driver_id = d.driver_id) AS taxis"
            " FROM drivers d JOIN users u ON u.user_id = d.user_id ORDER BY d.driver_id")
        for r in rows:
            r["account"] = "Active" if r["is_active"] else "Inactive"
        return rows

    @staticmethod
    def available_for_customers(db) -> list[dict]:
        """Approved, available, active drivers with an active taxi and no running trip."""
        return db.query(
            "SELECT d.driver_id, u.full_name AS driver_name, t.taxi_model, t.vehicle_number"
            " FROM drivers d JOIN users u ON u.user_id = d.user_id"
            " JOIN taxis t ON t.driver_id = d.driver_id"
            " WHERE d.approval_status='Approved' AND d.availability_status='Available'"
            " AND u.is_active=1 AND t.taxi_status='Active'"
            " AND NOT EXISTS (SELECT 1 FROM trips tr WHERE tr.driver_id = d.driver_id"
            " AND tr.trip_status IN ('Accepted','Arrived','Started'))"
            " ORDER BY u.full_name, t.taxi_model")


def load_user(db, user_id: int):
    """Return a Customer / Driver / Admin object for ``user_id`` (or None)."""
    row = User.get_row(db, user_id)
    if not row:
        return None
    cls = {"Customer": Customer, "Driver": Driver, "Admin": Admin}[row["role"]]
    return cls.load(db, user_id)

"""Shared account-creation logic (used by self-registration, the admin screens and
the ``create_admin.py`` script) so the rules exist in exactly one place."""
from __future__ import annotations

from errors import ValidationError
from models.user import Customer, Driver, User
from services.validation_service import Validator, check


def clean_account_fields(raw: dict, with_password: bool = True) -> dict:
    rules = {
        "full_name": (Validator.full_name, raw.get("full_name")),
        "username": (Validator.username, raw.get("username")),
        "email": (Validator.email, raw.get("email")),
        "phone": (Validator.phone, raw.get("phone")),
    }
    if with_password:
        rules["password"] = (Validator.password, raw.get("password"))
    return check(rules)


def _raise_if_duplicates(db, c: dict) -> None:
    errors = User.find_duplicates(db, c.get("username"), c.get("email"), c.get("licence"))
    if errors:
        raise ValidationError(errors)


def create_customer(db, c: dict) -> int:
    """``c`` holds already-validated values.  Returns the new user_id."""
    with db.transaction() as tx:
        _raise_if_duplicates(tx, c)
        user_id = User.create(tx, c["full_name"], c["username"], c["email"], c["phone"],
                              "Customer", c["password"])
        Customer.create_profile(tx, user_id, c["phone"])
    return user_id


def create_driver(db, c: dict, approval: str = "Pending") -> int:
    with db.transaction() as tx:
        _raise_if_duplicates(tx, c)
        user_id = User.create(tx, c["full_name"], c["username"], c["email"], c["phone"],
                              "Driver", c["password"])
        Driver.create_profile(tx, user_id, c["licence"], approval)
    return user_id


def create_admin(db, c: dict) -> int:
    with db.transaction() as tx:
        _raise_if_duplicates(tx, c)
        return User.create(tx, c["full_name"], c["username"], c["email"], c["phone"],
                           "Admin", c["password"])

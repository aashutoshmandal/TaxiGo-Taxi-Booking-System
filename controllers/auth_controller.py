"""Registration, login / logout, profile and password management."""
from __future__ import annotations

import time

from config import LOCKOUT_SECONDS, MAX_FAILED_LOGINS
from controllers.base import BaseController, requires_role
from errors import AuthenticationError, ValidationError
from models.activity import Activity
from models.user import Customer, Driver, User, load_user
from services import account_service
from services.validation_service import Validator, check

_FAILED: dict[str, list] = {}      # username -> [failure count, locked-until timestamp]


class AuthController(BaseController):
    @staticmethod
    def reset_lockouts() -> None:
        _FAILED.clear()

    # ------------------------------------------------------------ registration
    def register_customer(self, full_name, username, email, phone, password, confirm) -> int:
        c = account_service.clean_account_fields(
            dict(full_name=full_name, username=username, email=email, phone=phone,
                 password=password))
        self._check_confirm(password, confirm)
        user_id = account_service.create_customer(self.db, c)
        Activity.log(self.db, user_id, "REGISTER", f"Customer '{c['username']}' registered")
        return user_id

    def register_driver(self, full_name, username, email, phone, licence, password, confirm) -> int:
        c = account_service.clean_account_fields(
            dict(full_name=full_name, username=username, email=email, phone=phone,
                 password=password))
        c.update(check({"licence": (Validator.licence, licence)}))
        self._check_confirm(password, confirm)
        user_id = account_service.create_driver(self.db, c, approval="Pending")
        Activity.log(self.db, user_id, "REGISTER",
                     f"Driver '{c['username']}' registered (awaiting approval)")
        return user_id

    @staticmethod
    def _check_confirm(password, confirm) -> None:
        if password != confirm:
            raise ValidationError({"confirm": "Passwords do not match."})

    # ------------------------------------------------------------------- login
    def login(self, identifier, password):
        identifier = (identifier or "").strip()
        errors = {}
        if not identifier:
            errors["username"] = "Enter your username or email."
        if not password:
            errors["password"] = "Enter your password."
        if errors:
            raise ValidationError(errors)
        key = identifier.lower()
        failures = _FAILED.get(key)
        if failures and failures[1] > time.time():
            wait = int(failures[1] - time.time()) + 1
            raise AuthenticationError(
                f"Too many failed attempts. Please try again in {wait} seconds.")

        found = User.verify_credentials(self.db, identifier, password)
        if found is None:
            count = (failures[0] if failures else 0) + 1
            locked_until = time.time() + LOCKOUT_SECONDS if count >= MAX_FAILED_LOGINS else 0
            _FAILED[key] = [0 if locked_until else count, locked_until]
            Activity.log(self.db, User.find_id(self.db, identifier), "LOGIN_FAILED",
                         f"Failed login for '{identifier[:60]}'")
            raise AuthenticationError("Invalid username or password.")
        _FAILED.pop(key, None)
        if not found["is_active"]:
            raise AuthenticationError(
                "This account has been deactivated. Please contact the administrator.")
        user = load_user(self.db, found["user_id"])
        if user is None:
            raise AuthenticationError("Invalid username or password.")
        self.session.login(user)
        Activity.log(self.db, user.user_id, "LOGIN", f"{user.role} '{user.username}' logged in")
        return user

    def logout(self) -> None:
        user = self.session.user
        if user is not None:
            Activity.log(self.db, user.user_id, "LOGOUT", f"'{user.username}' logged out")
        self.session.logout()

    # ----------------------------------------------------------------- profile
    @requires_role("Customer", "Driver", "Admin")
    def get_profile(self):
        """Fresh copy of the logged-in user from the database."""
        user = load_user(self.db, self.session.user.user_id)
        self.session.login(user)
        return user

    @requires_role("Customer", "Driver", "Admin")
    def update_profile(self, full_name, email, phone):
        user = self.session.user
        c = check({"full_name": (Validator.full_name, full_name),
                   "email": (Validator.email, email),
                   "phone": (Validator.phone, phone)})
        errors = User.find_duplicates(self.db, email=c["email"], exclude_user_id=user.user_id)
        if errors:
            raise ValidationError(errors)
        with self.db.transaction() as tx:
            User.update_basic(tx, user.user_id, c["full_name"], c["email"], c["phone"])
            if user.role == "Customer":
                Customer.update_phone(tx, user.user_id, c["phone"])
            Activity.log(tx, user.user_id, "PROFILE_UPDATE", "Profile updated")
        return self.get_profile()

    @requires_role("Customer", "Driver", "Admin")
    def change_password(self, current_password, new_password, confirm) -> None:
        user = self.session.user
        c = check({"new_password": (Validator.password, new_password)})
        if new_password != confirm:
            raise ValidationError({"confirm": "Passwords do not match."})
        if not User.check_password(self.db, user.user_id, current_password or ""):
            raise ValidationError({"current_password": "Current password is incorrect."})
        with self.db.transaction() as tx:
            User.set_password(tx, user.user_id, c["new_password"])
            Activity.log(tx, user.user_id, "PASSWORD_CHANGE", "Password changed")

"""Session handling and role-based access control (RBAC)."""
from __future__ import annotations

import functools

from errors import NotLoggedIn, PermissionDenied
from models.user import User


class Session:
    """Holds the logged-in user for one running application."""

    def __init__(self):
        self.user = None

    @property
    def is_authenticated(self) -> bool:
        return self.user is not None

    def login(self, user) -> None:
        self.user = user

    def logout(self) -> None:
        self.user = None

    def require(self, *roles: str):
        """Return the user, or raise if nobody is logged in / the role is wrong."""
        if self.user is None:
            raise NotLoggedIn("Please log in to continue.")
        if roles and self.user.role not in roles:
            raise PermissionDenied("You do not have permission to perform this action.")
        return self.user


def requires_role(*roles: str):
    """Decorator for controller methods: enforce role AND a still-active account."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            user = self.session.require(*roles)
            if not User.account_active(self.db, user.user_id):
                self.session.logout()
                raise PermissionDenied("Your account is no longer active. "
                                       "Please contact the administrator.")
            return func(self, *args, **kwargs)
        return wrapper
    return decorator


class BaseController:
    def __init__(self, db, session: Session):
        self.db = db
        self.session = session

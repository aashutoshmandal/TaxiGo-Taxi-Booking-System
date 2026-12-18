"""Application-specific exceptions.  The GUI shows their message to the user."""
from __future__ import annotations


class AppError(Exception):
    """Base class for errors whose message is safe to show to the user."""
    title = "Error"


class ValidationError(AppError):
    """Invalid user input.  ``errors`` maps a field name to a message."""
    title = "Please check your input"

    def __init__(self, errors):
        if isinstance(errors, str):
            errors = {"_": errors}
        self.errors: dict[str, str] = dict(errors)
        if len(self.errors) == 1:
            message = next(iter(self.errors.values()))
        else:
            message = "\n".join(f"• {m}" for m in self.errors.values())
        super().__init__(message)


class AuthenticationError(AppError):
    title = "Login required"


class NotLoggedIn(AuthenticationError):
    """Raised when a protected action is attempted without a logged-in session."""
    title = "Login required"


class PermissionDenied(AppError):
    title = "Access denied"


class NotFoundError(AppError):
    title = "Not found"


class ConflictError(AppError):
    title = "Action not possible"


class DuplicateError(ConflictError):
    title = "Duplicate value"

    def __init__(self, message: str, key: str = ""):
        super().__init__(message)
        self.key = key


class IntegrityViolation(ConflictError):
    """A foreign-key restriction prevented the change."""
    title = "Record is in use"


class DatabaseUnavailable(AppError):
    title = "Database error"

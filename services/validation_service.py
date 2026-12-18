"""Input validation used by every form and controller (never trust the GUI)."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable

from config import MAX_DISTANCE_KM
from errors import ValidationError

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,50}")
_PHONE_RE = re.compile(r"[0-9]{7,10}")
_LICENCE_RE = re.compile(r"[0-9]{10,15}")
_VEHICLE_RE = re.compile(r"[A-Z0-9][A-Z0-9 \-]{2,14}")
_DISTANCE_RE = re.compile(r"[0-9]+(\.[0-9]+)?")


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


class Validator:
    """Each method returns the cleaned value or raises ``ValidationError(str)``."""

    @staticmethod
    def full_name(value) -> str:
        v = _text(value)
        if not 2 <= len(v) <= 100:
            raise ValidationError("Full name must be 2 to 100 characters.")
        if not all(ch.isalpha() or ch in " .'-" for ch in v):
            raise ValidationError("Full name may contain letters, spaces, . ' and - only.")
        return v

    @staticmethod
    def username(value) -> str:
        v = str(value or "").strip()
        if not _USERNAME_RE.fullmatch(v):
            raise ValidationError(
                "Username must be 3 to 50 characters: letters, digits and underscore only.")
        return v

    @staticmethod
    def email(value) -> str:
        v = str(value or "").strip().lower()
        if len(v) > 100 or not _EMAIL_RE.fullmatch(v):
            raise ValidationError("Enter a valid email address (e.g. name@example.com).")
        return v

    @staticmethod
    def phone(value) -> str:
        v = str(value or "").strip()
        if not _PHONE_RE.fullmatch(v):
            raise ValidationError("Phone number must contain 7 to 10 digits only.")
        return v

    @staticmethod
    def licence(value) -> str:
        v = str(value or "").strip()
        if not _LICENCE_RE.fullmatch(v):
            raise ValidationError("Driving licence number must contain 10 to 15 digits only.")
        return v

    @staticmethod
    def password(value) -> str:
        v = str(value or "")
        if not 8 <= len(v) <= 128:
            raise ValidationError("Password must be 8 to 128 characters long.")
        if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
            raise ValidationError("Password must contain at least one letter and one digit.")
        return v

    @staticmethod
    def location(value) -> str:
        v = _text(value)
        if not 3 <= len(v) <= 100:
            raise ValidationError("Location must be 3 to 100 characters.")
        return v

    @staticmethod
    def distance(value) -> Decimal:
        raw = str(value if value is not None else "").strip()
        if not _DISTANCE_RE.fullmatch(raw):
            raise ValidationError("Distance must be a positive number (kilometres).")
        try:
            d = Decimal(raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise ValidationError("Distance must be a positive number (kilometres).")
        if d <= 0:
            raise ValidationError("Distance must be greater than 0 km.")
        if d > MAX_DISTANCE_KM:
            raise ValidationError(f"Distance cannot exceed {MAX_DISTANCE_KM} km.")
        return d

    @staticmethod
    def vehicle_number(value) -> str:
        v = _text(value).upper()
        if not _VEHICLE_RE.fullmatch(v):
            raise ValidationError(
                "Vehicle registration number must be 3 to 15 characters "
                "(letters, digits, spaces or hyphens).")
        return v

    @staticmethod
    def taxi_model(value) -> str:
        v = _text(value)
        if not 2 <= len(v) <= 50:
            raise ValidationError("Taxi model must be 2 to 50 characters.")
        return v

    @staticmethod
    def choice(allowed: tuple[str, ...], label: str = "Value") -> Callable[[Any], str]:
        def check(value) -> str:
            v = str(value or "").strip()
            if v not in allowed:
                raise ValidationError(f"{label} must be one of: {', '.join(allowed)}.")
            return v
        return check

    @staticmethod
    def required(label: str) -> Callable[[Any], str]:
        def check(value) -> str:
            v = str(value or "")
            if not v:
                raise ValidationError(f"{label} is required.")
            return v
        return check

    @staticmethod
    def date_text(label: str = "Date") -> Callable[[Any], Any]:
        from datetime import datetime

        def check(value):
            v = str(value or "").strip()
            if not v:
                return None
            try:
                return datetime.strptime(v, "%Y-%m-%d").date()
            except ValueError:
                raise ValidationError(f"{label} must be in YYYY-MM-DD format.")
        return check


def check(rules: dict[str, tuple[Callable[[Any], Any], Any]]) -> dict[str, Any]:
    """Validate many fields at once.

    ``rules = {"email": (Validator.email, raw_value), ...}``.  Returns the cleaned
    values, or raises one ``ValidationError`` holding a message per bad field.
    """
    cleaned: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, (func, raw) in rules.items():
        try:
            cleaned[name] = func(raw)
        except ValidationError as exc:
            errors[name] = str(exc)
    if errors:
        raise ValidationError(errors)
    return cleaned

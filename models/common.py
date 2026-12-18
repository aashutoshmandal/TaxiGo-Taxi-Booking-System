"""Small helpers shared by the model classes."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def dec(value) -> Decimal:
    """Convert a DB number (Decimal / float / int / None) to Decimal."""
    return Decimal("0") if value is None else Decimal(str(value))


def placeholders(values) -> str:
    return ",".join(["%s"] * len(values))


def scalar(db, sql: str, params=(), default=0):
    row = db.query_one(sql, params)
    if not row:
        return default
    value = next(iter(row.values()))
    return default if value is None else value

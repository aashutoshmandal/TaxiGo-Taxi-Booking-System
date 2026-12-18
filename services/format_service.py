"""Display formatting for tables and labels (None -> dash, money, dates)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from config import CURRENCY


def text(value) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, (Decimal, float)):
        return f"{value:,.2f}"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def money(value) -> str:
    return f"{CURRENCY} {Decimal(str(value if value is not None else 0)):,.2f}"


def km(value) -> str:
    return f"{Decimal(str(value)):.2f}"


def when(value) -> str:
    return text(value)

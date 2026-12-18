"""Fare calculation: Fare = Distance (km) x Rs. 40.

The fare is always computed here, on the server side of the application.  The
GUI only *displays* it (read-only), and the booking controller recomputes it, so
a customer can never choose their own price.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from config import CURRENCY, RATE_PER_KM
from services.validation_service import Validator


def calculate_fare(distance_km) -> Decimal:
    """Validate ``distance_km`` (str/Decimal/float) and return the fare (2 dp)."""
    distance = Validator.distance(distance_km)
    return (distance * RATE_PER_KM).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_money(amount) -> str:
    """Rs. 1,234.50"""
    value = Decimal(str(amount if amount is not None else 0))
    return f"{CURRENCY} {value:,.2f}"

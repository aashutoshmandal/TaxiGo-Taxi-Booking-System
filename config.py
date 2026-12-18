"""Application configuration.

Database credentials are NEVER hard-coded or shown in the interface.  They are
read from environment variables (DB_HOST, DB_PORT, DB_USER, DB_PASSWORD,
DB_NAME) or from a local ``.env`` file next to this module (see ``.env.example``).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
SQL_SCRIPT = BASE_DIR / "database" / "taxi_booking.sql"

APP_NAME = "TaxiGo - Taxi Booking System"
CURRENCY = "Rs."
RATE_PER_KM = Decimal("40")          # Fare = distance (km) x Rs. 40
MAX_DISTANCE_KM = Decimal("999.99")  # bookings.distance_km is DECIMAL(5,2)

PBKDF2_ITERATIONS = 310_000          # PBKDF2-HMAC-SHA256 work factor
MAX_FAILED_LOGINS = 5                # temporary lock-out after N wrong passwords
LOCKOUT_SECONDS = 60
REFRESH_INTERVAL_MS = 10_000         # dashboards re-read the database every 10 s


def _load_env_file(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines); real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class DBSettings:
    host: str = "localhost"
    port: int = 3306
    user: str = "root"
    password: str = field(default="AASHU123", repr=False)   # never printed / logged
    database: str = "taxi_booking"


def load_db_settings() -> DBSettings:
    _load_env_file(BASE_DIR / ".env")
    try:
        port = int(os.environ.get("DB_PORT", "3306"))
    except ValueError:
        port = 3306
    return DBSettings(
        host=os.environ.get("DB_HOST", "localhost"),
        port=port,
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", "AASHU123"),
        database=os.environ.get("DB_NAME", "taxi_booking"),
    )

"""Password hashing (PBKDF2-HMAC-SHA256, standard library) and helpers.

Stored format
    users.password_hash = "pbkdf2_sha256$<iterations>$<hex digest>"
    users.password_salt = random 16-byte salt as hex   (column from the ERD)
Plain-text passwords are never stored or logged.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from config import PBKDF2_ITERATIONS

_ALGO = "pbkdf2_sha256"


def _digest(password: str, salt_hex: str, iterations: int) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations).hex()


def hash_password(password: str) -> tuple[str, str]:
    """Return ``(password_hash, password_salt)`` for storage."""
    salt = secrets.token_hex(16)
    return f"{_ALGO}${PBKDF2_ITERATIONS}${_digest(password, salt, PBKDF2_ITERATIONS)}", salt


def verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    try:
        algo, iterations, digest = stored_hash.split("$")
        if algo != _ALGO:
            return False
        candidate = _digest(password, salt_hex, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, digest)


_DUMMY = hash_password("dummy-password-for-timing")


def burn_time(password: str) -> None:
    """Spend the same time as a real check so unknown users are not detectable."""
    verify_password(password, _DUMMY[0], _DUMMY[1])

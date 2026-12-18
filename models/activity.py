"""System activity log (table ``activity_logs``)."""
from __future__ import annotations

from models.common import now


class Activity:
    @staticmethod
    def log(db, user_id, action: str, details: str = "") -> None:
        db.execute("INSERT INTO activity_logs (user_id, action, details, created_at)"
                   " VALUES (%s,%s,%s,%s)", (user_id, action[:50], details[:255], now()))

    @staticmethod
    def list_rows(db, limit=1000) -> list[dict]:
        return db.query(
            "SELECT a.log_id, a.created_at, a.action, a.details, u.username, u.role"
            " FROM activity_logs a LEFT JOIN users u ON u.user_id = a.user_id"
            f" ORDER BY a.log_id DESC LIMIT {int(limit)}")

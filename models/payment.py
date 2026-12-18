"""Payment model (table ``payments``).  Cash only - no payment gateway is used."""
from __future__ import annotations

import secrets

from models.common import dec

PAYMENT_STATUSES = ("Pending", "Paid", "Failed")

_SELECT = (
    "SELECT p.payment_id, p.booking_id, p.amount, p.payment_method, p.payment_status,"
    " p.payment_date, p.transaction_ref, b.customer_id, b.driver_id, b.pickup_location,"
    " b.drop_location, b.booking_status, cu.full_name AS customer_name,"
    " du.full_name AS driver_name"
    " FROM payments p JOIN bookings b ON b.booking_id = p.booking_id"
    " JOIN customers c ON c.customer_id = b.customer_id"
    " JOIN users cu ON cu.user_id = c.user_id"
    " LEFT JOIN drivers d ON d.driver_id = b.driver_id"
    " LEFT JOIN users du ON du.user_id = d.user_id")


class Payment:
    @staticmethod
    def new_reference(booking_id: int, when) -> str:
        return f"TXN-{when:%Y%m%d%H%M%S}-{booking_id}-{secrets.token_hex(2).upper()}"

    @staticmethod
    def create_pending(db, booking_id, amount, when) -> int:
        return db.execute(
            "INSERT INTO payments (booking_id, amount, payment_method, payment_status,"
            " payment_date, transaction_ref) VALUES (%s,%s,'Cash','Pending',%s,%s)",
            (booking_id, amount, when, Payment.new_reference(booking_id, when))).lastrowid

    @staticmethod
    def process_payment(db, payment_id, method, when) -> int:
        """Pending/Failed -> Paid (rowcount 0 if it was already paid)."""
        return db.execute(
            "UPDATE payments SET payment_status='Paid', payment_method=%s, payment_date=%s"
            " WHERE payment_id=%s AND payment_status IN ('Pending','Failed')",
            (method, when, payment_id)).rowcount

    @staticmethod
    def update_payment_status(db, payment_id, status, when=None) -> int:
        return db.execute(
            "UPDATE payments SET payment_status=%s, payment_date=COALESCE(%s, payment_date)"
            " WHERE payment_id=%s", (status, when, payment_id)).rowcount

    @staticmethod
    def get(db, payment_id):
        rows = Payment.list_rows(db, "p.payment_id=%s", (payment_id,))
        return rows[0] if rows else None

    @staticmethod
    def list_rows(db, where="", params=(), order="p.payment_id DESC", limit=None) -> list[dict]:
        sql = _SELECT + (f" WHERE {where}" if where else "") + f" ORDER BY {order}"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return db.query(sql, params)

    @staticmethod
    def totals(db, where="", params=()) -> dict:
        """Sum of amounts per payment status (Decimal)."""
        sql = ("SELECT p.payment_status AS status, SUM(p.amount) AS total, COUNT(*) AS n"
               " FROM payments p JOIN bookings b ON b.booking_id = p.booking_id")
        if where:
            sql += f" WHERE {where}"
        sql += " GROUP BY p.payment_status"
        out = {s: dec(0) for s in PAYMENT_STATUSES}
        counts = {s: 0 for s in PAYMENT_STATUSES}
        for r in db.query(sql, params):
            out[r["status"]] = dec(r["total"])
            counts[r["status"]] = r["n"]
        out["counts"] = counts
        return out

"""Booking model (table ``bookings``) incl. the rejection list."""
from __future__ import annotations

from models.common import placeholders

ACTIVE_STATUSES = ("Pending", "Accepted", "Arrived", "Started")
CUSTOMER_CANCELLABLE = ("Pending", "Accepted")          # "cancel when permitted"
ADMIN_CANCELLABLE = ACTIVE_STATUSES
ALL_STATUSES = ACTIVE_STATUSES + ("Completed", "Cancelled")

# One joined view of a booking with its trip, driver, taxi and payment.
DETAIL_SELECT = (
    "SELECT b.booking_id, b.customer_id, b.driver_id, b.taxi_id, b.pickup_location,"
    " b.drop_location, b.distance_km, b.fare, b.booking_date, b.booking_status,"
    " cu.full_name AS customer_name, c.phone_number AS customer_phone,"
    " du.full_name AS driver_name, du.phone_number AS driver_phone,"
    " t.vehicle_number, t.taxi_model,"
    " tr.trip_id, tr.trip_status, tr.start_time, tr.end_time,"
    " p.payment_id, p.payment_status, p.payment_method, p.payment_date, p.transaction_ref"
    " FROM bookings b"
    " JOIN customers c ON c.customer_id = b.customer_id"
    " JOIN users cu ON cu.user_id = c.user_id"
    " LEFT JOIN drivers d ON d.driver_id = b.driver_id"
    " LEFT JOIN users du ON du.user_id = d.user_id"
    " LEFT JOIN taxis t ON t.taxi_id = b.taxi_id"
    " LEFT JOIN trips tr ON tr.booking_id = b.booking_id"
    " LEFT JOIN payments p ON p.booking_id = b.booking_id")


class Booking:
    @staticmethod
    def create_booking(db, customer_id, pickup, drop, distance_km, fare, when) -> int:
        return db.execute(
            "INSERT INTO bookings (customer_id, pickup_location, drop_location, distance_km,"
            " fare, booking_date, booking_status) VALUES (%s,%s,%s,%s,%s,%s,'Pending')",
            (customer_id, pickup, drop, distance_km, fare, when)).lastrowid

    @staticmethod
    def list_detail(db, where="", params=(), order="b.booking_id DESC", limit=None):
        sql = DETAIL_SELECT
        if where:
            sql += f" WHERE {where}"          # 'where' is always a code constant
        sql += f" ORDER BY {order}"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return db.query(sql, params)

    @staticmethod
    def get(db, booking_id):
        rows = Booking.list_detail(db, "b.booking_id=%s", (booking_id,))
        return rows[0] if rows else None

    @staticmethod
    def active_for_customer(db, customer_id):
        rows = Booking.list_detail(
            db, f"b.customer_id=%s AND b.booking_status IN ({placeholders(ACTIVE_STATUSES)})",
            (customer_id, *ACTIVE_STATUSES), order="b.booking_id DESC", limit=1)
        return rows[0] if rows else None

    @staticmethod
    def pending_for_driver(db, driver_id) -> list[dict]:
        return Booking.list_detail(
            db,
            "b.booking_status='Pending' AND b.driver_id IS NULL AND NOT EXISTS"
            " (SELECT 1 FROM booking_rejections r WHERE r.booking_id = b.booking_id"
            " AND r.driver_id=%s)", (driver_id,), order="b.booking_id ASC")

    @staticmethod
    def claim(db, booking_id, driver_id, taxi_id) -> int:
        """Atomically assign a Pending booking to a driver.

        The WHERE clause is the guard that stops two drivers accepting the same
        booking: InnoDB serialises the two UPDATEs, so the second one matches no
        row and returns rowcount 0.
        """
        return db.execute(
            "UPDATE bookings SET driver_id=%s, taxi_id=%s, booking_status='Accepted'"
            " WHERE booking_id=%s AND booking_status='Pending' AND driver_id IS NULL",
            (driver_id, taxi_id, booking_id)).rowcount

    @staticmethod
    def reject(db, booking_id, driver_id, when) -> None:
        db.execute("INSERT INTO booking_rejections (booking_id, driver_id, rejected_at)"
                   " VALUES (%s,%s,%s)", (booking_id, driver_id, when))

    @staticmethod
    def set_status(db, booking_id, old, new) -> int:
        return db.execute("UPDATE bookings SET booking_status=%s"
                          " WHERE booking_id=%s AND booking_status=%s",
                          (new, booking_id, old)).rowcount

    @staticmethod
    def cancel_booking(db, booking_id, allowed=CUSTOMER_CANCELLABLE) -> int:
        """Cancel if the booking is still in one of ``allowed`` statuses."""
        rc = db.execute(
            f"UPDATE bookings SET booking_status='Cancelled' WHERE booking_id=%s"
            f" AND booking_status IN ({placeholders(allowed)})",
            (booking_id, *allowed)).rowcount
        if rc == 1:
            db.execute("UPDATE trips SET trip_status='Cancelled' WHERE booking_id=%s"
                       " AND trip_status IN ('Accepted','Arrived','Started')", (booking_id,))
        return rc

    @staticmethod
    def count_by_status(db) -> dict:
        rows = db.query("SELECT booking_status AS status, COUNT(*) AS n FROM bookings"
                        " GROUP BY booking_status")
        counts = {s: 0 for s in ALL_STATUSES}
        counts.update({r["status"]: r["n"] for r in rows})
        return counts

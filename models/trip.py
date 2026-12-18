"""Trip model (table ``trips``).  One trip is generated per accepted booking."""
from __future__ import annotations

TRIP_FLOW = {"Accepted": "Arrived", "Arrived": "Started", "Started": "Completed"}
ACTIVE_TRIP_STATUSES = ("Accepted", "Arrived", "Started")
ALL_TRIP_STATUSES = ACTIVE_TRIP_STATUSES + ("Completed", "Cancelled")

_SELECT = (
    "SELECT tr.trip_id, tr.booking_id, tr.driver_id, tr.trip_status, tr.start_time, tr.end_time,"
    " b.pickup_location, b.drop_location, b.distance_km, b.fare, b.booking_date,"
    " b.customer_id, cu.full_name AS customer_name, c.phone_number AS customer_phone,"
    " du.full_name AS driver_name, tx.vehicle_number, tx.taxi_model,"
    " p.payment_id, p.payment_status"
    " FROM trips tr JOIN bookings b ON b.booking_id = tr.booking_id"
    " JOIN customers c ON c.customer_id = b.customer_id"
    " JOIN users cu ON cu.user_id = c.user_id"
    " JOIN drivers d ON d.driver_id = tr.driver_id"
    " JOIN users du ON du.user_id = d.user_id"
    " LEFT JOIN taxis tx ON tx.taxi_id = b.taxi_id"
    " LEFT JOIN payments p ON p.booking_id = b.booking_id")


class Trip:
    @staticmethod
    def accept_trip(db, booking_id, driver_id) -> int:
        return db.execute("INSERT INTO trips (booking_id, driver_id, trip_status)"
                          " VALUES (%s,%s,'Accepted')", (booking_id, driver_id)).lastrowid

    @staticmethod
    def list_rows(db, where="", params=(), order="tr.trip_id DESC", limit=None) -> list[dict]:
        sql = _SELECT + (f" WHERE {where}" if where else "") + f" ORDER BY {order}"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return db.query(sql, params)

    @staticmethod
    def get(db, trip_id):
        rows = Trip.list_rows(db, "tr.trip_id=%s", (trip_id,))
        return rows[0] if rows else None

    @staticmethod
    def current_for_driver(db, driver_id):
        rows = Trip.list_rows(
            db, "tr.driver_id=%s AND tr.trip_status IN ('Accepted','Arrived','Started')",
            (driver_id,), limit=1)
        return rows[0] if rows else None

    @staticmethod
    def transition(db, trip_id, old, new, start_time=None, end_time=None) -> int:
        return db.execute(
            "UPDATE trips SET trip_status=%s,"
            " start_time=COALESCE(%s, start_time), end_time=COALESCE(%s, end_time)"
            " WHERE trip_id=%s AND trip_status=%s",
            (new, start_time, end_time, trip_id, old)).rowcount

    @staticmethod
    def complete_trip(db, trip_id, when) -> int:
        return Trip.transition(db, trip_id, "Started", "Completed", end_time=when)

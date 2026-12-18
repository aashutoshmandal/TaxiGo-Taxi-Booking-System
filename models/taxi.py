"""Taxi model (table ``taxis``)."""
from __future__ import annotations


class Taxi:
    STATUSES = ("Active", "Inactive")

    @staticmethod
    def create(db, driver_id, vehicle_number, taxi_model, status="Active") -> int:
        return db.execute(
            "INSERT INTO taxis (driver_id, vehicle_number, taxi_model, taxi_status)"
            " VALUES (%s,%s,%s,%s)", (driver_id, vehicle_number, taxi_model, status)).lastrowid

    @staticmethod
    def get(db, taxi_id):
        return db.query_one(
            "SELECT taxi_id, driver_id, vehicle_number, taxi_model, taxi_status"
            " FROM taxis WHERE taxi_id=%s", (taxi_id,))

    @staticmethod
    def update(db, taxi_id, vehicle_number, taxi_model, status) -> None:
        db.execute("UPDATE taxis SET vehicle_number=%s, taxi_model=%s, taxi_status=%s"
                   " WHERE taxi_id=%s", (vehicle_number, taxi_model, status, taxi_id))

    @staticmethod
    def update_availability(db, taxi_id, status) -> None:
        db.execute("UPDATE taxis SET taxi_status=%s WHERE taxi_id=%s", (status, taxi_id))

    @staticmethod
    def delete(db, taxi_id) -> None:
        db.execute("DELETE FROM taxis WHERE taxi_id=%s", (taxi_id,))

    @staticmethod
    def for_driver(db, driver_id) -> list[dict]:
        return db.query(
            "SELECT taxi_id, driver_id, vehicle_number, taxi_model, taxi_status"
            " FROM taxis WHERE driver_id=%s ORDER BY taxi_id", (driver_id,))

    @staticmethod
    def first_active(db, driver_id):
        return db.query_one(
            "SELECT taxi_id, vehicle_number, taxi_model FROM taxis"
            " WHERE driver_id=%s AND taxi_status='Active' ORDER BY taxi_id LIMIT 1", (driver_id,))

    @staticmethod
    def list_all(db) -> list[dict]:
        return db.query(
            "SELECT t.taxi_id, t.driver_id, t.vehicle_number, t.taxi_model, t.taxi_status,"
            " u.full_name AS driver_name, d.approval_status"
            " FROM taxis t JOIN drivers d ON d.driver_id = t.driver_id"
            " JOIN users u ON u.user_id = d.user_id ORDER BY t.taxi_id")

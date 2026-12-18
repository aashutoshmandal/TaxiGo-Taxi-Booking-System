"""Driver side of the workflow: profile, taxis, requests, trips, earnings."""
from __future__ import annotations

from controllers.base import BaseController, requires_role
from errors import ConflictError, NotFoundError, ValidationError
from models.activity import Activity
from models.booking import Booking
from models.common import now, scalar
from models.payment import Payment
from models.taxi import Taxi
from models.trip import TRIP_FLOW, Trip
from models.user import Driver, User
from services.validation_service import Validator, check


class DriverController(BaseController):
    def _driver(self, db=None) -> Driver:
        return Driver.load(db or self.db, self.session.user.user_id)

    # ----------------------------------------------------------------- profile
    @requires_role("Driver")
    def get_driver(self) -> Driver:
        return self._driver()

    @requires_role("Driver")
    def update_licence(self, licence) -> Driver:
        c = check({"licence": (Validator.licence, licence)})
        driver = self._driver()
        errors = User.find_duplicates(self.db, licence=c["licence"],
                                      exclude_user_id=driver.user_id)
        if errors:
            raise ValidationError(errors)
        with self.db.transaction() as tx:
            Driver.update_licence(tx, driver.driver_id, c["licence"])
            Activity.log(tx, driver.user_id, "LICENCE_UPDATE", "Driving licence updated")
        return self._driver()

    @requires_role("Driver")
    def set_availability(self, status) -> Driver:
        c = check({"status": (Validator.choice(("Available", "Unavailable"), "Status"), status)})
        driver = self._driver()
        if c["status"] == "Available":
            if not driver.is_approved:
                raise ConflictError("Your registration has not been approved by the "
                                    "administrator yet, so you cannot go Available.")
            if not Driver.has_active_taxi(self.db, driver.driver_id):
                raise ConflictError("Add an active taxi (vehicle) before going Available.")
        with self.db.transaction() as tx:
            Driver.set_availability(tx, driver.driver_id, c["status"])
            Activity.log(tx, driver.user_id, "AVAILABILITY", f"Set {c['status']}")
        return self._driver()

    def eligibility(self, driver: Driver) -> tuple[bool, str]:
        """Can this driver currently see / accept booking requests?"""
        if not driver.is_approved:
            return False, ("Your registration is "
                           f"{driver.approval_status.lower()}. You can receive bookings "
                           "after the administrator approves it.")
        if not Driver.has_active_taxi(self.db, driver.driver_id):
            return False, "Add an active taxi (vehicle) to receive booking requests."
        if driver.availability_status != "Available":
            return False, "You are Unavailable. Set yourself Available to see booking requests."
        return True, ""

    # ------------------------------------------------------------------- taxis
    @requires_role("Driver")
    def list_taxis(self) -> list[dict]:
        return Taxi.for_driver(self.db, self._driver().driver_id)

    @requires_role("Driver")
    def add_taxi(self, vehicle_number, taxi_model) -> int:
        c = check({"vehicle_number": (Validator.vehicle_number, vehicle_number),
                   "taxi_model": (Validator.taxi_model, taxi_model)})
        driver = self._driver()
        self._ensure_vehicle_free(c["vehicle_number"])
        with self.db.transaction() as tx:
            taxi_id = Taxi.create(tx, driver.driver_id, c["vehicle_number"], c["taxi_model"])
            Activity.log(tx, driver.user_id, "TAXI_ADDED", f"Taxi {c['vehicle_number']} added")
        return taxi_id

    @requires_role("Driver")
    def update_taxi(self, taxi_id, vehicle_number, taxi_model, status) -> None:
        c = check({"vehicle_number": (Validator.vehicle_number, vehicle_number),
                   "taxi_model": (Validator.taxi_model, taxi_model),
                   "status": (Validator.choice(Taxi.STATUSES, "Status"), status)})
        driver = self._driver()
        self._own_taxi(taxi_id, driver)
        self._ensure_vehicle_free(c["vehicle_number"], exclude=taxi_id)
        with self.db.transaction() as tx:
            Taxi.update(tx, taxi_id, c["vehicle_number"], c["taxi_model"], c["status"])
            Activity.log(tx, driver.user_id, "TAXI_UPDATED", f"Taxi #{taxi_id} updated")

    @requires_role("Driver")
    def delete_taxi(self, taxi_id) -> None:
        driver = self._driver()
        self._own_taxi(taxi_id, driver)
        with self.db.transaction() as tx:
            Taxi.delete(tx, taxi_id)      # IntegrityViolation if it has trip history
            Activity.log(tx, driver.user_id, "TAXI_DELETED", f"Taxi #{taxi_id} deleted")

    def _own_taxi(self, taxi_id, driver: Driver) -> dict:
        taxi = Taxi.get(self.db, taxi_id)
        if not taxi or taxi["driver_id"] != driver.driver_id:
            raise NotFoundError("Taxi not found.")
        return taxi

    def _ensure_vehicle_free(self, vehicle_number, exclude=0) -> None:
        row = self.db.query_one("SELECT taxi_id FROM taxis WHERE vehicle_number=%s"
                                " AND taxi_id<>%s", (vehicle_number, exclude))
        if row:
            raise ValidationError(
                {"vehicle_number": "That vehicle registration number is already registered."})

    # ---------------------------------------------------------------- requests
    @requires_role("Driver")
    def incoming_requests(self) -> list[dict]:
        """Pending bookings visible to this driver (approved + available drivers only)."""
        driver = self._driver()
        ok, _ = self.eligibility(driver)
        if not ok:
            return []
        rows = Booking.pending_for_driver(self.db, driver.driver_id)
        for r in rows:                         # privacy: no phone before acceptance
            r["customer_phone"] = None
            r["customer_name"] = r["customer_name"].split()[0]
        return rows

    @requires_role("Driver")
    def accept_trip(self, booking_id) -> dict:
        driver = self._driver()
        with self.db.transaction() as tx:
            Driver.lock_row(tx, driver.driver_id)
            ok, reason = self.eligibility(Driver.load(tx, driver.user_id))
            if not ok:
                raise ConflictError(reason)
            if Driver.has_active_trip(tx, driver.driver_id):
                raise ConflictError("Finish your current trip before accepting another one.")
            taxi = Taxi.first_active(tx, driver.driver_id)
            if Booking.claim(tx, booking_id, driver.driver_id, taxi["taxi_id"]) != 1:
                raise ConflictError("This booking was already accepted by another driver "
                                    "or has been cancelled.")
            Trip.accept_trip(tx, booking_id, driver.driver_id)
            Activity.log(tx, driver.user_id, "TRIP_ACCEPTED", f"Booking #{booking_id} accepted")
            return Trip.current_for_driver(tx, driver.driver_id)

    @requires_role("Driver")
    def reject_trip(self, booking_id) -> None:
        driver = self._driver()
        with self.db.transaction() as tx:
            b = Booking.get(tx, booking_id)
            if not b or b["booking_status"] != "Pending":
                raise ConflictError("This booking is no longer open.")
            Booking.reject(tx, booking_id, driver.driver_id, now())
            Activity.log(tx, driver.user_id, "TRIP_REJECTED", f"Booking #{booking_id} rejected")

    # ------------------------------------------------------------------- trips
    @requires_role("Driver")
    def current_trip(self):
        return Trip.current_for_driver(self.db, self._driver().driver_id)

    @requires_role("Driver")
    def update_trip_status(self, trip_id, new_status) -> dict:
        driver = self._driver()
        with self.db.transaction() as tx:
            trip = Trip.get(tx, trip_id)
            if not trip or trip["driver_id"] != driver.driver_id:
                raise NotFoundError("Trip not found.")
            current = trip["trip_status"]
            if TRIP_FLOW.get(current) != new_status:
                raise ConflictError(f"A trip that is '{current}' cannot be changed to "
                                    f"'{new_status}'.")
            when = now()
            moved = Trip.transition(
                tx, trip_id, current, new_status,
                start_time=when if new_status == "Started" else None,
                end_time=when if new_status == "Completed" else None)
            if moved != 1 or Booking.set_status(tx, trip["booking_id"], current, new_status) != 1:
                raise ConflictError("The trip was changed (for example cancelled) while you "
                                    "were updating it. Please refresh.")
            if new_status == "Completed":
                Payment.create_pending(tx, trip["booking_id"], trip["fare"], when)
            Activity.log(tx, driver.user_id, "TRIP_" + new_status.upper(),
                         f"Trip #{trip_id} (booking #{trip['booking_id']}) -> {new_status}")
            return Trip.get(tx, trip_id)

    @requires_role("Driver")
    def trip_history(self) -> list[dict]:
        return Trip.list_rows(self.db, "tr.driver_id=%s", (self._driver().driver_id,))

    # ---------------------------------------------------------------- earnings
    @requires_role("Driver")
    def view_earnings(self) -> dict:
        did = self._driver().driver_id
        totals = Payment.totals(self.db, "b.driver_id=%s", (did,))
        completed = scalar(self.db, "SELECT COUNT(*) AS n FROM trips WHERE driver_id=%s"
                           " AND trip_status='Completed'", (did,))
        pending_requests = len(self.incoming_requests())
        return {"total_earnings": totals["Paid"], "pending_amount": totals["Pending"],
                "failed_amount": totals["Failed"], "completed_trips": completed,
                "paid_trips": totals["counts"]["Paid"], "pending_requests": pending_requests}

    @requires_role("Driver")
    def payments(self) -> list[dict]:
        return Payment.list_rows(self.db, "b.driver_id=%s", (self._driver().driver_id,))


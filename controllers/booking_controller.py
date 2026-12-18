"""Customer side of the booking workflow."""
from __future__ import annotations

from controllers.base import BaseController, requires_role
from errors import ConflictError, NotFoundError, ValidationError
from models.activity import Activity
from models.booking import CUSTOMER_CANCELLABLE, Booking
from models.common import dec, now, scalar
from models.payment import Payment
from models.user import Customer, Driver
from services.fare_service import calculate_fare, format_money
from services.validation_service import Validator, check


class BookingController(BaseController):
    def _customer(self) -> Customer:
        """Fresh Customer record of the logged-in user."""
        return Customer.load(self.db, self.session.user.user_id)

    # ------------------------------------------------------------------ search
    @requires_role("Customer")
    def search_taxi(self) -> list[dict]:
        """Available drivers / taxis a customer can currently be matched with."""
        return Driver.available_for_customers(self.db)

    # -------------------------------------------------------------------- fare
    @requires_role("Customer")
    def preview_fare(self, distance_text):
        """Fare for the live preview.  Raises ValidationError on bad distance."""
        distance = check({"distance": (Validator.distance, distance_text)})["distance"]
        return calculate_fare(distance)

    # ---------------------------------------------------------------- booking
    @requires_role("Customer")
    def book_taxi(self, pickup, drop, distance_text) -> dict:
        c = check({"pickup": (Validator.location, pickup),
                   "drop": (Validator.location, drop),
                   "distance": (Validator.distance, distance_text)})
        if c["pickup"].lower() == c["drop"].lower():
            raise ValidationError({"drop": "Pickup and destination must be different."})
        fare = calculate_fare(c["distance"])       # always computed here, never typed in
        customer = self._customer()
        with self.db.transaction() as tx:
            if Booking.active_for_customer(tx, customer.customer_id):
                raise ConflictError(
                    "You already have an active booking. Complete or cancel it "
                    "before booking another taxi.")
            booking_id = Booking.create_booking(
                tx, customer.customer_id, c["pickup"], c["drop"], c["distance"], fare, now())
            Activity.log(tx, customer.user_id, "BOOKING_CREATED",
                         f"Booking #{booking_id}: {c['pickup']} -> {c['drop']}, "
                         f"{c['distance']} km, {format_money(fare)}")
            booking = Booking.get(tx, booking_id)
        booking["confirmation"] = self.confirmation_text(booking)
        return booking

    @staticmethod
    def confirmation_text(b: dict) -> str:
        return (f"Booking #{b['booking_id']} confirmed\n\n"
                f"From:      {b['pickup_location']}\n"
                f"To:        {b['drop_location']}\n"
                f"Distance:  {dec(b['distance_km']):.2f} km\n"
                f"Fare:      {format_money(b['fare'])}  (Rs. 40 per km, paying cash)\n\n"
                "Status: Pending - waiting for an available driver to accept.")

    # ---------------------------------------------------------------- viewing
    @requires_role("Customer")
    def view_booking(self, booking_id: int) -> dict:
        b = Booking.get(self.db, booking_id)
        if not b or b["customer_id"] != self._customer().customer_id:
            raise NotFoundError("Booking not found.")
        if b["booking_status"] == "Pending":      # driver details only after acceptance
            b["driver_phone"] = None
        return b

    @requires_role("Customer")
    def view_bookings(self) -> list[dict]:
        return Booking.list_detail(self.db, "b.customer_id=%s",
                                   (self._customer().customer_id,))

    @requires_role("Customer")
    def active_booking(self):
        return Booking.active_for_customer(self.db, self._customer().customer_id)

    @requires_role("Customer")
    def summary(self) -> dict:
        cid = self._customer().customer_id
        total = scalar(self.db, "SELECT COUNT(*) AS n FROM bookings WHERE customer_id=%s", (cid,))
        completed = scalar(self.db, "SELECT COUNT(*) AS n FROM bookings WHERE customer_id=%s"
                           " AND booking_status='Completed'", (cid,))
        totals = Payment.totals(self.db, "b.customer_id=%s", (cid,))
        return {"total_bookings": total, "completed_trips": completed,
                "total_paid": totals["Paid"],
                "amount_due": totals["Pending"] + totals["Failed"],
                "unpaid_count": totals["counts"]["Pending"] + totals["counts"]["Failed"]}

    # ------------------------------------------------------------------ cancel
    @requires_role("Customer")
    def cancel_booking(self, booking_id: int) -> None:
        customer = self._customer()
        with self.db.transaction() as tx:
            b = Booking.get(tx, booking_id)
            if not b or b["customer_id"] != customer.customer_id:
                raise NotFoundError("Booking not found.")
            if b["booking_status"] not in CUSTOMER_CANCELLABLE:
                raise ConflictError(
                    f"A booking that is '{b['booking_status']}' can no longer be cancelled. "
                    "Only Pending or Accepted bookings can be cancelled.")
            if Booking.cancel_booking(tx, booking_id, CUSTOMER_CANCELLABLE) != 1:
                raise ConflictError("The booking changed while you were cancelling it. "
                                    "Please refresh and try again.")
            Activity.log(tx, customer.user_id, "BOOKING_CANCELLED",
                         f"Booking #{booking_id} cancelled by customer")


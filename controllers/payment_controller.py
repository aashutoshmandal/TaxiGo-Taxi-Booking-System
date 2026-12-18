"""Cash payments: customer pays, driver and admin can see the status.

No online payment gateway is integrated - the only supported method is Cash.
"""
from __future__ import annotations

from controllers.base import BaseController, requires_role
from errors import ConflictError, NotFoundError, ValidationError
from models.activity import Activity
from models.booking import Booking
from models.common import now
from models.payment import PAYMENT_STATUSES, Payment
from models.user import Customer
from services.fare_service import format_money
from services.validation_service import Validator, check


class PaymentController(BaseController):
    SUPPORTED_METHODS = ("Cash",)

    # ---------------------------------------------------------------- customer
    @requires_role("Customer")
    def make_payment(self, booking_id, method="Cash") -> dict:
        if method not in self.SUPPORTED_METHODS:
            raise ValidationError({"method": "Only cash payment is supported."})
        customer = Customer.load(self.db, self.session.user.user_id)
        with self.db.transaction() as tx:
            b = Booking.get(tx, booking_id)
            if not b or b["customer_id"] != customer.customer_id:
                raise NotFoundError("Booking not found.")
            if b["booking_status"] != "Completed" or not b["payment_id"]:
                raise ConflictError("You can pay only after the driver has completed the trip.")
            if b["payment_status"] == "Paid":
                raise ConflictError("This booking has already been paid.")
            if Payment.process_payment(tx, b["payment_id"], method, now()) != 1:
                raise ConflictError("The payment could not be recorded. Please refresh.")
            Activity.log(tx, customer.user_id, "PAYMENT_PAID",
                         f"Booking #{booking_id} paid by {method}: {format_money(b['fare'])}")
            return Payment.get(tx, b["payment_id"])

    @requires_role("Customer")
    def payment_history(self) -> list[dict]:
        customer = Customer.load(self.db, self.session.user.user_id)
        return Payment.list_rows(self.db, "b.customer_id=%s", (customer.customer_id,))

    # -------------------------------------------------------------------- admin
    @requires_role("Admin")
    def all_payments(self) -> list[dict]:
        return Payment.list_rows(self.db, limit=5000)

    @requires_role("Admin")
    def payment_totals(self) -> dict:
        return Payment.totals(self.db)

    @requires_role("Admin")
    def update_payment_status(self, payment_id, status) -> dict:
        c = check({"status": (Validator.choice(PAYMENT_STATUSES, "Status"), status)})
        with self.db.transaction() as tx:
            current = Payment.get(tx, payment_id)
            if not current:
                raise NotFoundError("Payment not found.")
            if current["booking_status"] != "Completed":
                raise ConflictError("Only payments of completed trips can be changed.")
            Payment.update_payment_status(tx, payment_id, c["status"],
                                          now() if c["status"] == "Paid" else None)
            Activity.log(tx, self.session.user.user_id, "PAYMENT_ADMIN",
                         f"Payment #{payment_id}: {current['payment_status']} -> {c['status']}")
            return Payment.get(tx, payment_id)

"""Everything the administrator can do."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta

from controllers.base import BaseController, requires_role
from errors import (ConflictError, IntegrityViolation, NotFoundError, ValidationError)
from models.activity import Activity
from models.booking import ADMIN_CANCELLABLE, Booking
from models.common import dec, scalar
from models.payment import Payment
from models.taxi import Taxi
from models.trip import Trip
from models.user import Customer, Driver, User
from services import account_service
from services.validation_service import Validator, check

REPORT_TYPES = ("Revenue by day", "Bookings by status", "Driver earnings", "Customer activity")


class AdminController(BaseController):
    def _admin_id(self) -> int:
        return self.session.user.user_id

    # --------------------------------------------------------------- dashboard
    @requires_role("Admin")
    def dashboard_stats(self) -> dict:
        db = self.db
        by_status = Booking.count_by_status(db)
        totals = Payment.totals(db)
        return {
            "customers": scalar(db, "SELECT COUNT(*) AS n FROM customers"),
            "drivers": scalar(db, "SELECT COUNT(*) AS n FROM drivers"),
            "pending_drivers": scalar(db, "SELECT COUNT(*) AS n FROM drivers"
                                      " WHERE approval_status='Pending'"),
            "taxis": scalar(db, "SELECT COUNT(*) AS n FROM taxis"),
            "bookings": sum(by_status.values()),
            "active_trips": scalar(db, "SELECT COUNT(*) AS n FROM trips WHERE trip_status"
                                   " IN ('Accepted','Arrived','Started')"),
            "revenue": totals["Paid"],
            "pending_payments": totals["Pending"] + totals["Failed"],
            "by_status": by_status,
            "recent_bookings": Booking.list_detail(db, limit=8),
        }

    # --------------------------------------------------------------- customers
    @requires_role("Admin")
    def manage_customers(self) -> list[dict]:
        return Customer.list_rows(self.db)

    @requires_role("Admin")
    def add_customer(self, full_name, username, email, phone, password) -> int:
        c = account_service.clean_account_fields(dict(
            full_name=full_name, username=username, email=email, phone=phone,
            password=password))
        user_id = account_service.create_customer(self.db, c)
        Activity.log(self.db, self._admin_id(), "ADMIN_ADD_CUSTOMER", f"Added '{c['username']}'")
        return user_id

    @requires_role("Admin")
    def update_customer(self, user_id, full_name, email, phone) -> None:
        self._require_target(user_id, "Customer")
        self._update_basic(user_id, full_name, email, phone)

    # ----------------------------------------------------------------- drivers
    @requires_role("Admin")
    def manage_drivers(self) -> list[dict]:
        return Driver.list_rows(self.db)

    @requires_role("Admin")
    def add_driver(self, full_name, username, email, phone, licence, password) -> int:
        c = account_service.clean_account_fields(dict(
            full_name=full_name, username=username, email=email, phone=phone,
            password=password))
        c.update(check({"licence": (Validator.licence, licence)}))
        user_id = account_service.create_driver(self.db, c, approval="Approved")
        Activity.log(self.db, self._admin_id(), "ADMIN_ADD_DRIVER", f"Added '{c['username']}'")
        return user_id

    @requires_role("Admin")
    def update_driver(self, user_id, full_name, email, phone, licence) -> None:
        self._require_target(user_id, "Driver")
        lic = check({"licence": (Validator.licence, licence)})["licence"]
        errors = User.find_duplicates(self.db, licence=lic, exclude_user_id=user_id)
        if errors:
            raise ValidationError(errors)
        with self.db.transaction():
            self._update_basic(user_id, full_name, email, phone)
            Driver.update_licence(self.db, Driver.load(self.db, user_id).driver_id, lic)

    @requires_role("Admin")
    def set_driver_approval(self, driver_id, status) -> None:
        c = check({"status": (Validator.choice(("Approved", "Rejected"), "Decision"), status)})
        with self.db.transaction() as tx:
            if Driver.set_approval(tx, driver_id, c["status"]) != 1:
                raise NotFoundError("Driver not found.")
            Activity.log(tx, self._admin_id(), "DRIVER_" + c["status"].upper(),
                         f"Driver #{driver_id} {c['status'].lower()}")

    # ------------------------------------------------- shared user operations
    @requires_role("Admin")
    def set_account_active(self, user_id, active: bool) -> None:
        target = self._require_target(user_id)
        if target["user_id"] == self._admin_id():
            raise ConflictError("You cannot deactivate your own account.")
        with self.db.transaction() as tx:
            User.set_active(tx, user_id, active)
            if not active and target["role"] == "Driver":
                Driver.set_availability(tx, Driver.load(tx, user_id).driver_id, "Unavailable")
            Activity.log(tx, self._admin_id(), "ACCOUNT_ACTIVE" if active else "ACCOUNT_INACTIVE",
                         f"'{target['username']}' {'activated' if active else 'deactivated'}")

    @requires_role("Admin")
    def reset_password(self, user_id, new_password) -> None:
        pwd = check({"password": (Validator.password, new_password)})["password"]
        target = self._require_target(user_id)
        with self.db.transaction() as tx:
            User.set_password(tx, user_id, pwd)
            Activity.log(tx, self._admin_id(), "ADMIN_RESET_PASSWORD",
                         f"Password reset for '{target['username']}'")

    @requires_role("Admin")
    def delete_user(self, user_id) -> None:
        target = self._require_target(user_id)
        if target["role"] == "Admin" or target["user_id"] == self._admin_id():
            raise ConflictError("Administrator accounts cannot be deleted here.")
        try:
            with self.db.transaction() as tx:
                User.delete(tx, user_id)
                Activity.log(tx, self._admin_id(), "ADMIN_DELETE_USER",
                             f"Deleted {target['role'].lower()} '{target['username']}'")
        except IntegrityViolation:
            raise ConflictError(
                f"'{target['username']}' has booking or trip history and cannot be deleted. "
                "Deactivate the account instead.") from None

    def _require_target(self, user_id, role=None) -> dict:
        row = User.get_row(self.db, user_id)
        if not row or (role and row["role"] != role):
            raise NotFoundError("User not found.")
        return row

    def _update_basic(self, user_id, full_name, email, phone) -> None:
        c = check({"full_name": (Validator.full_name, full_name),
                   "email": (Validator.email, email), "phone": (Validator.phone, phone)})
        errors = User.find_duplicates(self.db, email=c["email"], exclude_user_id=user_id)
        if errors:
            raise ValidationError(errors)
        with self.db.transaction() as tx:
            User.update_basic(tx, user_id, c["full_name"], c["email"], c["phone"])
            if tx.query_one("SELECT 1 AS x FROM customers WHERE user_id=%s", (user_id,)):
                Customer.update_phone(tx, user_id, c["phone"])
            Activity.log(tx, self._admin_id(), "ADMIN_EDIT_USER", f"Edited user #{user_id}")

    # ------------------------------------------------------------------- taxis
    @requires_role("Admin")
    def manage_taxis(self) -> list[dict]:
        return Taxi.list_all(self.db)

    def _clean_taxi(self, vehicle_number, taxi_model, status, taxi_id=0) -> dict:
        c = check({"vehicle_number": (Validator.vehicle_number, vehicle_number),
                   "taxi_model": (Validator.taxi_model, taxi_model),
                   "status": (Validator.choice(Taxi.STATUSES, "Status"), status)})
        if self.db.query_one("SELECT taxi_id FROM taxis WHERE vehicle_number=%s AND taxi_id<>%s",
                             (c["vehicle_number"], taxi_id)):
            raise ValidationError(
                {"vehicle_number": "That vehicle registration number is already registered."})
        return c

    @requires_role("Admin")
    def add_taxi(self, driver_id, vehicle_number, taxi_model, status="Active") -> int:
        c = self._clean_taxi(vehicle_number, taxi_model, status)
        if not self.db.query_one("SELECT driver_id FROM drivers WHERE driver_id=%s", (driver_id,)):
            raise ValidationError({"driver": "Select a driver."})
        with self.db.transaction() as tx:
            taxi_id = Taxi.create(tx, driver_id, c["vehicle_number"], c["taxi_model"], c["status"])
            Activity.log(tx, self._admin_id(), "ADMIN_ADD_TAXI", f"Taxi {c['vehicle_number']}")
        return taxi_id

    @requires_role("Admin")
    def update_taxi(self, taxi_id, vehicle_number, taxi_model, status) -> None:
        if not Taxi.get(self.db, taxi_id):
            raise NotFoundError("Taxi not found.")
        c = self._clean_taxi(vehicle_number, taxi_model, status, taxi_id)
        with self.db.transaction() as tx:
            Taxi.update(tx, taxi_id, c["vehicle_number"], c["taxi_model"], c["status"])
            Activity.log(tx, self._admin_id(), "ADMIN_EDIT_TAXI", f"Taxi #{taxi_id} edited")

    @requires_role("Admin")
    def delete_taxi(self, taxi_id) -> None:
        if not Taxi.get(self.db, taxi_id):
            raise NotFoundError("Taxi not found.")
        try:
            with self.db.transaction() as tx:
                Taxi.delete(tx, taxi_id)
                Activity.log(tx, self._admin_id(), "ADMIN_DELETE_TAXI", f"Taxi #{taxi_id} deleted")
        except IntegrityViolation:
            raise ConflictError("This taxi has trip history and cannot be deleted. "
                                "Set its status to Inactive instead.") from None

    # ---------------------------------------------------------------- bookings
    @requires_role("Admin")
    def manage_bookings(self) -> list[dict]:
        return Booking.list_detail(self.db, limit=5000)

    @requires_role("Admin")
    def cancel_booking(self, booking_id) -> None:
        with self.db.transaction() as tx:
            b = Booking.get(tx, booking_id)
            if not b:
                raise NotFoundError("Booking not found.")
            if Booking.cancel_booking(tx, booking_id, ADMIN_CANCELLABLE) != 1:
                raise ConflictError(f"A booking that is '{b['booking_status']}' cannot be "
                                    "cancelled.")
            Activity.log(tx, self._admin_id(), "ADMIN_CANCEL_BOOKING",
                         f"Booking #{booking_id} cancelled by admin")

    @requires_role("Admin")
    def monitor_trips(self) -> list[dict]:
        return Trip.list_rows(self.db, limit=5000)

    @requires_role("Admin")
    def activity_log(self) -> list[dict]:
        return Activity.list_rows(self.db)

    # ----------------------------------------------------------------- reports
    @requires_role("Admin")
    def generate_reports(self, report_type, date_from="", date_to="") -> dict:
        c = check({"report_type": (Validator.choice(REPORT_TYPES, "Report"), report_type),
                   "date_from": (Validator.date_text("From date"), date_from),
                   "date_to": (Validator.date_text("To date"), date_to)})
        start = datetime.combine(c["date_from"], datetime.min.time()) if c["date_from"] \
            else datetime(2000, 1, 1)
        end = (datetime.combine(c["date_to"], datetime.min.time()) + timedelta(days=1)) \
            if c["date_to"] else datetime.now() + timedelta(days=1)
        if start >= end:
            raise ValidationError({"date_to": "'To' date must not be before 'From' date."})
        rng = (start, end)
        db = self.db
        kind = c["report_type"]
        if kind == "Revenue by day":
            rows = db.query(
                "SELECT DATE(payment_date) AS day, COUNT(*) AS payments, SUM(amount) AS revenue"
                " FROM payments WHERE payment_status='Paid' AND payment_date>=%s"
                " AND payment_date<%s GROUP BY DATE(payment_date) ORDER BY day", rng)
            cols = [("day", "Date"), ("payments", "Paid payments"), ("revenue", "Revenue (Rs.)")]
            total = sum((dec(r["revenue"]) for r in rows), dec(0))
            summary = f"Total revenue: Rs. {total:,.2f} from {sum(r['payments'] for r in rows)} payments"
        elif kind == "Bookings by status":
            rows = db.query(
                "SELECT booking_status AS status, COUNT(*) AS bookings, SUM(fare) AS total_fare,"
                " SUM(distance_km) AS total_km FROM bookings WHERE booking_date>=%s"
                " AND booking_date<%s GROUP BY booking_status ORDER BY booking_status", rng)
            cols = [("status", "Status"), ("bookings", "Bookings"),
                    ("total_fare", "Total fare (Rs.)"), ("total_km", "Total km")]
            summary = f"Total bookings: {sum(r['bookings'] for r in rows)}"
        elif kind == "Driver earnings":
            rows = db.query(
                "SELECT u.full_name AS driver, d.licence_number AS licence,"
                " COUNT(p.payment_id) AS paid_trips, COALESCE(SUM(p.amount), 0) AS earnings"
                " FROM drivers d JOIN users u ON u.user_id = d.user_id"
                " LEFT JOIN bookings b ON b.driver_id = d.driver_id"
                " LEFT JOIN payments p ON p.booking_id = b.booking_id"
                " AND p.payment_status='Paid' AND p.payment_date>=%s AND p.payment_date<%s"
                " GROUP BY d.driver_id, u.full_name, d.licence_number ORDER BY earnings DESC",
                rng)
            cols = [("driver", "Driver"), ("licence", "Licence no."),
                    ("paid_trips", "Paid trips"), ("earnings", "Earnings (Rs.)")]
            summary = f"Total driver earnings: Rs. {sum((dec(r['earnings']) for r in rows), dec(0)):,.2f}"
        else:
            rows = db.query(
                "SELECT u.full_name AS customer, u.email AS email,"
                " COUNT(b.booking_id) AS bookings,"
                " COALESCE(SUM(CASE WHEN b.booking_status='Completed' THEN b.fare ELSE 0 END), 0)"
                " AS completed_fare"
                " FROM customers c JOIN users u ON u.user_id = c.user_id"
                " LEFT JOIN bookings b ON b.customer_id = c.customer_id"
                " AND b.booking_date>=%s AND b.booking_date<%s"
                " GROUP BY c.customer_id, u.full_name, u.email ORDER BY bookings DESC", rng)
            cols = [("customer", "Customer"), ("email", "Email"), ("bookings", "Bookings"),
                    ("completed_fare", "Completed fare (Rs.)")]
            summary = f"{len(rows)} customers"
        Activity.log(db, self._admin_id(), "REPORT", f"Generated '{kind}'")
        return {"title": kind, "columns": cols, "rows": rows, "summary": summary,
                "period": f"{start:%Y-%m-%d} to {(end - timedelta(days=1)):%Y-%m-%d}"}

    @requires_role("Admin")
    def export_report_csv(self, report: dict, path: str) -> None:
        """Write a report to CSV (cells that look like formulas are neutralised)."""
        def safe(v):
            if v is None:
                return ""
            s = f"{v:.2f}" if hasattr(v, "quantize") else str(v)
            return "'" + s if s[:1] in ("=", "+", "-", "@") and not s.lstrip("-").replace(".", "").isdigit() else s
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow([f"{report['title']} ({report['period']})"])
            w.writerow([h for _, h in report["columns"]])
            for row in report["rows"]:
                w.writerow([safe(row[k]) for k, _ in report["columns"]])
            w.writerow([])
            w.writerow([report["summary"]])
        Activity.log(self.db, self._admin_id(), "REPORT_EXPORT", f"Exported '{report['title']}'")

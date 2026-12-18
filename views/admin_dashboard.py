"""Admin dashboard: statistics, users, taxis, bookings, trips, payments, reports, activity."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk

from controllers.admin_controller import REPORT_TYPES
from models.booking import ALL_STATUSES
from models.taxi import Taxi
from models.trip import ALL_TRIP_STATUSES
from services import format_service as fmt
from views import theme
from views.customer_dashboard import booking_pairs
from views.shell import DashboardShell, Page, ProfilePage, TablePage, panel, stat_grid
from views.theme import C
from views.widgets import Col, DataTable, DetailDialog, Filter, Form, FormDialog, confirm, info

ACCOUNT_FILTER = Filter("account", "Account", ("Active", "Inactive"))
PAYMENT_FILTER = Filter("payment_status", "Payment", ("Pending", "Paid", "Failed"))


class OverviewPage(Page):
    def build(self):
        self.stats = stat_grid(self, [
            ("customers", "Customers", C["info"]), ("drivers", "Drivers", C["info"]),
            ("pending_drivers", "Pending approvals", C["warn"]), ("taxis", "Taxis", C["info"]),
            ("bookings", "Bookings", C["accent"]), ("active_trips", "Active trips", C["accent"]),
            ("revenue", "Total revenue (paid)", C["success"]),
            ("pending_payments", "Unpaid / pending", C["danger"])])
        self.stats.pack(fill="x")
        row = tk.Frame(self, bg=C["bg"])
        row.pack(fill="both", expand=True, pady=(16, 0))
        row.columnconfigure(0, weight=2, uniform="o")
        row.columnconfigure(1, weight=3, uniform="o")
        row.rowconfigure(0, weight=1)
        left = panel(row, "Bookings by status")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.chart = tk.Canvas(left.body, height=210, bg=C["card"], highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        right = panel(row, "Recent bookings")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.recent = DataTable(right.body, [Col("booking_id", "ID", 45), Col("customer_name", "Customer", 100),
                                             Col("pickup_location", "Pickup", 110),
                                             Col("fare", "Fare", 80, "e", fmt.money),
                                             Col("booking_status", "Status", 80)],
                                searchable=False, height=7, status_key="booking_status")
        self.recent.pack(fill="both", expand=True)

    def refresh(self):
        s = self.ctl.admin.dashboard_stats()
        c = self.stats.cards
        for key in ("customers", "drivers", "pending_drivers", "taxis", "bookings", "active_trips"):
            c[key].set(s[key])
        c["revenue"].set(fmt.money(s["revenue"]))
        c["pending_payments"].set(fmt.money(s["pending_payments"]))
        self.recent.set_rows(s["recent_bookings"])
        self.draw_chart(s["by_status"])

    def draw_chart(self, counts):
        cv = self.chart
        cv.delete("all")
        width = max(cv.winfo_width(), 340)
        height = max(cv.winfo_height(), 200)
        top = max(counts.values()) or 1
        slot = (width - 20) / len(ALL_STATUSES)
        for i, status in enumerate(ALL_STATUSES):
            n = counts.get(status, 0)
            bar = (height - 56) * n / top
            x = 10 + i * slot
            color = theme.STATUS_COLORS.get(status, C["muted"])
            cv.create_rectangle(x + 8, height - 30 - bar, x + slot - 8, height - 30, fill=color, outline="")
            cv.create_text(x + slot / 2, height - 36 - bar, text=str(n), fill=C["text"])
            cv.create_text(x + slot / 2, height - 14, text=status, fill=C["muted"], font=theme.FONT.get("small"))


# --------------------------------------------------------------------------- users
class UserAdminPage(TablePage):
    """Shared actions for customers and drivers."""
    row_key = "user_id"
    ROLE_LABEL = "user"

    def toggle_active(self):
        row = self.selected(self.ROLE_LABEL)
        if not row:
            return
        activate = not row["is_active"]
        if confirm(self, "Activate account" if activate else "Deactivate account",
                   f"{'Activate' if activate else 'Deactivate'} '{row['username']}'?", danger=not activate):
            ok, _ = self.call(self.ctl.admin.set_account_active, row["user_id"], activate)
            if ok:
                self.refresh()

    def reset_password(self):
        row = self.selected(self.ROLE_LABEL)
        if row:
            FormDialog(self, "Reset password", [dict(key="password", label="New password", kind="password")],
                       "Reset", lambda v: self.ctl.admin.reset_password(row["user_id"], v["password"]),
                       intro=f"Set a new password for '{row['username']}'.", on_done=self.refresh)

    def delete(self):
        row = self.selected(self.ROLE_LABEL)
        if row and confirm(self, "Delete account",
                           f"Permanently delete '{row['username']}'?\n(Accounts with booking history "
                           "cannot be deleted - deactivate them instead.)", danger=True):
            ok, _ = self.call(self.ctl.admin.delete_user, row["user_id"])
            if ok:
                self.refresh()


NEW_USER = [dict(key="full_name", label="Full name"), dict(key="username", label="Username"),
            dict(key="email", label="Email"), dict(key="phone", label="Phone number", hint="7 to 10 digits")]


class CustomersPage(UserAdminPage):
    ROLE_LABEL = "customer"
    columns = [Col("customer_id", "ID", 45), Col("full_name", "Name", 140), Col("username", "Username", 100),
               Col("email", "Email", 170), Col("phone_number", "Phone", 90), Col("account", "Account", 70),
               Col("bookings", "Bookings", 65, "e"), Col("created_at", "Joined", 120)]
    filters = (ACCOUNT_FILTER,)
    status_key = "account"

    def add_buttons(self):
        self.button("Add customer", self.add, "Accent.TButton")
        self.button("Edit", self.edit, "Primary.TButton")
        self.button("Activate / Deactivate", self.toggle_active)
        self.button("Reset password", self.reset_password)
        self.button("Delete", self.delete, "Danger.TButton")

    def fetch(self):
        return self.ctl.admin.manage_customers()

    def add(self):
        FormDialog(self, "Add customer", NEW_USER + [dict(key="password", label="Password", kind="password")],
                   "Add customer", lambda v: self.ctl.admin.add_customer(
                       v["full_name"], v["username"], v["email"], v["phone"], v["password"]),
                   on_done=self.refresh)

    def edit(self):
        row = self.selected("customer")
        if row:
            FormDialog(self, "Edit customer", [NEW_USER[0], NEW_USER[2], NEW_USER[3]], "Save",
                       lambda v: self.ctl.admin.update_customer(row["user_id"], v["full_name"], v["email"],
                                                                v["phone"]),
                       initial=dict(full_name=row["full_name"], email=row["email"],
                                    phone=row["phone_number"]), on_done=self.refresh)


class DriversPage(UserAdminPage):
    ROLE_LABEL = "driver"
    columns = [Col("driver_id", "ID", 45), Col("full_name", "Name", 130), Col("username", "Username", 90),
               Col("phone_number", "Phone", 85), Col("licence_number", "Licence no.", 110),
               Col("approval_status", "Approval", 80), Col("availability_status", "Availability", 90),
               Col("account", "Account", 65), Col("taxis", "Taxis", 45, "e")]
    filters = (Filter("approval_status", "Approval", ("Pending", "Approved", "Rejected")), ACCOUNT_FILTER)
    status_key = "approval_status"

    def add_buttons(self):
        self.button("Approve", lambda: self.decide("Approved"), "Success.TButton")
        self.button("Reject", lambda: self.decide("Rejected"), "Danger.TButton")
        self.button("Add driver", self.add, "Accent.TButton")
        self.button("Edit", self.edit, "Primary.TButton")
        self.button("Activate / Deactivate", self.toggle_active)
        self.button("Reset password", self.reset_password)
        self.button("Delete", self.delete, "Danger.TButton")

    def fetch(self):
        return self.ctl.admin.manage_drivers()

    def decide(self, status):
        row = self.selected("driver")
        if row and confirm(self, "Approve driver" if status == "Approved" else "Reject driver",
                           f"Mark '{row['full_name']}' (licence {row['licence_number']}) as {status}?"):
            ok, _ = self.call(self.ctl.admin.set_driver_approval, row["driver_id"], status)
            if ok:
                self.refresh()

    def add(self):
        FormDialog(self, "Add driver", NEW_USER + [dict(key="licence", label="Driving licence number",
                                                        hint="10 to 15 digits"),
                                                   dict(key="password", label="Password", kind="password")],
                   "Add driver", lambda v: self.ctl.admin.add_driver(
                       v["full_name"], v["username"], v["email"], v["phone"], v["licence"], v["password"]),
                   intro="Drivers added by an administrator are approved immediately.", on_done=self.refresh)

    def edit(self):
        row = self.selected("driver")
        if row:
            FormDialog(self, "Edit driver", [NEW_USER[0], NEW_USER[2], NEW_USER[3],
                                             dict(key="licence", label="Driving licence number")], "Save",
                       lambda v: self.ctl.admin.update_driver(row["user_id"], v["full_name"], v["email"],
                                                              v["phone"], v["licence"]),
                       initial=dict(full_name=row["full_name"], email=row["email"], phone=row["phone_number"],
                                    licence=row["licence_number"]), on_done=self.refresh)


# --------------------------------------------------------------------- taxis etc.
class TaxisPage(TablePage):
    columns = [Col("taxi_id", "ID", 45), Col("vehicle_number", "Vehicle no.", 140), Col("taxi_model", "Model", 160),
               Col("driver_name", "Driver", 160), Col("taxi_status", "Status", 80)]
    filters = (Filter("taxi_status", "Status", Taxi.STATUSES),)
    status_key = "taxi_status"
    row_key = "taxi_id"

    def add_buttons(self):
        self.button("Add taxi", self.add, "Accent.TButton")
        self.button("Edit", self.edit, "Primary.TButton")
        self.button("Delete", self.delete, "Danger.TButton")

    def fetch(self):
        return self.ctl.admin.manage_taxis()

    def _drivers(self):
        return {f"{d['full_name']} (driver #{d['driver_id']})": d["driver_id"] for d in self.ctl.admin.manage_drivers()}

    def add(self):
        drivers = self._drivers()
        FormDialog(self, "Add taxi", [dict(key="driver", label="Owner / driver", kind="combo", values=list(drivers)),
                                      dict(key="vehicle_number", label="Vehicle registration number"),
                                      dict(key="taxi_model", label="Taxi model"),
                                      dict(key="status", label="Status", kind="combo", values=Taxi.STATUSES)],
                   "Add taxi", lambda v: self.ctl.admin.add_taxi(drivers.get(v["driver"]), v["vehicle_number"],
                                                                 v["taxi_model"], v["status"] or "Active"),
                   initial=dict(status="Active"), on_done=self.refresh)

    def edit(self):
        row = self.selected("taxi")
        if row:
            FormDialog(self, "Edit taxi", [dict(key="vehicle_number", label="Vehicle registration number"),
                                           dict(key="taxi_model", label="Taxi model"),
                                           dict(key="status", label="Status", kind="combo", values=Taxi.STATUSES)],
                       "Save", lambda v: self.ctl.admin.update_taxi(row["taxi_id"], v["vehicle_number"],
                                                                    v["taxi_model"], v["status"]),
                       initial=dict(vehicle_number=row["vehicle_number"], taxi_model=row["taxi_model"],
                                    status=row["taxi_status"]), on_done=self.refresh)

    def delete(self):
        row = self.selected("taxi")
        if row and confirm(self, "Delete taxi", f"Delete taxi {row['vehicle_number']}?", danger=True):
            ok, _ = self.call(self.ctl.admin.delete_taxi, row["taxi_id"])
            if ok:
                self.refresh()


class BookingsPage(TablePage):
    columns = [Col("booking_id", "ID", 45), Col("booking_date", "Booked", 120), Col("customer_name", "Customer", 110),
               Col("pickup_location", "Pickup", 130), Col("drop_location", "Destination", 130),
               Col("distance_km", "Km", 55, "e", fmt.km), Col("fare", "Fare", 85, "e", fmt.money),
               Col("booking_status", "Status", 80), Col("driver_name", "Driver", 110),
               Col("vehicle_number", "Taxi", 90), Col("payment_status", "Payment", 70)]
    filters = (Filter("booking_status", "Status", ALL_STATUSES), PAYMENT_FILTER)
    status_key = "booking_status"
    row_key = "booking_id"

    def add_buttons(self):
        self.button("View details", self.details, "Primary.TButton")
        self.button("Cancel booking", self.cancel, "Danger.TButton")

    def fetch(self):
        return self.ctl.admin.manage_bookings()

    def on_double(self, row):
        if row:
            self.details()

    def details(self):
        row = self.selected("booking")
        if row:
            DetailDialog(self, f"Booking #{row['booking_id']}",
                         [("Customer", f"{row['customer_name']} ({fmt.text(row['customer_phone'])})")]
                         + booking_pairs(row))

    def cancel(self):
        row = self.selected("booking")
        if row and confirm(self, "Cancel booking", f"Cancel booking #{row['booking_id']}?", danger=True):
            ok, _ = self.call(self.ctl.admin.cancel_booking, row["booking_id"])
            if ok:
                self.refresh()


class TripsPage(TablePage):
    columns = [Col("trip_id", "Trip", 45), Col("booking_id", "Booking", 60), Col("customer_name", "Customer", 110),
               Col("driver_name", "Driver", 110), Col("vehicle_number", "Taxi", 90),
               Col("pickup_location", "Pickup", 120), Col("drop_location", "Destination", 120),
               Col("start_time", "Started", 120), Col("end_time", "Ended", 120), Col("trip_status", "Status", 80)]
    filters = (Filter("trip_status", "Status", ALL_TRIP_STATUSES),)
    status_key = "trip_status"
    row_key = "trip_id"

    def fetch(self):
        return self.ctl.admin.monitor_trips()


class PaymentsPage(TablePage):
    columns = [Col("payment_id", "ID", 45), Col("transaction_ref", "Reference", 190), Col("booking_id", "Booking", 60),
               Col("customer_name", "Customer", 110), Col("driver_name", "Driver", 110),
               Col("amount", "Amount", 90, "e", fmt.money), Col("payment_method", "Method", 60),
               Col("payment_status", "Status", 70), Col("payment_date", "Date", 120)]
    filters = (Filter("payment_status", "Status", ("Pending", "Paid", "Failed")),)
    status_key = "payment_status"
    row_key = "payment_id"

    def add_buttons(self):
        self.totals = ttk.Label(self.toolbar, text="", style="Sub.TLabel")
        self.button("Mark as paid", lambda: self.mark("Paid"), "Success.TButton")
        self.button("Mark as failed", lambda: self.mark("Failed"), "Danger.TButton")
        self.button("Mark as pending", lambda: self.mark("Pending"))
        self.totals.pack(side="right")

    def fetch(self):
        t = self.ctl.payment.payment_totals()
        self.totals.configure(text=f"Revenue (paid): {fmt.money(t['Paid'])}   •   "
                                   f"Pending: {fmt.money(t['Pending'])}   •   Failed: {fmt.money(t['Failed'])}")
        return self.ctl.payment.all_payments()

    def mark(self, status):
        row = self.selected("payment")
        if row and confirm(self, "Update payment",
                           f"Set payment #{row['payment_id']} ({fmt.money(row['amount'])}) to {status}?"):
            ok, _ = self.call(self.ctl.payment.update_payment_status, row["payment_id"], status)
            if ok:
                self.refresh()


class ReportsPage(Page):
    auto_refresh = False

    def build(self):
        box = panel(self, "Generate report", "Leave the dates empty to include all records. "
                                             "Dates use the format YYYY-MM-DD.")
        box.pack(fill="x")
        self.form = Form(box.body, [dict(key="report_type", label="Report", kind="combo", values=REPORT_TYPES),
                                    dict(key="date_from", label="From date"), dict(key="date_to", label="To date")],
                         columns=3, field_width=24)
        self.form.pack(fill="x")
        self.form.set_values(dict(report_type=REPORT_TYPES[0]))
        row = tk.Frame(box.body, bg=C["card"])
        row.pack(anchor="w", pady=(6, 0))
        ttk.Button(row, text="Generate report", style="Accent.TButton", command=self.generate).pack(side="left")
        ttk.Button(row, text="Export to CSV", style="Primary.TButton", command=self.export).pack(side="left", padx=8)
        self.summary = ttk.Label(self, text="", style="Sub.TLabel")
        self.summary.pack(anchor="w", pady=(12, 4))
        self.holder = tk.Frame(self, bg=C["bg"])
        self.holder.pack(fill="both", expand=True)
        self.report = None
        self.table = None

    def generate(self):
        def action(v):
            report = self.ctl.admin.generate_reports(v["report_type"], v["date_from"], v["date_to"])
            self.report = report
            if self.table is not None:
                self.table.destroy()
            cols = [Col(k, h, 160, "w" if i == 0 else "e", self._fmt) for i, (k, h) in enumerate(report["columns"])]
            self.table = DataTable(self.holder, cols, height=12, empty_text="No data for this period.")
            self.table.pack(fill="both", expand=True)
            self.table.set_rows(report["rows"])
            self.summary.configure(text=f"{report['title']}  ({report['period']})  •  {report['summary']}")
        self.form.submit(action)

    @staticmethod
    def _fmt(value):
        return fmt.text(value)

    def export(self):
        if self.report is None:
            info(self, "No report", "Generate a report first.")
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", filetypes=[("CSV file", "*.csv")],
                                            initialfile=self.report["title"].lower().replace(" ", "_") + ".csv")
        if path:
            ok, _ = self.call(self.ctl.admin.export_report_csv, self.report, path)
            if ok:
                info(self, "Report exported", f"Saved to:\n{path}")


class ActivityPage(TablePage):
    columns = [Col("created_at", "Time", 130), Col("username", "User", 110), Col("role", "Role", 80),
               Col("action", "Action", 160), Col("details", "Details", 420)]
    row_key = "log_id"

    def fetch(self):
        return self.ctl.admin.activity_log()


class AdminProfilePage(ProfilePage):
    pass


class AdminDashboard(DashboardShell):
    ROLE = "Admin"
    NAV = [("overview", "Dashboard", OverviewPage), ("customers", "Customers", CustomersPage),
           ("drivers", "Drivers", DriversPage), ("taxis", "Taxis", TaxisPage),
           ("bookings", "Bookings", BookingsPage), ("trips", "Trips", TripsPage),
           ("payments", "Payments", PaymentsPage), ("reports", "Reports", ReportsPage),
           ("activity", "System Activity", ActivityPage), ("account", "My Account", AdminProfilePage)]

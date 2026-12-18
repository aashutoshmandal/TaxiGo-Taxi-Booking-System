"""Driver dashboard: availability, taxis, booking requests, trips, earnings."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from models.taxi import Taxi
from models.trip import ALL_TRIP_STATUSES, TRIP_FLOW
from services import format_service as fmt
from views.customer_dashboard import progress_text
from views.shell import DashboardShell, Page, ProfilePage, TablePage, panel, stat_grid
from views.theme import C
from views.widgets import Col, DataTable, DetailDialog, Filter, Form, FormDialog, confirm, info

ACTION_LABEL = {"Accepted": "Mark as arrived", "Arrived": "Start trip", "Started": "Complete trip"}


def trip_pairs(t: dict) -> list[tuple[str, str]]:
    return [("Booking", f"#{t['booking_id']}"), ("Customer", t["customer_name"]),
            ("Customer phone", fmt.text(t.get("customer_phone"))),
            ("Pickup", t["pickup_location"]), ("Destination", t["drop_location"]),
            ("Distance", f"{fmt.km(t['distance_km'])} km"), ("Fare (cash)", fmt.money(t["fare"])),
            ("Taxi", f"{fmt.text(t.get('taxi_model'))} - {fmt.text(t.get('vehicle_number'))}"),
            ("Trip status", t["trip_status"]), ("Started", fmt.text(t.get("start_time"))),
            ("Ended", fmt.text(t.get("end_time"))), ("Payment", fmt.text(t.get("payment_status")))]


class OverviewPage(Page):
    def build(self):
        self.banner = ttk.Label(self, text="", style="Warn.TLabel", wraplength=900, justify="left")
        self.stats = stat_grid(self, [("availability", "Availability", C["info"]),
                                      ("total_earnings", "Total earnings (paid)", C["success"]),
                                      ("completed_trips", "Completed trips", C["accent"]),
                                      ("pending_requests", "Open requests", C["danger"])])
        self.stats.pack(fill="x")
        box = panel(self, "Availability", "Only Available, approved drivers with an active taxi "
                                          "receive booking requests.")
        box.pack(fill="x", pady=(16, 0))
        self.toggle = ttk.Button(box.body, text="", style="Accent.TButton", command=self.toggle_availability)
        self.toggle.pack(anchor="w")
        trip = panel(self, "Current trip")
        trip.pack(fill="x", pady=(16, 0))
        self.trip_text = ttk.Label(trip.body, text="", style="Card.TLabel", justify="left")
        self.trip_text.pack(anchor="w")
        ttk.Button(trip.body, text="Open current trip", style="Primary.TButton",
                   command=lambda: self.go("trip")).pack(anchor="w", pady=(10, 0))
        self._driver = None

    def refresh(self):
        d = self._driver = self.ctl.driver.get_driver()
        ok, reason = self.ctl.driver.eligibility(d)
        if ok:
            self.banner.pack_forget()
        else:
            self.banner.configure(text=reason)
            self.banner.pack(fill="x", before=self.stats, pady=(0, 12))
        e = self.ctl.driver.view_earnings()
        c = self.stats.cards
        c["availability"].set(d.availability_status)
        c["total_earnings"].set(fmt.money(e["total_earnings"]))
        c["completed_trips"].set(e["completed_trips"])
        c["pending_requests"].set(e["pending_requests"])
        self.toggle.configure(text="Go unavailable" if d.availability_status == "Available" else "Go available")
        t = self.ctl.driver.current_trip()
        self.trip_text.configure(text="No active trip." if t is None else
                                 f"Booking #{t['booking_id']}  •  {t['customer_name']}\n"
                                 f"{t['pickup_location']}  →  {t['drop_location']}  "
                                 f"({fmt.km(t['distance_km'])} km, {fmt.money(t['fare'])})\n"
                                 f"Status: {t['trip_status']}")

    def toggle_availability(self):
        d = self._driver or self.ctl.driver.get_driver()
        new = "Unavailable" if d.availability_status == "Available" else "Available"
        ok, _ = self.call(self.ctl.driver.set_availability, new)
        if ok:
            self.refresh()


class RequestsPage(TablePage):
    columns = [Col("booking_id", "ID", 50), Col("booking_date", "Requested", 120),
               Col("customer_name", "Customer", 110), Col("pickup_location", "Pickup", 170),
               Col("drop_location", "Destination", 170), Col("distance_km", "Km", 60, "e", fmt.km),
               Col("fare", "Fare", 100, "e", fmt.money)]
    row_key = "booking_id"
    table_height = 10
    empty_text = "No open booking requests right now."

    def build(self):
        self.banner = ttk.Label(self, text="", style="Warn.TLabel", wraplength=900, justify="left")
        super().build()
        self.info = ttk.Label(self, text="Select a request to see the journey details.",
                              style="Sub.TLabel", wraplength=900, justify="left")
        self.info.pack(fill="x", pady=(10, 0))

    def add_buttons(self):
        self.button("Accept request", self.accept, "Success.TButton")
        self.button("Reject request", self.reject, "Danger.TButton")

    def fetch(self):
        ok, reason = self.ctl.driver.eligibility(self.ctl.driver.get_driver())
        if ok:
            self.banner.pack_forget()
        else:
            self.banner.configure(text=reason)
            self.banner.pack(fill="x", before=self.toolbar, pady=(0, 10))
        return self.ctl.driver.incoming_requests()

    def on_select(self, row):
        if row:
            self.info.configure(text=f"Journey: {row['pickup_location']} → {row['drop_location']}  "
                                     f"•  {fmt.km(row['distance_km'])} km  •  fare {fmt.money(row['fare'])} "
                                     f"(cash)  •  customer {row['customer_name']} "
                                     "(phone shown after you accept)")

    def accept(self):
        row = self.selected("request")
        if row and confirm(self, "Accept request",
                           f"Accept booking #{row['booking_id']} ({fmt.money(row['fare'])})?"):
            ok, trip = self.call(self.ctl.driver.accept_trip, row["booking_id"])
            if ok:
                info(self, "Request accepted",
                     f"Customer: {trip['customer_name']}\nPhone: {fmt.text(trip['customer_phone'])}\n"
                     f"Pickup: {trip['pickup_location']}")
                self.go("trip")
            else:
                self.refresh()          # somebody else may have taken it

    def reject(self):
        row = self.selected("request")
        if row and confirm(self, "Reject request", f"Reject booking #{row['booking_id']}? It will no "
                                                   "longer be shown to you.", danger=True):
            ok, _ = self.call(self.ctl.driver.reject_trip, row["booking_id"])
            if ok:
                self.refresh()


class CurrentTripPage(Page):
    def build(self):
        self.box = panel(self, "Current trip")
        self.box.pack(fill="x")
        b = self.box.body
        self.progress = ttk.Label(b, text="", style="Info.TLabel")
        self.progress.pack(fill="x", pady=(4, 8))
        self.text = ttk.Label(b, text="", style="Card.TLabel", justify="left")
        self.text.pack(anchor="w")
        self.action = ttk.Button(b, text="", style="Accent.TButton", command=self.advance)
        self._trip = None

    def refresh(self):
        t = self._trip = self.ctl.driver.current_trip()
        if t is None:
            self.progress.configure(text="No active trip. Accept a booking request to start one.")
            self.text.configure(text="")
            self.action.pack_forget()
            return
        self.progress.configure(text=progress_text(t["trip_status"]))
        self.text.configure(text="\n".join(f"{k}:  {v}" for k, v in trip_pairs(t)))
        self.action.configure(text=ACTION_LABEL[t["trip_status"]])
        self.action.pack(anchor="w", pady=(14, 0))

    def advance(self):
        t = self._trip
        if t is None:
            return
        new = TRIP_FLOW[t["trip_status"]]
        if not confirm(self, "Update trip status", f"Change the trip status to '{new}'?"):
            return
        ok, done = self.call(self.ctl.driver.update_trip_status, t["trip_id"], new)
        if ok:
            if new == "Completed":
                info(self, "Trip completed",
                     f"Collect {fmt.money(done['fare'])} in cash. The payment stays 'Pending' until "
                     "the customer confirms it.")
            self.refresh()
        else:
            self.refresh()


class TripsPage(TablePage):
    columns = [Col("trip_id", "Trip", 50), Col("booking_id", "Booking", 60), Col("customer_name", "Customer", 110),
               Col("pickup_location", "Pickup", 140), Col("drop_location", "Destination", 140),
               Col("fare", "Fare", 90, "e", fmt.money), Col("start_time", "Started", 120),
               Col("end_time", "Ended", 120), Col("trip_status", "Status", 90),
               Col("payment_status", "Payment", 80)]
    filters = (Filter("trip_status", "Status", ALL_TRIP_STATUSES),)
    status_key = "trip_status"
    row_key = "trip_id"
    empty_text = "No trips yet."

    def add_buttons(self):
        self.button("View details", self.details, "Primary.TButton")

    def fetch(self):
        return self.ctl.driver.trip_history()

    def on_double(self, row):
        if row:
            self.details()

    def details(self):
        row = self.selected("trip")
        if row:
            DetailDialog(self, f"Trip #{row['trip_id']}", trip_pairs(row))


class TaxisPage(TablePage):
    columns = [Col("taxi_id", "ID", 50), Col("vehicle_number", "Vehicle registration no.", 200),
               Col("taxi_model", "Model", 200), Col("taxi_status", "Status", 100)]
    status_key = "taxi_status"
    row_key = "taxi_id"
    empty_text = "You have not added a taxi yet. Click 'Add taxi'."

    def add_buttons(self):
        self.button("Add taxi", self.add, "Accent.TButton")
        self.button("Edit", self.edit, "Primary.TButton")
        self.button("Delete", self.delete, "Danger.TButton")

    def fetch(self):
        return self.ctl.driver.list_taxis()

    def add(self):
        FormDialog(self, "Add taxi", [dict(key="vehicle_number", label="Vehicle registration number"),
                                      dict(key="taxi_model", label="Taxi model")], "Add taxi",
                   lambda v: self.ctl.driver.add_taxi(v["vehicle_number"], v["taxi_model"]),
                   on_done=self.refresh)

    def edit(self):
        row = self.selected("taxi")
        if row:
            FormDialog(self, "Edit taxi", [dict(key="vehicle_number", label="Vehicle registration number"),
                                           dict(key="taxi_model", label="Taxi model"),
                                           dict(key="status", label="Status", kind="combo", values=Taxi.STATUSES)],
                       "Save", lambda v: self.ctl.driver.update_taxi(row["taxi_id"], v["vehicle_number"],
                                                                     v["taxi_model"], v["status"]),
                       initial=dict(vehicle_number=row["vehicle_number"], taxi_model=row["taxi_model"],
                                    status=row["taxi_status"]), on_done=self.refresh)

    def delete(self):
        row = self.selected("taxi")
        if row and confirm(self, "Delete taxi", f"Delete taxi {row['vehicle_number']}?", danger=True):
            ok, _ = self.call(self.ctl.driver.delete_taxi, row["taxi_id"])
            if ok:
                self.refresh()


class EarningsPage(Page):
    def build(self):
        self.stats = stat_grid(self, [("total_earnings", "Total earnings (paid)", C["success"]),
                                      ("pending_amount", "Awaiting payment", C["accent"]),
                                      ("paid_trips", "Paid trips", C["info"])], columns=3)
        self.stats.pack(fill="x")
        box = panel(self, "Payments for your trips")
        box.pack(fill="both", expand=True, pady=(16, 0))
        self.table = DataTable(box.body, [
            Col("payment_id", "ID", 50), Col("transaction_ref", "Reference", 190),
            Col("booking_id", "Booking", 60), Col("customer_name", "Customer", 110),
            Col("amount", "Amount", 100, "e", fmt.money), Col("payment_method", "Method", 70),
            Col("payment_status", "Status", 80), Col("payment_date", "Date", 130)],
            filters=(Filter("payment_status", "Status", ("Pending", "Paid", "Failed")),),
            status_key="payment_status", row_key="payment_id", height=10, empty_text="No payments yet.")
        self.table.pack(fill="both", expand=True)

    def refresh(self):
        e = self.ctl.driver.view_earnings()
        c = self.stats.cards
        c["total_earnings"].set(fmt.money(e["total_earnings"]))
        c["pending_amount"].set(fmt.money(e["pending_amount"]))
        c["paid_trips"].set(e["paid_trips"])
        self.table.set_rows(self.ctl.driver.payments())


class DriverProfilePage(ProfilePage):
    def build_extra(self, parent):
        box = panel(parent, "Driving licence", "Your licence number is checked by the administrator "
                                               "when approving your registration.")
        box.pack(fill="x")
        row = tk.Frame(box.body, bg=C["card"])
        row.pack(fill="x")
        self.licence = Form(row, [dict(key="licence", label="Driving licence number",
                                       hint="10 to 15 digits")])
        self.licence.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Save licence", style="Accent.TButton",
                   command=self.save_licence).pack(side="left", padx=12, anchor="n", pady=(20, 0))
        self.approval = ttk.Label(box.body, text="", style="Info.TLabel")
        self.approval.pack(fill="x", pady=(6, 0))

    def after_profile(self, user):
        d = self.ctl.driver.get_driver()
        self.licence.set_values(dict(licence=d.licence_number))
        self.approval.configure(text=f"Registration status: {d.approval_status}")

    def save_licence(self):
        def action(v):
            self.ctl.driver.update_licence(v["licence"])
            info(self, "Licence saved", "Your driving licence number has been updated.")
        self.licence.submit(action)


class DriverDashboard(DashboardShell):
    ROLE = "Driver"
    NAV = [("overview", "Dashboard", OverviewPage), ("requests", "Booking Requests", RequestsPage),
           ("trip", "Current Trip", CurrentTripPage), ("trips", "Trip History", TripsPage),
           ("taxis", "My Taxis", TaxisPage), ("earnings", "Earnings & Payments", EarningsPage),
           ("profile", "Profile & Licence", DriverProfilePage)]

"""Customer dashboard: book, track, cancel, pay."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from config import CURRENCY, RATE_PER_KM
from errors import ValidationError
from models.booking import ALL_STATUSES, CUSTOMER_CANCELLABLE
from services import format_service as fmt
from views.shell import DashboardShell, Page, ProfilePage, TablePage, panel, stat_grid
from views.theme import C
from views.widgets import Col, DataTable, DetailDialog, Filter, Form, confirm, info

STEPS = ("Pending", "Accepted", "Arrived", "Started", "Completed")


def progress_text(status: str) -> str:
    if status == "Cancelled":
        return "✖ Cancelled"
    reached = STEPS.index(status) if status in STEPS else -1
    return "   →   ".join(("● " if i <= reached else "○ ") + s for i, s in enumerate(STEPS))


def booking_pairs(b: dict) -> list[tuple[str, str]]:
    pairs = [("Booking", f"#{b['booking_id']}"), ("Status", b["booking_status"]),
             ("Booked on", fmt.text(b["booking_date"])), ("Pickup", b["pickup_location"]),
             ("Destination", b["drop_location"]), ("Distance", f"{fmt.km(b['distance_km'])} km"),
             ("Fare", f"{fmt.money(b['fare'])}  ({CURRENCY} {RATE_PER_KM} per km)")]
    if b.get("driver_name"):
        pairs += [("Driver", b["driver_name"]), ("Driver phone", fmt.text(b.get("driver_phone"))),
                  ("Taxi", f"{fmt.text(b.get('taxi_model'))} - {fmt.text(b.get('vehicle_number'))}")]
    else:
        pairs.append(("Driver", "Not assigned yet"))
    if b.get("start_time"):
        pairs.append(("Trip started", fmt.text(b["start_time"])))
    if b.get("end_time"):
        pairs.append(("Trip ended", fmt.text(b["end_time"])))
    if b.get("payment_status"):
        pairs += [("Payment", f"{b['payment_status']} ({fmt.text(b.get('payment_method'))})"),
                  ("Reference", fmt.text(b.get("transaction_ref")))]
    return pairs


def pay_booking(page: Page, booking: dict) -> bool:
    """Confirm and record a cash payment.  Returns True when paid."""
    if not confirm(page, "Confirm cash payment",
                   f"Booking #{booking['booking_id']}\nAmount: {fmt.money(booking['fare'])}\n\n"
                   "Pay this amount in cash to your driver and confirm. Continue?"):
        return False
    ok, payment = page.call(page.ctl.payment.make_payment, booking["booking_id"], "Cash")
    if ok:
        info(page, "Payment recorded",
             f"Paid {fmt.money(payment['amount'])} by Cash.\nReference: {payment['transaction_ref']}")
    return ok


# ------------------------------------------------------------------------------ pages
class OverviewPage(Page):
    def build(self):
        self.stats = stat_grid(self, [("total_bookings", "Total bookings", C["info"]),
                                      ("completed_trips", "Completed trips", C["success"]),
                                      ("total_paid", "Total paid", C["accent"]),
                                      ("amount_due", "Amount due", C["danger"])])
        self.stats.pack(fill="x")
        self.current = panel(self, "Current booking")
        self.current.pack(fill="x", pady=(16, 0))
        b = self.current.body
        self.progress = ttk.Label(b, text="", style="Info.TLabel")
        self.progress.pack(fill="x", pady=(4, 8))
        self.details = ttk.Label(b, text="", style="Card.TLabel", justify="left")
        self.details.pack(anchor="w")
        self.buttons = tk.Frame(b, bg=C["card"])
        self.buttons.pack(anchor="w", pady=(12, 0))
        self.book_btn = ttk.Button(self.buttons, text="Book a taxi", style="Accent.TButton",
                                   command=lambda: self.go("book"))
        self.cancel_btn = ttk.Button(self.buttons, text="Cancel booking", style="Danger.TButton",
                                     command=self.cancel)
        self.pay_btn = ttk.Button(self.buttons, text="Go to payments", style="Primary.TButton",
                                  command=lambda: self.go("payments"))
        self._active = None

    def refresh(self):
        s = self.ctl.booking.summary()
        c = self.stats.cards
        c["total_bookings"].set(s["total_bookings"])
        c["completed_trips"].set(s["completed_trips"])
        c["total_paid"].set(fmt.money(s["total_paid"]))
        c["amount_due"].set(fmt.money(s["amount_due"]))
        self._active = self.ctl.booking.active_booking()
        for w in (self.book_btn, self.cancel_btn, self.pay_btn):
            w.pack_forget()
        if self._active is None:
            self.progress.configure(text="You have no active booking.")
            self.details.configure(text="Enter a pickup, a destination and the distance to book a taxi.")
            self.book_btn.pack(side="left")
        else:
            b = self._active
            self.progress.configure(text=progress_text(b["booking_status"]))
            self.details.configure(text="\n".join(f"{k}:  {v}" for k, v in booking_pairs(b)[3:]))
            if b["booking_status"] in CUSTOMER_CANCELLABLE:
                self.cancel_btn.pack(side="left")
        if s["unpaid_count"]:
            self.pay_btn.pack(side="left", padx=(8, 0))

    def cancel(self):
        if self._active and confirm(self, "Cancel booking",
                                    f"Cancel booking #{self._active['booking_id']}?", danger=True):
            ok, _ = self.call(self.ctl.booking.cancel_booking, self._active["booking_id"])
            if ok:
                self.refresh()


class BookPage(Page):
    auto_refresh = True

    def build(self):
        row = tk.Frame(self, bg=C["bg"])
        row.pack(fill="both", expand=True)
        row.columnconfigure(0, weight=3, uniform="b")
        row.columnconfigure(1, weight=2, uniform="b")
        left = panel(row, "Book a taxi", "Fill in the journey. The fare is calculated automatically.")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.form = Form(left.body, [
            dict(key="pickup", label="Pickup location", hint="e.g. Tribhuvan Airport"),
            dict(key="drop", label="Destination", hint="e.g. Patan Durbar Square"),
            dict(key="distance", label="Journey distance (km)", hint="e.g. 15 or 7.5")])
        self.form.pack(fill="x")
        self.form.fields["distance"].on_change(self.update_fare)
        fare_box = tk.Frame(left.body, bg=C["card"])
        fare_box.pack(fill="x", pady=(4, 8))
        ttk.Label(fare_box, text=f"FARE  ({CURRENCY} {RATE_PER_KM} per km, cannot be edited)",
                  style="CardMuted.TLabel").pack(anchor="w")
        self.fare = ttk.Label(fare_box, text=f"{CURRENCY} —", style="Fare.TLabel")
        self.fare.pack(anchor="w")
        btns = tk.Frame(left.body, bg=C["card"])
        btns.pack(anchor="w")
        ttk.Button(btns, text="Confirm booking", style="Accent.TButton", command=self.confirm_booking).pack(side="left")
        ttk.Button(btns, text="Clear", command=self.clear).pack(side="left", padx=8)

        right = panel(row, "Taxis available now")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.avail = ttk.Label(right.body, text="", style="CardMuted.TLabel")
        self.avail.pack(anchor="w", pady=(0, 6))
        self.table = DataTable(right.body, [Col("driver_name", "Driver", 120), Col("taxi_model", "Taxi", 100),
                                            Col("vehicle_number", "Vehicle no.", 100)],
                               searchable=False, height=8)
        self.table.pack(fill="both", expand=True)
        self._declined = False

    def refresh(self):
        rows = self.ctl.booking.search_taxi()
        self.table.set_rows(rows)
        self.avail.configure(text=f"{len(rows)} taxi(s) can accept your booking."
                             if rows else "No driver is available right now. You can still book; "
                             "the request stays open until a driver accepts.")

    def update_fare(self):
        try:
            fare = self.ctl.booking.preview_fare(self.form.fields["distance"].get())
            self.fare.configure(text=fmt.money(fare))
        except ValidationError:
            self.fare.configure(text=f"{CURRENCY} —")
        except Exception:                                  # noqa: BLE001 - preview only
            self.fare.configure(text=f"{CURRENCY} —")

    def clear(self):
        self.form.clear()
        self.update_fare()

    def confirm_booking(self):
        self._declined = False

        def action(v):
            fare = self.ctl.booking.preview_fare(v["distance"])        # validates the distance first
            if not confirm(self, "Confirm booking",
                           f"From:  {v['pickup']}\nTo:  {v['drop']}\nDistance:  {v['distance']} km\n"
                           f"Fare:  {fmt.money(fare)} (cash)\n\nConfirm this booking?"):
                self._declined = True
                return
            booking = self.ctl.booking.book_taxi(v["pickup"], v["drop"], v["distance"])
            info(self, "Booking confirmed", booking["confirmation"])
        if self.form.submit(action) and not self._declined:
            self.clear()
            self.go("bookings")


class AvailableTaxisPage(TablePage):
    columns = [Col("driver_name", "Driver", 200), Col("taxi_model", "Taxi model", 180),
               Col("vehicle_number", "Vehicle number", 160)]
    empty_text = "No taxis are available at the moment."

    def fetch(self):
        return self.ctl.booking.search_taxi()


class BookingsPage(TablePage):
    columns = [Col("booking_id", "ID", 50), Col("booking_date", "Booked", 120),
               Col("pickup_location", "Pickup", 150), Col("drop_location", "Destination", 150),
               Col("distance_km", "Km", 60, "e", fmt.km), Col("fare", "Fare", 90, "e", fmt.money),
               Col("booking_status", "Status", 90), Col("driver_name", "Driver", 120),
               Col("vehicle_number", "Taxi", 100), Col("payment_status", "Payment", 80)]
    filters = (Filter("booking_status", "Status", ALL_STATUSES),)
    status_key = "booking_status"
    row_key = "booking_id"
    empty_text = "You have no bookings yet."

    def add_buttons(self):
        self.button("View details", self.details, "Primary.TButton")
        self.button("Cancel booking", self.cancel, "Danger.TButton")
        self.button("Pay now", self.pay, "Accent.TButton")

    def fetch(self):
        return self.ctl.booking.view_bookings()

    def on_double(self, row):
        if row:
            self.details()

    def details(self):
        row = self.selected("booking")
        if row:
            ok, b = self.call(self.ctl.booking.view_booking, row["booking_id"])
            if ok:
                DetailDialog(self, f"Booking #{b['booking_id']}", booking_pairs(b))

    def cancel(self):
        row = self.selected("booking")
        if row and confirm(self, "Cancel booking", f"Cancel booking #{row['booking_id']}?", danger=True):
            ok, _ = self.call(self.ctl.booking.cancel_booking, row["booking_id"])
            if ok:
                info(self, "Booking cancelled", "Your booking has been cancelled.")
                self.refresh()

    def pay(self):
        row = self.selected("booking")
        if row and pay_booking(self, row):
            self.refresh()


class PaymentsPage(Page):
    def build(self):
        due = panel(self, "Payments due", "Pay your driver in cash, then confirm here.")
        due.pack(fill="x")
        self.due = DataTable(due.body, [Col("booking_id", "Booking", 70), Col("pickup_location", "Pickup", 170),
                                        Col("drop_location", "Destination", 170),
                                        Col("fare", "Amount", 100, "e", fmt.money),
                                        Col("payment_status", "Status", 90)],
                             searchable=False, height=4, status_key="payment_status",
                             row_key="booking_id", empty_text="Nothing to pay.")
        self.due.pack(fill="x")
        ttk.Button(due.body, text="Pay cash for selected trip", style="Accent.TButton",
                   command=self.pay).pack(anchor="w", pady=(10, 0))
        hist = panel(self, "Payment history")
        hist.pack(fill="both", expand=True, pady=(14, 0))
        self.history = DataTable(hist.body, [
            Col("payment_id", "ID", 50), Col("transaction_ref", "Reference", 200),
            Col("booking_id", "Booking", 70), Col("amount", "Amount", 100, "e", fmt.money),
            Col("payment_method", "Method", 80), Col("payment_status", "Status", 80),
            Col("payment_date", "Date", 130)],
            filters=(Filter("payment_status", "Status", ("Pending", "Paid", "Failed")),),
            status_key="payment_status", row_key="payment_id", height=7, empty_text="No payments yet.")
        self.history.pack(fill="both", expand=True)

    def refresh(self):
        bookings = self.ctl.booking.view_bookings()
        self.due.set_rows([b for b in bookings if b["booking_status"] == "Completed"
                           and b["payment_status"] in ("Pending", "Failed")])
        self.history.set_rows(self.ctl.payment.payment_history())

    def pay(self):
        row = self.due.selected()
        if row is None:
            info(self, "Select a trip", "Please select the trip you want to pay for.")
        elif pay_booking(self, row):
            self.refresh()


class CustomerProfilePage(ProfilePage):
    pass


class CustomerDashboard(DashboardShell):
    ROLE = "Customer"
    NAV = [("overview", "Dashboard", OverviewPage), ("book", "Book a Taxi", BookPage),
           ("taxis", "Available Taxis", AvailableTaxisPage), ("bookings", "My Bookings", BookingsPage),
           ("payments", "Payments", PaymentsPage), ("profile", "My Profile", CustomerProfilePage)]

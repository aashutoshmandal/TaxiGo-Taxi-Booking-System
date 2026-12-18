"""Dashboard shell shared by the Customer, Driver and Admin dashboards.

* ``DashboardShell``  - sidebar navigation, header with user + logout, auto-refresh.
* ``Page``            - one screen in the content area.
* ``TablePage``       - a screen made of a toolbar + searchable table.
* ``ProfilePage``     - profile + change password (used by all three roles).
"""
from __future__ import annotations

import logging
import tkinter as tk
from datetime import datetime
from tkinter import ttk
from types import SimpleNamespace

from config import APP_NAME, REFRESH_INTERVAL_MS
from controllers.admin_controller import AdminController
from controllers.auth_controller import AuthController
from controllers.booking_controller import BookingController
from controllers.driver_controller import DriverController
from controllers.payment_controller import PaymentController
from views import theme
from views.theme import C
from views.widgets import (DataTable, Form, StatCard, confirm, info, safe_call)

log = logging.getLogger(__name__)


# ------------------------------------------------------------------------------ helpers
class Panel(tk.Frame):
    """White bordered card with an optional title; put content into ``.body``."""

    def __init__(self, parent, title=None, subtitle=None):
        super().__init__(parent, bg=C["card"], highlightbackground=C["border"], highlightthickness=1)
        self.body = tk.Frame(self, bg=C["card"], padx=18, pady=14)
        self.body.pack(fill="both", expand=True)
        if title:
            ttk.Label(self.body, text=title, style="CardTitle.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(self.body, text=subtitle, style="CardMuted.TLabel", wraplength=640,
                      justify="left").pack(anchor="w", pady=(0, 6))


def panel(parent, title=None, subtitle=None) -> Panel:
    return Panel(parent, title, subtitle)


class StatGrid(tk.Frame):
    """Row(s) of StatCards.  specs = [(key, title, colour)]; read cards via ``.cards[key]``."""

    def __init__(self, parent, specs, columns=4):
        super().__init__(parent, bg=C["bg"])
        self.cards: dict[str, StatCard] = {}
        for i, (key, title, colour) in enumerate(specs):
            c = StatCard(self, title, "-", colour)
            c.grid(row=i // columns, column=i % columns, sticky="nsew",
                   padx=(0 if i % columns == 0 else 12, 0), pady=(0 if i < columns else 12, 0))
            self.cards[key] = c
        for col in range(columns):
            self.columnconfigure(col, weight=1, uniform="stat")


def stat_grid(parent, specs, columns=4) -> StatGrid:
    return StatGrid(parent, specs, columns)


# ------------------------------------------------------------------------------- pages
class Page(tk.Frame):
    """Base class of every screen.  Override ``build`` and ``refresh``."""
    auto_refresh = True

    def __init__(self, parent, shell):
        super().__init__(parent, bg=C["bg"])
        self.shell = shell
        self.ctl = shell.ctl
        self.build()

    def build(self):  # pragma: no cover - overridden
        pass

    def refresh(self):  # pragma: no cover - overridden
        pass

    def call(self, func, *args, silent=False, **kwargs):
        return safe_call(self, func, *args, silent=silent, **kwargs)

    def go(self, key):
        self.shell.show(key)


class TablePage(Page):
    """Toolbar + DataTable.  Subclasses define columns, ``fetch`` and buttons."""
    columns: list = []
    filters: tuple = ()
    status_key = None
    row_key = None
    searchable = True
    table_height = 14
    empty_text = "No records found."

    def build(self):
        self.toolbar = tk.Frame(self, bg=C["bg"])
        self.toolbar.pack(fill="x", pady=(0, 10))
        self.table = DataTable(self, self.columns, filters=self.filters, status_key=self.status_key,
                               row_key=self.row_key, height=self.table_height, searchable=self.searchable,
                               on_select=self.on_select, on_double=self.on_double,
                               empty_text=self.empty_text)
        self.table.pack(fill="both", expand=True)
        self.add_buttons()

    def add_buttons(self):
        pass

    def button(self, text, command, style="TButton"):
        ttk.Button(self.toolbar, text=text, style=style, command=command).pack(side="left", padx=(0, 8))

    def fetch(self):  # pragma: no cover - overridden
        return []

    def refresh(self):
        self.table.set_rows(self.fetch())

    def on_select(self, row):
        pass

    def on_double(self, row):
        pass

    def selected(self, what="record"):
        row = self.table.selected()
        if row is None:
            info(self, "Select a record", f"Please select a {what} in the table first.")
        return row


class ProfilePage(Page):
    """Personal details + change password for the logged-in user (any role)."""
    auto_refresh = False        # never overwrite what the user is typing

    def build(self):
        self.top = tk.Frame(self, bg=C["bg"])
        self.top.pack(fill="x")
        self.build_extra(self.top)
        row = tk.Frame(self, bg=C["bg"])
        row.pack(fill="x", pady=(14, 0))
        row.columnconfigure((0, 1), weight=1, uniform="p")

        left = panel(row, "Personal information", "Your username cannot be changed.")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.username = ttk.Label(left.body, text="", style="CardMuted.TLabel")
        self.username.pack(anchor="w", pady=(0, 6))
        self.profile = Form(left.body, [
            dict(key="full_name", label="Full name"),
            dict(key="email", label="Email"),
            dict(key="phone", label="Phone number", hint="7 to 10 digits")])
        self.profile.pack(fill="x")
        ttk.Button(left.body, text="Save changes", style="Accent.TButton",
                   command=self.save_profile).pack(anchor="e", pady=(8, 0))

        right = panel(row, "Change password", "Use at least 8 characters with a letter and a digit.")
        right.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.password = Form(right.body, [
            dict(key="current_password", label="Current password", kind="password"),
            dict(key="new_password", label="New password", kind="password"),
            dict(key="confirm", label="Confirm new password", kind="password")])
        self.password.pack(fill="x")
        ttk.Button(right.body, text="Update password", style="Primary.TButton",
                   command=self.save_password).pack(anchor="e", pady=(8, 0))

    def build_extra(self, parent):
        pass

    def refresh(self):
        user = self.ctl.auth.get_profile()
        self.username.configure(text=f"Username: {user.username}   •   Role: {user.role}")
        self.profile.set_values(dict(full_name=user.full_name, email=user.email,
                                     phone=user.phone_number))
        self.after_profile(user)

    def after_profile(self, user):
        pass

    def save_profile(self):
        def action(v):
            user = self.ctl.auth.update_profile(v["full_name"], v["email"], v["phone"])
            self.shell.set_user(user)
            info(self, "Profile updated", "Your profile has been saved.")
        self.profile.submit(action)

    def save_password(self):
        def action(v):
            self.ctl.auth.change_password(v["current_password"], v["new_password"], v["confirm"])
            self.password.clear()
            info(self, "Password changed", "Your password has been updated.")
        self.password.submit(action)


# ------------------------------------------------------------------------------- shell
class DashboardShell(tk.Frame):
    ROLE = ""
    NAV: list = []             # [(key, label, PageClass)]

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["bg"])
        self.app, self.session, self.db = app, app.session, app.db
        self.session.require(self.ROLE)                    # role-based access: refuse wrong role
        self.ctl = SimpleNamespace(
            auth=AuthController(self.db, self.session),
            booking=BookingController(self.db, self.session),
            driver=DriverController(self.db, self.session),
            payment=PaymentController(self.db, self.session),
            admin=AdminController(self.db, self.session))
        self.pages: dict[str, Page] = {}
        self.current: str | None = None
        self._timer = None
        self._buttons: dict[str, ttk.Button] = {}

        # sidebar
        side = tk.Frame(self, bg=C["navy"], width=240)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ttk.Label(side, text="TAXIGO", style="Brand.TLabel").pack(anchor="w", padx=24, pady=(26, 0))
        ttk.Label(side, text=f"{self.ROLE} portal", style="Side.TLabel").pack(anchor="w", padx=24, pady=(0, 24))
        for key, label, _cls in self.NAV:
            b = ttk.Button(side, text=label, style="Side.TButton", command=lambda k=key: self.show(k))
            b.pack(fill="x")
            self._buttons[key] = b
        self.side_user = ttk.Label(side, text="", style="Side.TLabel", wraplength=200, justify="left")
        self.side_user.pack(side="bottom", anchor="w", padx=24, pady=20)

        # main area
        main = tk.Frame(self, bg=C["bg"])
        main.pack(side="left", fill="both", expand=True)
        head = tk.Frame(main, bg=C["card"], highlightbackground=C["border"], highlightthickness=1)
        head.pack(fill="x")
        inner = tk.Frame(head, bg=C["card"], padx=24, pady=14)
        inner.pack(fill="x")
        self.title = ttk.Label(inner, text="", style="Header.TLabel")
        self.title.pack(side="left")
        ttk.Button(inner, text="Log out", style="Danger.TButton", command=self.logout).pack(side="right")
        ttk.Button(inner, text="Refresh", command=lambda: self.refresh_now()).pack(side="right", padx=8)
        self.status = ttk.Label(inner, text="", style="HeaderMuted.TLabel")
        self.status.pack(side="right", padx=12)
        self.content = tk.Frame(main, bg=C["bg"], padx=24, pady=20)
        self.content.pack(fill="both", expand=True)
        self.content.rowconfigure(0, weight=1)
        self.content.columnconfigure(0, weight=1)

        self.set_user(self.session.user)
        self.show(self.NAV[0][0])
        self._timer = self.after(REFRESH_INTERVAL_MS, self._tick)

    # -- user / navigation ----------------------------------------------------------------
    def set_user(self, user):
        self.side_user.configure(text=f"{user.full_name}\n@{user.username}")

    def show(self, key):
        if self.current:
            self.pages[self.current].grid_remove()
        if key not in self.pages:
            cls = next(c for k, _l, c in self.NAV if k == key)
            self.pages[key] = cls(self.content, self)
        self.current = key
        for k, b in self._buttons.items():
            b.configure(style="SideActive.TButton" if k == key else "Side.TButton")
        self.title.configure(text=next(l for k, l, _c in self.NAV if k == key))
        self.pages[key].grid(row=0, column=0, sticky="nsew")
        self.refresh_now()

    def refresh_now(self, silent=False):
        page = self.pages.get(self.current or "")
        if page is None:
            return
        ok, _ = safe_call(self, page.refresh, silent=silent)
        if ok:
            self.status.configure(text=f"Updated {datetime.now():%H:%M:%S}")
        else:
            self.status.configure(text="Could not refresh - retrying")

    def _tick(self):
        page = self.pages.get(self.current or "")
        if page is not None and page.auto_refresh and self.session.is_authenticated:
            self.refresh_now(silent=True)
        self._timer = self.after(REFRESH_INTERVAL_MS, self._tick)

    def logout(self):
        if confirm(self, "Log out", "Do you want to log out?"):
            self.app.logout()

    def destroy(self):
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except Exception:                              # noqa: BLE001
                pass
            self._timer = None
        super().destroy()


__all__ = ["APP_NAME", "DashboardShell", "Page", "ProfilePage", "TablePage", "panel", "stat_grid", "theme"]

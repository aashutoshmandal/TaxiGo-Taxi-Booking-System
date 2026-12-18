"""Taxi Booking System - application entry point.   Run:  python app.py"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import tkinter as tk
from tkinter import messagebox

from config import APP_NAME, LOG_DIR
from controllers.auth_controller import AuthController
from controllers.base import Session
from database import Database
from errors import AppError, DatabaseUnavailable
from views import theme
from views.admin_dashboard import AdminDashboard
from views.customer_dashboard import CustomerDashboard
from views.driver_dashboard import DriverDashboard
from views.login import LoginView
from views.register import RegisterView
from views.widgets import ACCESS_LOST

DASHBOARDS = {"Customer": CustomerDashboard, "Driver": DriverDashboard, "Admin": AdminDashboard}


def setup_logging() -> None:
    LOG_DIR.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_DIR / "app.log", maxBytes=500_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


class TaxiApp(tk.Tk):
    def __init__(self, db: Database | None = None):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1280x780")
        self.minsize(1100, 680)
        theme.apply_theme(self)
        self.db = db or Database()
        self.session = Session()
        self.view = None
        self.bind(ACCESS_LOST, lambda _e: self.after_idle(self.logout))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(50, self.start)

    # -- startup: make sure MySQL is reachable before showing anything --------------------
    def start(self):
        while True:
            try:
                self.db.connect()
                break
            except DatabaseUnavailable as exc:
                if not messagebox.askretrycancel("Database connection failed",
                                                 f"{exc}\n\nFix the problem and click Retry, or Cancel to exit.",
                                                 parent=self):
                    self.destroy()
                    return
        self.show_login()

    # -- navigation -----------------------------------------------------------------------
    def _show(self, view):
        if self.view is not None:
            self.view.destroy()
        self.view = view
        view.pack(fill="both", expand=True)

    def show_login(self):
        self.session.logout()
        self._show(LoginView(self, self))

    def show_register(self, role="Customer"):
        self._show(RegisterView(self, self, role))

    def show_dashboard(self):
        user = self.session.user
        cls = DASHBOARDS.get(user.role) if user else None
        if cls is None:                                    # unknown role: never open a dashboard
            self.show_login()
            return
        self._show(cls(self, self))

    def logout(self):
        try:
            AuthController(self.db, self.session).logout()
        except AppError:
            self.session.logout()
        self.show_login()

    def on_close(self):
        self.db.close()
        self.destroy()


def main() -> int:
    setup_logging()
    try:
        TaxiApp().mainloop()
    except Exception:                                      # noqa: BLE001
        logging.getLogger(__name__).exception("Fatal error")
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())

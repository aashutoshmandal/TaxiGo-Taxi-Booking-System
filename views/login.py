"""Login screen (split layout: brand panel + sign-in card)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from config import RATE_PER_KM
from controllers.auth_controller import AuthController
from views.theme import C, card
from views.widgets import Form


class LoginView(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=C["bg"])
        self.app = app
        left = tk.Frame(self, bg=C["navy"], width=460)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        box = tk.Frame(left, bg=C["navy"])
        box.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(box, text="TAXIGO", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(box, text="Book a ride.\nAnytime.", style="Hero.TLabel", justify="left").pack(anchor="w", pady=(10, 8))
        ttk.Label(box, text=f"Transparent fares: Rs. {RATE_PER_KM} per kilometre.\n"
                            "Pay in cash. Track your trip live.", style="HeroSub.TLabel",
                  justify="left").pack(anchor="w")

        right = tk.Frame(self, bg=C["bg"])
        right.pack(side="left", fill="both", expand=True)
        panel = card(right)
        panel.place(relx=0.5, rely=0.5, anchor="center")
        body = tk.Frame(panel, bg=C["card"], padx=40, pady=34)
        body.pack()
        ttk.Label(body, text="Welcome back", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(body, text="Sign in to your customer, driver or admin account.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(0, 14))
        self.form = Form(body, [dict(key="username", label="Username or email"),
                                dict(key="password", label="Password", kind="password")], field_width=36)
        self.form.pack(fill="x")
        self.show_pw = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="Show password", variable=self.show_pw, command=self.toggle_password).pack(anchor="w")
        ttk.Button(body, text="Sign in", style="Accent.TButton", command=self.login).pack(fill="x", pady=(14, 8))
        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="New here?", style="CardMuted.TLabel").pack(side="left")
        ttk.Button(row, text="Register as customer", style="Link.TButton",
                   command=lambda: app.show_register("Customer")).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Register as driver", style="Link.TButton",
                   command=lambda: app.show_register("Driver")).pack(side="left", padx=(8, 0))
        self.form.fields["username"].focus()
        self.bind_all("<Return>", self._enter)

    def _enter(self, _event):
        if self.winfo_exists() and self.form.winfo_ismapped():
            self.login()

    def toggle_password(self):
        self.form.fields["password"].widget.configure(show="" if self.show_pw.get() else "•")

    def login(self):
        def action(v):
            ctl = AuthController(self.app.db, self.app.session)
            ctl.login(v["username"], v["password"])
        if self.form.submit(action):
            self.unbind_all("<Return>")
            self.app.show_dashboard()

    def destroy(self):
        try:
            self.unbind_all("<Return>")
        except Exception:                                  # noqa: BLE001
            pass
        super().destroy()

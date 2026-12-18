"""Registration screen for customers and drivers."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from controllers.auth_controller import AuthController
from views.theme import C, card
from views.widgets import Form, info


class RegisterView(tk.Frame):
    def __init__(self, parent, app, role="Customer"):
        super().__init__(parent, bg=C["bg"])
        self.app = app
        self.role = tk.StringVar(value=role)
        panel = card(self)
        panel.place(relx=0.5, rely=0.5, anchor="center")
        body = tk.Frame(panel, bg=C["card"], padx=40, pady=28)
        body.pack()
        ttk.Label(body, text="Create your account", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(body, text="Driver accounts must be approved by an administrator before "
                             "they can receive bookings.", style="CardMuted.TLabel",
                  wraplength=560, justify="left").pack(anchor="w", pady=(0, 8))
        pick = tk.Frame(body, bg=C["card"])
        pick.pack(anchor="w", pady=(0, 8))
        ttk.Label(pick, text="I am a", style="Field.TLabel").pack(side="left", padx=(0, 10))
        for r in ("Customer", "Driver"):
            ttk.Radiobutton(pick, text=r, value=r, variable=self.role, command=self.rebuild).pack(side="left", padx=6)
        self.holder = tk.Frame(body, bg=C["card"])
        self.holder.pack(fill="x")
        self.form: Form | None = None
        self.rebuild()
        buttons = tk.Frame(body, bg=C["card"])
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Create account", style="Accent.TButton", command=self.submit_registration).pack(side="right")
        ttk.Button(buttons, text="Back to login", command=app.show_login).pack(side="right", padx=8)

    def rebuild(self):
        old = self.form.values() if self.form else {}
        for child in self.holder.winfo_children():
            child.destroy()
        specs = [dict(key="full_name", label="Full name"), dict(key="username", label="Username"),
                 dict(key="email", label="Email"), dict(key="phone", label="Phone number", hint="7 to 10 digits")]
        if self.role.get() == "Driver":
            specs.append(dict(key="licence", label="Driving licence number", hint="10 to 15 digits"))
        specs += [dict(key="password", label="Password", kind="password", hint="At least 8 characters, letters and digits"),
                  dict(key="confirm", label="Confirm password", kind="password")]
        self.form = Form(self.holder, specs, columns=2, field_width=30)
        self.form.pack(fill="x")
        self.form.set_values(old)

    def submit_registration(self):
        def action(v):
            ctl = AuthController(self.app.db, self.app.session)
            if self.role.get() == "Driver":
                ctl.register_driver(v["full_name"], v["username"], v["email"], v["phone"], v["licence"],
                                    v["password"], v["confirm"])
                info(self, "Registration received", "Your driver account was created.\nYou can log in now, "
                                                    "but you will receive bookings only after the administrator "
                                                    "approves your registration.")
            else:
                ctl.register_customer(v["full_name"], v["username"], v["email"], v["phone"], v["password"],
                                      v["confirm"])
                info(self, "Account created", "Your account was created. You can now log in.")
        if self.form is not None and self.form.submit(action):
            self.app.show_login()

"""Visual theme: colour palette, fonts and ttk styles (taxi-yellow accent on a navy sidebar)."""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

C = {
    "navy": "#0F172A", "navy2": "#1E293B", "navy3": "#334155",
    "accent": "#FBBF24", "accent_dark": "#F59E0B",
    "bg": "#F1F5F9", "card": "#FFFFFF", "border": "#E2E8F0", "stripe": "#F8FAFC",
    "text": "#0F172A", "muted": "#64748B", "faint": "#94A3B8",
    "success": "#15803D", "success_bg": "#DCFCE7", "danger": "#B91C1C", "danger_bg": "#FEE2E2",
    "info": "#1D4ED8", "info_bg": "#DBEAFE", "warn": "#B45309", "warn_bg": "#FEF3C7",
}

# Text colour used for the status column of tables.
STATUS_COLORS = {
    "Pending": C["warn"], "Accepted": C["info"], "Arrived": C["info"], "Started": C["info"],
    "Completed": C["success"], "Paid": C["success"], "Approved": C["success"], "Available": C["success"],
    "Active": C["success"], "Cancelled": C["danger"], "Failed": C["danger"], "Rejected": C["danger"],
    "Deactivated": C["danger"], "Unavailable": C["muted"], "Maintenance": C["warn"],
}

FONT = {}


def _family(root):
    available = set(tkfont.families(root))
    for name in ("Segoe UI", "SF Pro Text", "Helvetica Neue", "Ubuntu", "Cantarell", "DejaVu Sans", "Arial"):
        if name in available:
            return name
    return "Helvetica"


def apply_theme(root):
    family = _family(root)
    FONT.update(base=(family, 10), small=(family, 9), bold=(family, 10, "bold"), label=(family, 9, "bold"),
                heading=(family, 13, "bold"), title=(family, 20, "bold"), hero=(family, 28, "bold"),
                stat=(family, 22, "bold"), brand=(family, 17, "bold"), fare=(family, 26, "bold"))
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont"):
        tkfont.nametofont(name).configure(family=family, size=10)
    root.configure(bg=C["bg"])

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", font=FONT["base"], background=C["bg"], foreground=C["text"])
    s.configure("TFrame", background=C["bg"])

    # -- labels --------------------------------------------------------------------------------------------
    s.configure("TLabel", background=C["bg"], foreground=C["text"])
    s.configure("Title.TLabel", font=FONT["title"])
    s.configure("Sub.TLabel", foreground=C["muted"])
    s.configure("Card.TLabel", background=C["card"])
    s.configure("CardTitle.TLabel", background=C["card"], font=FONT["heading"])
    s.configure("CardMuted.TLabel", background=C["card"], foreground=C["muted"], font=FONT["small"])
    s.configure("Field.TLabel", background=C["card"], foreground=C["text"], font=FONT["label"])
    s.configure("FieldError.TLabel", background=C["card"], foreground=C["danger"], font=FONT["small"])
    s.configure("Banner.TLabel", background=C["danger_bg"], foreground=C["danger"], padding=(10, 8))
    s.configure("Info.TLabel", background=C["info_bg"], foreground=C["info"], padding=(10, 8))
    s.configure("Warn.TLabel", background=C["warn_bg"], foreground=C["warn"], padding=(10, 8))
    s.configure("Ok.TLabel", background=C["success_bg"], foreground=C["success"], padding=(10, 8))
    s.configure("Fare.TLabel", background=C["card"], foreground=C["text"], font=FONT["fare"])
    s.configure("Stat.TLabel", background=C["card"], font=FONT["stat"])
    s.configure("Brand.TLabel", background=C["navy"], foreground=C["accent"], font=FONT["brand"])
    s.configure("Side.TLabel", background=C["navy"], foreground="#94A3B8", font=FONT["small"])
    s.configure("Hero.TLabel", background=C["navy"], foreground="white", font=FONT["hero"])
    s.configure("HeroSub.TLabel", background=C["navy"], foreground="#CBD5E1", font=(FONT["base"][0], 11))
    s.configure("Header.TLabel", background=C["card"], font=FONT["heading"])
    s.configure("HeaderMuted.TLabel", background=C["card"], foreground=C["muted"])

    # -- inputs ----------------------------------------------------------------------------------------------
    for name, border in (("TEntry", C["border"]), ("Error.TEntry", C["danger"])):
        s.configure(name, padding=7, fieldbackground="white" if name == "TEntry" else "#FEF2F2",
                    bordercolor=border if name != "TEntry" else "#CBD5E1", lightcolor="white", darkcolor="white")
    s.map("TEntry", bordercolor=[("focus", C["accent_dark"])], lightcolor=[("focus", C["accent_dark"])])
    s.map("Error.TEntry", bordercolor=[("focus", C["danger"])])
    s.configure("TCombobox", padding=7, fieldbackground="white", arrowsize=14, bordercolor="#CBD5E1")
    s.map("TCombobox", fieldbackground=[("readonly", "white")], bordercolor=[("focus", C["accent_dark"])])
    s.configure("TCheckbutton", background=C["card"])
    s.configure("TRadiobutton", background=C["card"])
    root.option_add("*TCombobox*Listbox.font", FONT["base"])

    # -- buttons -----------------------------------------------------------------------------------------------
    def button(name, bg, fg, hover, **extra):
        options = dict(background=bg, foreground=fg, borderwidth=0, focusthickness=0, focuscolor=bg,
                       padding=(16, 9), font=FONT["bold"], relief="flat")
        options.update(extra)            # caller's values (e.g. Side buttons' padding) override defaults
        s.configure(name, **options)
        s.map(name, background=[("disabled", "#E2E8F0"), ("pressed", hover), ("active", hover)],
              foreground=[("disabled", "#94A3B8")])
    button("TButton", "#E2E8F0", C["text"], "#CBD5E1")
    button("Accent.TButton", C["accent"], C["navy"], C["accent_dark"])
    button("Primary.TButton", C["navy"], "white", C["navy3"])
    button("Success.TButton", "#16A34A", "white", "#15803D")
    button("Danger.TButton", "#DC2626", "white", "#B91C1C")
    button("Side.TButton", C["navy"], "#CBD5E1", C["navy2"], anchor="w", padding=(22, 12))
    button("SideActive.TButton", C["navy2"], C["accent"], C["navy2"], anchor="w", padding=(22, 12))
    button("Link.TButton", C["card"], C["info"], C["card"], padding=(4, 2))
    s.configure("Link.TButton", font=FONT["base"])

    # -- tables --------------------------------------------------------------------------------------------------
    s.configure("Treeview", background=C["card"], fieldbackground=C["card"], foreground=C["text"],
                rowheight=32, borderwidth=0, font=FONT["base"])
    s.configure("Treeview.Heading", background=C["navy"], foreground="white", font=FONT["bold"], relief="flat",
                padding=(10, 8))
    s.map("Treeview.Heading", background=[("active", C["navy3"])])
    s.map("Treeview", background=[("selected", "#FDE68A")], foreground=[("selected", C["text"])])
    s.configure("Vertical.TScrollbar", background="#CBD5E1", troughcolor=C["bg"], borderwidth=0, arrowsize=12)
    s.configure("Horizontal.TScrollbar", background="#CBD5E1", troughcolor=C["bg"], borderwidth=0, arrowsize=12)
    return s


def card(parent, **kwargs):
    """A white panel with a thin border."""
    return tk.Frame(parent, bg=C["card"], highlightbackground=C["border"], highlightthickness=1, **kwargs)

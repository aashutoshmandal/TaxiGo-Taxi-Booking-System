"""Reusable UI building blocks: forms, tables, stat cards, dialogs and error handling."""
import logging
import tkinter as tk
from collections import namedtuple
from datetime import datetime
from tkinter import messagebox, ttk

from errors import AppError, NotLoggedIn, PermissionDenied, ValidationError
from services import format_service as fmt
from views import theme
from views.theme import C, card

log = logging.getLogger(__name__)

Col = namedtuple("Col", "key heading width anchor fmt", defaults=(110, "w", None))
Filter = namedtuple("Filter", "key label values kind width", defaults=("combo", 14))
ACCESS_LOST = "<<AccessLost>>"


# ------------------------------------------------------------------------------------------ error handling
def safe_call(owner, func, *args, silent=False, **kwargs):
    """Run a controller call; show friendly dialogs for expected errors. Returns (ok, result)."""
    try:
        return True, func(*args, **kwargs)
    except (PermissionDenied, NotLoggedIn) as exc:
        if not silent:
            messagebox.showwarning(exc.title, str(exc), parent=owner)
        owner.nametowidget(".").event_generate(ACCESS_LOST)      # app returns to the login screen
    except AppError as exc:
        if not silent:
            messagebox.showerror(exc.title, str(exc), parent=owner)
        else:
            log.warning("Background refresh failed: %s", exc)
    except Exception:                                                # genuine bug: log it, keep the app alive
        log.exception("Unexpected error")
        if not silent:
            messagebox.showerror("Unexpected error",
                                 "Something went wrong. The details were written to logs/app.log.", parent=owner)
    return False, None


def info(owner, title, message):
    messagebox.showinfo(title, message, parent=owner)


def confirm(owner, title, message, danger=False):
    return messagebox.askyesno(title, message, parent=owner, icon="warning" if danger else "question")


# --------------------------------------------------------------------------------------------------- forms
class FormField(tk.Frame):
    """Label + input + inline error message."""

    def __init__(self, parent, key, label, kind="entry", values=None, hint=None, width=34):
        super().__init__(parent, bg=C["card"])
        self.key, self.kind = key, kind
        self.var = tk.StringVar()
        ttk.Label(self, text=label, style="Field.TLabel").pack(anchor="w")
        if kind == "combo":
            self.widget = ttk.Combobox(self, textvariable=self.var, values=list(values or []), state="readonly",
                                       width=width)
        else:
            self.widget = ttk.Entry(self, textvariable=self.var, width=width, show="•" if kind == "password" else "")
        self.widget.pack(fill="x", pady=(3, 0))
        if hint:
            ttk.Label(self, text=hint, style="CardMuted.TLabel").pack(anchor="w")
        self.error = ttk.Label(self, text="", style="FieldError.TLabel", wraplength=340, justify="left")
        self.error.pack(anchor="w")

    def get(self):
        return self.var.get().strip()

    def set(self, value):
        self.var.set("" if value is None else str(value))

    def set_values(self, values):
        self.widget.configure(values=list(values))

    def set_error(self, message):
        self.error.configure(text=message)
        if self.kind != "combo":
            self.widget.configure(style="Error.TEntry")

    def clear_error(self):
        self.error.configure(text="")
        if self.kind != "combo":
            self.widget.configure(style="TEntry")

    def focus(self):
        self.widget.focus_set()

    def on_change(self, callback):
        self.widget.bind("<KeyRelease>", lambda _e: callback())
        self.widget.bind("<<ComboboxSelected>>", lambda _e: callback())


class Form(tk.Frame):
    """A group of FormFields built from specs: dicts with key, label and optional kind/values/hint."""

    def __init__(self, parent, specs, columns=1, field_width=34):
        super().__init__(parent, bg=C["card"])
        self.fields = {}
        self.banner = ttk.Label(self, text="", style="Banner.TLabel", wraplength=520, justify="left")
        for index, spec in enumerate(specs):
            spec = dict(spec)
            key = spec.pop("key")
            label = spec.pop("label")
            field = FormField(self, key, label, width=field_width, **spec)
            field.grid(row=index // columns + 1, column=index % columns, sticky="ew",
                       padx=(0, 16 if columns > 1 else 0), pady=(0, 4))
            self.fields[key] = field
        for col in range(columns):
            self.columnconfigure(col, weight=1)

    def values(self):
        return {key: field.get() for key, field in self.fields.items()}

    def set_values(self, data):
        for key, value in data.items():
            if key in self.fields:
                self.fields[key].set(value)

    def clear_errors(self):
        self.banner.grid_remove()
        for field in self.fields.values():
            field.clear_error()

    def clear(self):
        self.clear_errors()
        for field in self.fields.values():
            field.set("")

    def _banner(self, message):
        self.banner.configure(text=message)
        self.banner.grid(row=0, column=0, columnspan=max(1, self.grid_size()[0]), sticky="ew", pady=(0, 8))

    def show_error(self, exc):
        """Put each message next to its field; anything without a field goes in the banner."""
        self.clear_errors()
        if isinstance(exc, ValidationError):
            loose, first = [], None
            for key, message in exc.errors.items():
                field = self.fields.get(key)
                if field is not None:
                    field.set_error(message)
                    first = first or field
                elif message:
                    loose.append(message)
            if first is not None:
                first.focus()
            if loose:
                self._banner("\n".join(loose))
        else:
            self._banner(str(exc))

    def submit(self, action):
        """Run ``action(values)``; show errors inline. Returns True on success."""
        self.clear_errors()
        try:
            action(self.values())
            return True
        except (PermissionDenied, NotLoggedIn) as exc:
            messagebox.showwarning(exc.title, str(exc), parent=self)
            self.nametowidget(".").event_generate(ACCESS_LOST)
        except AppError as exc:
            self.show_error(exc)
        except Exception:
            log.exception("Unexpected error while submitting a form")
            self._banner("Something went wrong. The details were written to logs/app.log.")
        return False


# ----------------------------------------------------------------------------------------------- dialogs
class FormDialog(tk.Toplevel):
    def __init__(self, parent, title, specs, submit_text, on_submit, initial=None, intro=None, on_done=None):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=C["card"])
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self._on_submit, self._on_done = on_submit, on_done
        body = tk.Frame(self, bg=C["card"], padx=26, pady=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, style="CardTitle.TLabel").pack(anchor="w")
        if intro:
            ttk.Label(body, text=intro, style="CardMuted.TLabel", wraplength=420, justify="left").pack(anchor="w")
        tk.Frame(body, bg=C["card"], height=10).pack()
        self.form = Form(body, specs)
        self.form.pack(fill="x")
        if initial:
            self.form.set_values(initial)
        buttons = tk.Frame(body, bg=C["card"])
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text=submit_text, style="Accent.TButton", command=self._submit).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda _e: self._submit())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        top = parent.winfo_toplevel()
        x = top.winfo_rootx() + (top.winfo_width() - self.winfo_reqwidth()) // 2
        y = top.winfo_rooty() + (top.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.wait_visibility()
        self.grab_set()
        first = next(iter(self.form.fields.values()), None)
        if first is not None:
            first.focus()

    def _submit(self):
        if self.form.submit(self._on_submit):
            self.destroy()
            if self._on_done:
                self._on_done()


class DetailDialog(tk.Toplevel):
    def __init__(self, parent, title, pairs):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=C["card"])
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        body = tk.Frame(self, bg=C["card"], padx=26, pady=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, style="CardTitle.TLabel").grid(row=0, column=0, columnspan=2, sticky="w",
                                                                    pady=(0, 10))
        for row, (label, value) in enumerate(pairs, start=1):
            ttk.Label(body, text=label, style="CardMuted.TLabel").grid(row=row, column=0, sticky="nw", padx=(0, 18),
                                                                       pady=3)
            ttk.Label(body, text=str(value), style="Card.TLabel", wraplength=380, justify="left").grid(
                row=row, column=1, sticky="w", pady=3)
        ttk.Button(body, text="Close", style="Accent.TButton", command=self.destroy).grid(
            row=len(pairs) + 1, column=0, columnspan=2, sticky="e", pady=(16, 0))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()
        self.grab_set()


# -------------------------------------------------------------------------------------------- stat cards
class StatCard(tk.Frame):
    def __init__(self, parent, title, value="-", color=None):
        super().__init__(parent, bg=C["card"], highlightbackground=C["border"], highlightthickness=1)
        tk.Frame(self, bg=color or C["accent"], width=5).pack(side="left", fill="y")
        inner = tk.Frame(self, bg=C["card"], padx=16, pady=14)
        inner.pack(side="left", fill="both", expand=True)
        ttk.Label(inner, text=title.upper(), style="CardMuted.TLabel").pack(anchor="w")
        self.value = ttk.Label(inner, text=str(value), style="Stat.TLabel")
        self.value.pack(anchor="w", pady=(4, 0))

    def set(self, value):
        self.value.configure(text=str(value))


# --------------------------------------------------------------------------------------------------- tables
class DataTable(tk.Frame):
    """Treeview with search, filters, sortable columns and status colouring.

    * ``loader(search, filters) -> rows`` : the query runs in MySQL (server-side search / filter).
    * without a loader, call ``set_rows(rows)`` and the search / filters work on the loaded rows.
    """

    def __init__(self, parent, columns, loader=None, filters=(), searchable=True, on_select=None, on_double=None,
                 height=10, status_key=None, row_key=None, on_error=None, empty_text="No records found."):
        super().__init__(parent, bg=C["card"], highlightbackground=C["border"], highlightthickness=1)
        self.columns, self.loader, self.filters = list(columns), loader, list(filters)
        self.on_select, self.status_key, self.row_key = on_select, status_key, row_key
        self.on_error, self.empty_text = on_error, empty_text
        self._all, self._rows, self._sort = [], [], (None, False)

        bar = tk.Frame(self, bg=C["card"], padx=12, pady=10)
        bar.pack(fill="x")
        self.search_var = tk.StringVar()
        self._filter_vars = {}
        if searchable:
            entry = ttk.Entry(bar, textvariable=self.search_var, width=28)
            entry.pack(side="left")
            entry.bind("<Return>", lambda _e: self.apply())
            ttk.Button(bar, text="Search", style="Primary.TButton", command=self.apply).pack(side="left", padx=(6, 0))
            ttk.Button(bar, text="Clear", command=self.clear_filters).pack(side="left", padx=(6, 12))
        for spec in self.filters:
            ttk.Label(bar, text=spec.label, style="CardMuted.TLabel").pack(side="left", padx=(8, 4))
            var = tk.StringVar(value="All" if spec.kind == "combo" else "")
            self._filter_vars[spec.key] = var
            if spec.kind == "combo":
                box = ttk.Combobox(bar, textvariable=var, values=["All"] + list(spec.values), state="readonly",
                                   width=spec.width)
                box.pack(side="left")
                box.bind("<<ComboboxSelected>>", lambda _e: self.apply())
            else:
                entry = ttk.Entry(bar, textvariable=var, width=spec.width)
                entry.pack(side="left")
                entry.bind("<Return>", lambda _e: self.apply())
        self.count = ttk.Label(bar, text="", style="CardMuted.TLabel")
        self.count.pack(side="right")

        holder = tk.Frame(self, bg=C["card"])
        holder.pack(fill="both", expand=True)
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(holder, columns=[c.key for c in self.columns], show="headings", height=height,
                                 selectmode="browse")
        vsb = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(holder, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        for col in self.columns:
            self.tree.heading(col.key, text=col.heading, command=lambda k=col.key: self._sort_by(k))
            self.tree.column(col.key, width=col.width, minwidth=60, anchor=col.anchor, stretch=True)
        self.tree.tag_configure("odd", background=C["stripe"])
        for status, color in theme.STATUS_COLORS.items():
            self.tree.tag_configure(f"s_{status}", foreground=color)
        self.empty = ttk.Label(self, text=empty_text, style="CardMuted.TLabel", padding=18)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._selected_changed())
        if on_double:
            self.tree.bind("<Double-1>", lambda _e: on_double(self.selected()))

    # -- data ---------------------------------------------------------------------------------------------
    def filter_values(self):
        out = {}
        for spec in self.filters:
            value = self._filter_vars[spec.key].get().strip()
            out[spec.key] = "" if value == "All" else value
        return out

    def set_rows(self, rows):
        self._all = list(rows)
        self._apply_local()

    def apply(self):
        if self.loader:
            self.reload()
        else:
            self._apply_local()

    def reload(self, silent=False):
        """Re-run the loader (server-side search/filter) and keep the selected record selected."""
        if not self.loader:
            return
        try:
            rows = self.loader(self.search_var.get().strip(), self.filter_values())
        except Exception as exc:                  # noqa: BLE001 - handed to the page's error handler
            if self.on_error:
                self.on_error(exc, silent)
            return
        self._show(rows, keep=self.selected())

    def clear_filters(self):
        self.search_var.set("")
        for spec in self.filters:
            self._filter_vars[spec.key].set("All" if spec.kind == "combo" else "")
        self.apply()

    def _apply_local(self):
        term = self.search_var.get().strip().lower()
        wanted = self.filter_values()
        rows = []
        for row in self._all:
            if any(v and str(row.get(k)) != v for k, v in wanted.items()):
                continue
            if term and not any(term in self._cell(col, row).lower() for col in self.columns):
                continue
            rows.append(row)
        self._show(rows, keep=self.selected())

    def _cell(self, col, row):
        value = row.get(col.key)
        return col.fmt(value) if col.fmt else fmt.text(value)

    def _show(self, rows, keep=None):
        self._rows = list(rows)
        key, desc = self._sort
        if key:
            self._rows.sort(key=lambda r: self._sort_value(r.get(key)), reverse=desc)
        self.tree.delete(*self.tree.get_children())
        restore = None
        for index, row in enumerate(self._rows):
            tags = ["odd"] if index % 2 else []
            if self.status_key and f"s_{row.get(self.status_key)}" in {f"s_{s}" for s in theme.STATUS_COLORS}:
                tags.append(f"s_{row.get(self.status_key)}")
            self.tree.insert("", "end", iid=str(index), values=[self._cell(c, row) for c in self.columns],
                             tags=tuple(tags))
            if keep is not None and self.row_key and row.get(self.row_key) == keep.get(self.row_key):
                restore = str(index)
        if restore is not None:
            self.tree.selection_set(restore)
            self.tree.see(restore)
        n = len(self._rows)
        self.count.configure(text=f"{n} record{'s' if n != 1 else ''}")
        if n:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x")
        self._selected_changed()

    @staticmethod
    def _sort_value(value):
        if value is None:
            return (0, 0, "")
        if isinstance(value, (int, float)) or hasattr(value, "is_finite"):
            return (1, float(value), "")
        if isinstance(value, datetime):
            return (1, value.timestamp(), "")
        return (2, 0, str(value).lower())

    def _sort_by(self, key):
        current, desc = self._sort
        self._sort = (key, not desc if current == key else False)
        self._show(self._rows, keep=self.selected())

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        index = int(sel[0])
        return self._rows[index] if index < len(self._rows) else None

    def _selected_changed(self):
        if self.on_select:
            self.on_select(self.selected())

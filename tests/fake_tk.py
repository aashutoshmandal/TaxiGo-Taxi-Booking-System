"""A minimal fake of tkinter / ttk / messagebox so the *view code* can run headless.

It does not draw anything.  It lets the tests construct every dashboard, call
``refresh()`` on every page (real controllers, real database), fill forms and
press the same handlers the buttons call.  It cannot judge how the UI looks -
that still has to be checked by running ``python app.py`` on a desktop.
"""
from __future__ import annotations

import sys
import types

EVENTS: list[str] = []
DIALOGS: list[tuple[str, str, str]] = []        # (kind, title, message)
ANSWERS = {"yes": True}


class Var:
    def __init__(self, master=None, value=""):
        self._v = value

    def get(self):
        return self._v

    def set(self, v):
        self._v = v

    def trace_add(self, *a, **k):
        pass


class Widget:
    def __init__(self, master=None, **kw):
        self.master = master
        self.kw = dict(kw)
        self._sel: tuple = ()
        self.destroyed = False
        self._bindings: dict = {}

    # configuration -------------------------------------------------
    def configure(self, cnf=None, **kw):
        self.kw.update(cnf or {})
        self.kw.update(kw)

    config = configure

    def cget(self, key):
        return self.kw.get(key)

    def __getitem__(self, key):
        return self.kw.get(key)

    def __setitem__(self, key, value):
        self.kw[key] = value

    # introspection helpers -----------------------------------------
    def winfo_children(self):
        return []

    def winfo_exists(self):
        return not self.destroyed

    def winfo_ismapped(self):
        return True

    def winfo_width(self):
        return 800

    def winfo_height(self):
        return 300

    def winfo_reqwidth(self):
        return 400

    def winfo_reqheight(self):
        return 300

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0

    def winfo_toplevel(self):
        return self

    def nametowidget(self, name):
        return _Root()

    def grid_size(self):
        return (2, 2)

    def after(self, ms, func=None, *args):
        return "after#1"

    def bind(self, seq, func=None, add=None):
        self._bindings[seq] = func

    def event_generate(self, seq, **kw):
        EVENTS.append(seq)

    def destroy(self):
        self.destroyed = True

    # treeview ---------------------------------------------------------
    def selection(self):
        return self._sel

    def selection_set(self, item):
        self._sel = (item,)

    def get_children(self, *a):
        return ()

    # everything else (pack, grid, place, columnconfigure, ...) is a no-op
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


class _Root(Widget):
    pass


class Style:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


class Font:
    def __init__(self, *a, **k):
        pass

    def configure(self, **k):
        pass


def install():
    """Put the fake modules into ``sys.modules``; return a function that undoes it."""
    saved = {n: sys.modules.get(n) for n in ("tkinter", "tkinter.ttk", "tkinter.messagebox",
                                              "tkinter.font", "tkinter.filedialog")}
    tk = types.ModuleType("tkinter")
    ttk = types.ModuleType("tkinter.ttk")
    mb = types.ModuleType("tkinter.messagebox")
    font = types.ModuleType("tkinter.font")
    fd = types.ModuleType("tkinter.filedialog")

    for name in ("Tk", "Frame", "Toplevel", "Canvas", "Label"):
        setattr(tk, name, type(name, (Widget,), {}))
    for name in ("Frame", "Label", "Button", "Entry", "Combobox", "Checkbutton", "Radiobutton",
                 "Treeview", "Scrollbar", "Separator"):
        setattr(ttk, name, type(name, (Widget,), {}))
    ttk.Style = Style
    tk.StringVar = tk.BooleanVar = tk.IntVar = Var
    tk.TkVersion = 8.6

    def _record(kind):
        def show(title=None, message=None, **kw):
            DIALOGS.append((kind, str(title), str(message)))
            return "ok"
        return show

    mb.showinfo, mb.showwarning, mb.showerror = _record("info"), _record("warning"), _record("error")

    def _ask(kind):
        def ask(title=None, message=None, **kw):
            DIALOGS.append((kind, str(title), str(message)))
            return ANSWERS["yes"]
        return ask

    mb.askyesno, mb.askretrycancel = _ask("ask"), _ask("retry")
    font.families = lambda root=None: ["Arial"]
    font.nametofont = lambda name: Font()
    fd.asksaveasfilename = lambda **kw: ""
    tk.ttk, tk.messagebox, tk.font, tk.filedialog = ttk, mb, font, fd
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.messagebox": mb,
                        "tkinter.font": font, "tkinter.filedialog": fd})

    def undo():
        for n, m in saved.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
        for n in [m for m in sys.modules if m == "app" or m == "views" or m.startswith("views.")]:
            del sys.modules[n]
    return undo


def reset():
    EVENTS.clear()
    DIALOGS.clear()
    ANSWERS["yes"] = True


def errors():
    return [d for d in DIALOGS if d[0] in ("error", "warning")]

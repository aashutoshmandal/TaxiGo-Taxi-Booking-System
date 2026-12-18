"""Headless run of the real view code (see tests/fake_tk.py for what this can and cannot prove)."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from controllers.auth_controller import AuthController
from controllers.base import Session
from errors import PermissionDenied
from tests import fake_tk
from tests.conftest import PASSWORD, make_driver


@pytest.fixture(scope="module")
def gui():
    undo = fake_tk.install()
    import app as app_module
    from views import admin_dashboard, customer_dashboard, driver_dashboard, login, register, widgets
    yield SimpleNamespace(app=app_module, admin=admin_dashboard, customer=customer_dashboard,
                          driver=driver_dashboard, login=login, register=register, widgets=widgets)
    undo()


@pytest.fixture(autouse=True)
def clean_dialogs():
    fake_tk.reset()


class FakeApp:
    def __init__(self, db):
        self.db, self.session = db, Session()
        self.went = []

    def logout(self):
        self.went.append("logout")

    def show_login(self):
        self.went.append("login")

    def show_register(self, role="Customer"):
        self.went.append("register:" + role)

    def show_dashboard(self):
        self.went.append("dashboard")


def open_dash(gui_cls, app, username):
    AuthController(app.db, app.session).login(username, PASSWORD)
    return gui_cls(None, app)


def pick(table, **match):
    """Select the row of a DataTable that matches ``match`` (like a mouse click)."""
    for i, row in enumerate(table._rows):
        if all(row.get(k) == v for k, v in match.items()):
            table.tree.selection_set(str(i))
            return row
    raise AssertionError(f"no row {match} in {[r for r in table._rows]}")


def visit_all_pages(dash):
    for key, _label, _cls in dash.NAV:
        dash.show(key)
    assert fake_tk.errors() == [], fake_tk.errors()


# ------------------------------------------------------------------ every page opens

def test_every_customer_page_loads(gui, world):
    app = FakeApp(world.db)
    dash = open_dash(gui.customer.CustomerDashboard, app, "asha")
    visit_all_pages(dash)
    assert dash.pages["taxis"].table._rows[0]["driver_name"] == "Ram Thapa"


def test_every_driver_page_loads(gui, world):
    app = FakeApp(world.db)
    visit_all_pages(open_dash(gui.driver.DriverDashboard, app, "ram"))


def test_every_admin_page_loads_with_data(gui, world):
    world.customer.booking.book_taxi("Thamel", "Boudha", "12")
    app = FakeApp(world.db)
    dash = open_dash(gui.admin.AdminDashboard, app, "admin")
    visit_all_pages(dash)
    assert dash.pages["overview"].stats.cards["bookings"].value.kw["text"] == "1"
    assert len(dash.pages["bookings"].table._rows) == 1
    assert len(dash.pages["customers"].table._rows) == 1
    assert len(dash.pages["drivers"].table._rows) == 1


def test_wrong_role_cannot_open_a_dashboard(gui, world):
    app = FakeApp(world.db)
    AuthController(world.db, app.session).login("asha", PASSWORD)
    with pytest.raises(PermissionDenied):
        gui.admin.AdminDashboard(None, app)
    with pytest.raises(PermissionDenied):
        gui.driver.DriverDashboard(None, app)
    app2 = FakeApp(world.db)
    with pytest.raises(Exception):                       # nobody logged in
        gui.customer.CustomerDashboard(None, app2)


def test_app_routes_each_role_to_its_own_dashboard(gui):
    d = gui.app.DASHBOARDS
    assert d["Customer"] is gui.customer.CustomerDashboard
    assert d["Driver"] is gui.driver.DriverDashboard
    assert d["Admin"] is gui.admin.AdminDashboard


# ----------------------------------------------------------- login & registration

def test_login_view_success_and_failure(gui, world):
    app = FakeApp(world.db)
    view = gui.login.LoginView(None, app)
    view.form.fields["username"].set("asha")
    view.form.fields["password"].set("wrong-pass1")
    view.login()
    assert "Invalid username or password" in view.form.banner.kw["text"] and app.went == []
    view.form.fields["password"].set(PASSWORD)
    view.login()
    assert app.went == ["dashboard"] and app.session.user.role == "Customer"


def test_login_view_inline_validation(gui, world):
    view = gui.login.LoginView(None, FakeApp(world.db))
    view.login()
    assert view.form.fields["username"].error.kw["text"] and view.form.fields["password"].error.kw["text"]


def test_register_view_customer_and_driver_with_inline_errors(gui, db):
    app = FakeApp(db)
    view = gui.register.RegisterView(None, app, "Customer")
    for k, v in dict(full_name="New Person", username="newp", email="bad", phone="12",
                     password="Passw0rd!", confirm="Passw0rd!").items():
        view.form.fields[k].set(v)
    view.submit_registration()
    assert view.form.fields["email"].error.kw["text"] and view.form.fields["phone"].error.kw["text"]
    view.form.fields["email"].set("new@x.com")
    view.form.fields["phone"].set("9812345678")
    view.submit_registration()
    assert app.went == ["login"]

    view.role.set("Driver")
    view.rebuild()
    assert "licence" in view.form.fields
    for k, v in dict(full_name="Drive Person", username="drvp", email="drv@x.com", phone="9812345679",
                     licence="123", password="Passw0rd!", confirm="Passw0rd!").items():
        view.form.fields[k].set(v)
    view.submit_registration()
    assert view.form.fields["licence"].error.kw["text"]
    view.form.fields["licence"].set("12345678901")
    view.submit_registration()
    assert app.went == ["login", "login"]
    assert db.query_one("SELECT approval_status FROM drivers")["approval_status"] == "Pending"


# ------------------------------------------------ the complete workflow, via the UI

def test_full_workflow_through_the_screens(gui, world):
    cust_app, drv_app, adm_app = FakeApp(world.db), FakeApp(world.db), FakeApp(world.db)
    cust = open_dash(gui.customer.CustomerDashboard, cust_app, "asha")
    drv = open_dash(gui.driver.DriverDashboard, drv_app, "ram")
    adm = open_dash(gui.admin.AdminDashboard, adm_app, "admin")

    # customer: live fare preview + validation + booking
    cust.show("book")
    book = cust.pages["book"]
    book.form.fields["distance"].set("15")
    book.update_fare()
    assert book.fare.kw["text"] == "Rs. 600.00"
    book.form.fields["distance"].set("-2")
    book.update_fare()
    assert "—" in book.fare.kw["text"]
    book.form.fields["pickup"].set("Kathmandu Airport")
    book.form.fields["drop"].set("Patan")
    book.confirm_booking()
    assert book.form.fields["distance"].error.kw["text"]          # -2 km refused inline
    book.form.fields["distance"].set("15")
    book.confirm_booking()
    assert cust.current == "bookings" and fake_tk.errors() == []
    assert any("confirmed" in d[2] for d in fake_tk.DIALOGS if d[0] == "info")
    rows = cust.pages["bookings"].table._rows
    assert rows[0]["booking_status"] == "Pending" and rows[0]["fare"] == Decimal("600.00")

    # driver: sees the request, accepts it, walks the trip through its states
    drv.show("requests")
    req = drv.pages["requests"]
    assert len(req.table._rows) == 1
    pick(req.table, booking_id=rows[0]["booking_id"])
    req.accept()
    assert drv.current == "trip" and fake_tk.errors() == []
    trip = drv.pages["trip"]
    for expected in ("Mark as arrived", "Start trip", "Complete trip"):
        assert trip.action.kw["text"] == expected
        trip.advance()
    assert "No active trip" in trip.progress.kw["text"]

    # customer: status visible, then pays
    cust.show("bookings")
    assert cust.pages["bookings"].table._rows[0]["booking_status"] == "Completed"
    cust.show("payments")
    pay = cust.pages["payments"]
    assert len(pay.due._rows) == 1
    pick(pay.due, booking_id=rows[0]["booking_id"])
    pay.pay()
    assert pay.due._rows == [] and pay.history._rows[0]["payment_status"] == "Paid"

    # driver and admin see the money
    drv.show("earnings")
    assert drv.pages["earnings"].stats.cards["total_earnings"].value.kw["text"] == "Rs. 600.00"
    adm.show("payments")
    assert adm.pages["payments"].totals.kw["text"].startswith("Revenue (paid): Rs. 600.00")
    adm.show("overview")
    assert adm.pages["overview"].stats.cards["revenue"].value.kw["text"] == "Rs. 600.00"
    adm.show("reports")
    rep = adm.pages["reports"]
    rep.generate()
    assert "600.00" in rep.summary.kw["text"] and fake_tk.errors() == []


def test_second_driver_gets_a_friendly_message_when_booking_is_taken(gui, world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    world.customer.booking.book_taxi("Thamel", "Boudha", "5")
    d1 = open_dash(gui.driver.DriverDashboard, FakeApp(world.db), "ram")
    d2 = open_dash(gui.driver.DriverDashboard, FakeApp(world.db), "gita")
    d1.show("requests")
    d2.show("requests")
    pick(d1.pages["requests"].table, booking_id=1)
    pick(d2.pages["requests"].table, booking_id=1)
    d1.pages["requests"].accept()
    d2.pages["requests"].accept()
    assert any("already accepted" in d[2] for d in fake_tk.errors())
    assert d2.pages["requests"].table._rows == []                 # list refreshed
    assert second and world.db.query_one("SELECT COUNT(*) AS n FROM trips")["n"] == 1


def test_customer_can_cancel_from_the_bookings_screen(gui, world):
    world.customer.booking.book_taxi("Thamel", "Boudha", "5")
    cust = open_dash(gui.customer.CustomerDashboard, FakeApp(world.db), "asha")
    cust.show("bookings")
    page = cust.pages["bookings"]
    pick(page.table, booking_id=1)
    page.cancel()
    assert page.table._rows[0]["booking_status"] == "Cancelled"
    fake_tk.ANSWERS["yes"] = False                               # user clicks "No" on confirmations
    page.cancel()
    assert fake_tk.errors() == []


def test_no_selection_gives_a_hint_not_a_crash(gui, world):
    cust = open_dash(gui.customer.CustomerDashboard, FakeApp(world.db), "asha")
    cust.show("bookings")
    cust.pages["bookings"].cancel()
    assert any(d[0] == "info" and "select" in d[2].lower() for d in fake_tk.DIALOGS)


def test_table_search_filter_and_sort(gui, world):
    adm = open_dash(gui.admin.AdminDashboard, FakeApp(world.db), "admin")
    world.admin.admin.add_customer("Kiran Shah", "kiran", "k@x.com", "9866666666", PASSWORD)
    adm.show("customers")
    t = adm.pages["customers"].table
    assert len(t._rows) == 2
    t.search_var.set("kiran")
    t.apply()
    assert [r["username"] for r in t._rows] == ["kiran"]
    t.clear_filters()
    t._filter_vars["account"].set("Inactive")
    t.apply()
    assert t._rows == []
    t.clear_filters()
    t._sort_by("full_name")
    assert [r["full_name"] for r in t._rows] == ["Asha Karki", "Kiran Shah"]
    t._sort_by("full_name")
    assert [r["full_name"] for r in t._rows] == ["Kiran Shah", "Asha Karki"]


# --------------------------------------------------- admin forms via the dialogs

def test_admin_customer_and_driver_screens(gui, world):
    adm = open_dash(gui.admin.AdminDashboard, FakeApp(world.db), "admin")
    adm.show("customers")
    page = adm.pages["customers"]
    dlg = gui.widgets.FormDialog(page, "Add customer", gui.admin.NEW_USER + [dict(key="password", label="P", kind="password")],
                                 "Add", lambda v: world.admin.admin.add_customer(
                                     v["full_name"], v["username"], v["email"], v["phone"], v["password"]))
    for k, v in dict(full_name="Kiran Shah", username="kiran", email="bad", phone="1", password=PASSWORD).items():
        dlg.form.fields[k].set(v)
    dlg._submit()
    assert dlg.form.fields["email"].error.kw["text"] and dlg.form.fields["phone"].error.kw["text"]
    dlg.form.fields["email"].set("k@x.com")
    dlg.form.fields["phone"].set("9866666666")
    dlg._submit()
    page.refresh()
    assert len(page.table._rows) == 2

    pick(page.table, username="kiran")
    page.toggle_active()
    assert [r for r in page.table._rows if r["username"] == "kiran"][0]["account"] == "Inactive"
    page.delete()
    assert [r["username"] for r in page.table._rows] == ["asha"]

    adm.show("drivers")
    dp = adm.pages["drivers"]
    new = make_driver  # noqa: F841 - keep import used
    world.admin.auth.reset_lockouts()
    from tests.conftest import Ctx
    pending = Ctx(world.db)
    pending.auth.register_driver("Pending Pat", "pat", "pat@x.com", "9855555555", "99999999999", PASSWORD, PASSWORD)
    dp.refresh()
    pick(dp.table, username="pat")
    dp.decide("Approved")
    assert [r for r in dp.table._rows if r["username"] == "pat"][0]["approval_status"] == "Approved"
    dp.decide("Rejected")
    assert [r for r in dp.table._rows if r["username"] == "pat"][0]["approval_status"] == "Rejected"
    assert fake_tk.errors() == []


def test_admin_taxi_and_payment_screens(gui, world):
    adm = open_dash(gui.admin.AdminDashboard, FakeApp(world.db), "admin")
    adm.show("taxis")
    page = adm.pages["taxis"]
    drivers = page._drivers()
    assert list(drivers.values()) == [1]
    dlg = gui.widgets.FormDialog(page, "Add taxi", [dict(key="driver", label="D", kind="combo", values=list(drivers)),
                                                    dict(key="vehicle_number", label="V"), dict(key="taxi_model", label="M"),
                                                    dict(key="status", label="S", kind="combo", values=("Active", "Inactive"))],
                                 "Add", lambda v: world.admin.admin.add_taxi(drivers.get(v["driver"]), v["vehicle_number"],
                                                                             v["taxi_model"], v["status"] or "Active"))
    dlg.form.set_values(dict(driver=list(drivers)[0], vehicle_number="BA 7 PA 7777", taxi_model="Alto", status="Active"))
    dlg._submit()
    page.refresh()
    assert len(page.table._rows) == 2

    # payments: complete a trip, then let the admin mark the payment failed and paid again
    b = world.customer.booking.book_taxi("Thamel", "Boudha", "10")
    trip = world.driver.driver.accept_trip(b["booking_id"])
    for s in ("Arrived", "Started", "Completed"):
        world.driver.driver.update_trip_status(trip["trip_id"], s)
    adm.show("payments")
    pp = adm.pages["payments"]
    pick(pp.table, booking_id=b["booking_id"])
    pp.mark("Failed")
    assert pp.table._rows[0]["payment_status"] == "Failed"
    pp.mark("Paid")
    assert pp.table._rows[0]["payment_status"] == "Paid"
    adm.show("trips")
    assert adm.pages["trips"].table._rows[0]["trip_status"] == "Completed"
    adm.show("activity")
    assert len(adm.pages["activity"].table._rows) > 5
    assert fake_tk.errors() == []


def test_driver_taxi_screen_and_availability_toggle(gui, world):
    drv = open_dash(gui.driver.DriverDashboard, FakeApp(world.db), "ram")
    drv.show("overview")
    ov = drv.pages["overview"]
    assert ov.stats.cards["availability"].value.kw["text"] == "Available"
    ov.toggle_availability()
    assert ov.stats.cards["availability"].value.kw["text"] == "Unavailable"
    ov.toggle_availability()
    drv.show("requests")
    drv.show("profile")
    prof = drv.pages["profile"]
    prof.licence.fields["licence"].set("12")
    prof.save_licence()
    assert prof.licence.fields["licence"].error.kw["text"]
    prof.licence.fields["licence"].set("55555555555")
    prof.save_licence()
    prof.profile.fields["phone"].set("abc")
    prof.save_profile()
    assert prof.profile.fields["phone"].error.kw["text"]
    prof.password.set_values(dict(current_password=PASSWORD, new_password="NewPass123", confirm="NewPass123"))
    prof.save_password()
    assert fake_tk.errors() == []
    AuthController(world.db, Session()).login("ram", "NewPass123")


def test_access_lost_event_when_account_is_deactivated(gui, world):
    cust = open_dash(gui.customer.CustomerDashboard, FakeApp(world.db), "asha")
    world.admin.admin.set_account_active(cust.session.user.user_id, False)
    cust.show("bookings")
    assert "<<AccessLost>>" in fake_tk.EVENTS             # the app would return to the login screen

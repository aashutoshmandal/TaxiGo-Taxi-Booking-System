import inspect
from decimal import Decimal

import pytest

from errors import ConflictError, NotFoundError, ValidationError
from tests.conftest import PASSWORD, Ctx, make_driver


def book(world, km="15", pickup="Kathmandu Airport", drop="Patan Durbar Square"):
    return world.customer.booking.book_taxi(pickup, drop, km)


def trip_of(driver_ctx):
    return driver_ctx.driver.current_trip()


def run_trip_to_completion(world, driver=None):
    driver = driver or world.driver
    b = book(world)
    trip = driver.driver.accept_trip(b["booking_id"])
    for status in ("Arrived", "Started", "Completed"):
        trip = driver.driver.update_trip_status(trip["trip_id"], status)
    return b, trip


# ------------------------------------------------------------ booking creation

def test_booking_creation_calculates_fare_and_confirms(world):
    b = book(world, "15")
    assert b["fare"] == Decimal("600.00") and b["distance_km"] == Decimal("15.00")
    assert b["booking_status"] == "Pending" and b["driver_id"] is None
    assert "Booking #%d confirmed" % b["booking_id"] in b["confirmation"]
    assert "Rs. 600.00" in b["confirmation"]


def test_customer_cannot_supply_their_own_fare():
    """The API has no fare parameter at all - the price cannot be tampered with."""
    from controllers.booking_controller import BookingController
    params = inspect.signature(BookingController.book_taxi).parameters
    assert "fare" not in params


def test_fare_preview_matches_stored_fare(world):
    assert world.customer.booking.preview_fare("7.5") == Decimal("300.00")
    b = book(world, "7.5")
    assert b["fare"] == Decimal("300.00")


@pytest.mark.parametrize("km", ["0", "-4", "abc", "", "1000"])
def test_invalid_distance_rejected(world, km):
    with pytest.raises(ValidationError) as exc:
        book(world, km)
    assert "distance" in exc.value.errors
    assert world.db.query_one("SELECT COUNT(*) AS n FROM bookings")["n"] == 0


def test_pickup_and_drop_validation(world):
    with pytest.raises(ValidationError) as exc:
        world.customer.booking.book_taxi("", "ab", "5")
    assert {"pickup", "drop"} <= set(exc.value.errors)
    with pytest.raises(ValidationError) as exc:
        world.customer.booking.book_taxi("Thamel", "thamel", "5")
    assert "drop" in exc.value.errors


def test_only_one_active_booking_at_a_time(world):
    book(world)
    with pytest.raises(ConflictError, match="active booking"):
        book(world)


def test_sql_injection_text_is_stored_as_plain_text(world):
    evil = "x'); DROP TABLE bookings; --"
    b = book(world, "5", pickup=evil, drop="Somewhere")
    assert b["pickup_location"] == evil
    assert world.db.query_one("SELECT COUNT(*) AS n FROM bookings")["n"] == 1


def test_available_drivers_listed_for_customers(world):
    rows = world.customer.booking.search_taxi()
    assert [(r["driver_name"], r["vehicle_number"]) for r in rows] == [("Ram Thapa", "BA 1 PA 1234")]
    world.driver.driver.set_availability("Unavailable")
    assert world.customer.booking.search_taxi() == []


# ----------------------------------------------------------- driver acceptance

def test_driver_sees_request_and_privacy_is_kept(world):
    b = book(world)
    reqs = world.driver.driver.incoming_requests()
    assert [r["booking_id"] for r in reqs] == [b["booking_id"]]
    assert reqs[0]["customer_name"] == "Asha"            # first name only
    assert reqs[0]["customer_phone"] is None             # no phone before acceptance


def test_unapproved_unavailable_or_taxiless_driver_sees_nothing(world):
    book(world)
    # pending approval
    new = Ctx(world.db)
    new.auth.register_driver("New Driver", "newdrv", "n@x.com", "9833333333", "11111111111",
                             PASSWORD, PASSWORD)
    new.login("newdrv", PASSWORD)
    assert new.driver.incoming_requests() == []
    with pytest.raises(ConflictError, match="not been approved"):
        new.driver.set_availability("Available")
    # approved but no taxi
    world.admin.admin.set_driver_approval(new.driver.get_driver().driver_id, "Approved")
    with pytest.raises(ConflictError, match="taxi"):
        new.driver.set_availability("Available")
    # approved driver who is unavailable
    world.driver.driver.set_availability("Unavailable")
    assert world.driver.driver.incoming_requests() == []
    with pytest.raises(ConflictError, match="Unavailable"):
        world.driver.driver.accept_trip(1)


def test_driver_acceptance_creates_trip_and_customer_sees_status(world):
    b = book(world)
    trip = world.driver.driver.accept_trip(b["booking_id"])
    assert trip["trip_status"] == "Accepted" and trip["booking_id"] == b["booking_id"]
    seen = world.customer.booking.view_booking(b["booking_id"])
    assert seen["booking_status"] == "Accepted"
    assert seen["driver_name"] == "Ram Thapa" and seen["vehicle_number"] == "BA 1 PA 1234"
    assert seen["driver_phone"] == "9822222222"           # shared only after acceptance
    assert world.driver.driver.current_trip()["customer_phone"] == "9811111111"


def test_two_drivers_cannot_accept_the_same_booking(world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    b = book(world)
    assert len(second.driver.incoming_requests()) == 1     # both can see it ...
    world.driver.driver.accept_trip(b["booking_id"])       # ... the first one wins
    with pytest.raises(ConflictError, match="already accepted"):
        second.driver.accept_trip(b["booking_id"])
    assert world.db.query_one("SELECT COUNT(*) AS n FROM trips")["n"] == 1
    row = world.db.query_one("SELECT driver_id FROM bookings WHERE booking_id=%s", (b["booking_id"],))
    assert row["driver_id"] == world.driver.driver.get_driver().driver_id
    assert second.driver.incoming_requests() == []         # gone from the other driver's list


def test_reject_hides_request_only_from_that_driver(world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    b = book(world)
    world.driver.driver.reject_trip(b["booking_id"])
    assert world.driver.driver.incoming_requests() == []
    assert len(second.driver.incoming_requests()) == 1
    second.driver.accept_trip(b["booking_id"])             # another driver can still take it
    assert world.customer.booking.view_booking(b["booking_id"])["driver_name"] == "Gita Lama"
    with pytest.raises(ConflictError):
        world.driver.driver.reject_trip(b["booking_id"])   # no longer open


def test_driver_with_active_trip_cannot_accept_another(world):
    other = Ctx(world.db)
    other.auth.register_customer("Bimal Rai", "bimal", "b@x.com", "9877777777", PASSWORD, PASSWORD)
    other.login("bimal", PASSWORD)
    b1 = book(world)
    world.driver.driver.accept_trip(b1["booking_id"])
    b2 = other.booking.book_taxi("Boudha", "Bhaktapur", "10")
    assert world.customer.booking.search_taxi() == []      # busy driver is not "available"
    with pytest.raises(ConflictError, match="current trip"):
        world.driver.driver.accept_trip(b2["booking_id"])


# ------------------------------------------------------------- trip lifecycle

def test_trip_status_must_follow_the_order(world):
    b = book(world)
    trip = world.driver.driver.accept_trip(b["booking_id"])
    for bad in ("Started", "Completed", "Accepted", "Cancelled", "Bogus"):
        with pytest.raises(ConflictError):
            world.driver.driver.update_trip_status(trip["trip_id"], bad)
    t = world.driver.driver.update_trip_status(trip["trip_id"], "Arrived")
    assert t["trip_status"] == "Arrived" and t["start_time"] is None
    t = world.driver.driver.update_trip_status(trip["trip_id"], "Started")
    assert t["start_time"] is not None
    assert world.customer.booking.view_booking(b["booking_id"])["booking_status"] == "Started"


def test_trip_completion_creates_pending_cash_payment(world):
    b, trip = run_trip_to_completion(world)
    assert trip["trip_status"] == "Completed" and trip["end_time"] is not None
    seen = world.customer.booking.view_booking(b["booking_id"])
    assert seen["booking_status"] == "Completed"
    assert seen["payment_status"] == "Pending" and seen["payment_method"] == "Cash"
    assert seen["transaction_ref"].startswith("TXN-")
    assert world.db.query_one("SELECT amount FROM payments")["amount"] == Decimal("600.00")


def test_another_driver_cannot_touch_my_trip(world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    b = book(world)
    trip = world.driver.driver.accept_trip(b["booking_id"])
    with pytest.raises(NotFoundError):
        second.driver.update_trip_status(trip["trip_id"], "Arrived")


# --------------------------------------------------------------- cancellation

def test_customer_can_cancel_pending_and_accepted(world):
    b = book(world)
    world.customer.booking.cancel_booking(b["booking_id"])
    assert world.customer.booking.view_booking(b["booking_id"])["booking_status"] == "Cancelled"
    assert world.driver.driver.incoming_requests() == []

    b2 = book(world)
    trip = world.driver.driver.accept_trip(b2["booking_id"])
    world.customer.booking.cancel_booking(b2["booking_id"])
    assert world.driver.driver.current_trip() is None      # driver is freed
    assert world.db.query_one("SELECT trip_status FROM trips WHERE trip_id=%s",
                              (trip["trip_id"],))["trip_status"] == "Cancelled"
    with pytest.raises(ConflictError):                     # stale screen: driver updates anyway
        world.driver.driver.update_trip_status(trip["trip_id"], "Arrived")


def test_cancel_not_allowed_after_trip_started_or_twice(world):
    b = book(world)
    trip = world.driver.driver.accept_trip(b["booking_id"])
    world.driver.driver.update_trip_status(trip["trip_id"], "Arrived")
    world.driver.driver.update_trip_status(trip["trip_id"], "Started")
    with pytest.raises(ConflictError, match="can no longer be cancelled"):
        world.customer.booking.cancel_booking(b["booking_id"])


def test_driver_cannot_accept_a_cancelled_booking(world):
    b = book(world)
    world.customer.booking.cancel_booking(b["booking_id"])
    with pytest.raises(ConflictError, match="already accepted|cancelled"):
        world.driver.driver.accept_trip(b["booking_id"])


def test_customers_cannot_see_or_cancel_each_others_bookings(world):
    other = Ctx(world.db)
    other.auth.register_customer("Bimal Rai", "bimal", "b@x.com", "9877777777", PASSWORD, PASSWORD)
    other.login("bimal", PASSWORD)
    b = book(world)
    with pytest.raises(NotFoundError):
        other.booking.view_booking(b["booking_id"])
    with pytest.raises(NotFoundError):
        other.booking.cancel_booking(b["booking_id"])
    assert other.booking.view_bookings() == []


# -------------------------------------------------------------------- payments

def test_payment_processing(world):
    b, _ = run_trip_to_completion(world)
    paid = world.customer.payment.make_payment(b["booking_id"], "Cash")
    assert paid["payment_status"] == "Paid" and paid["amount"] == Decimal("600.00")
    assert paid["payment_method"] == "Cash" and paid["payment_date"] is not None
    # payment status is stored in the database
    assert world.db.query_one("SELECT payment_status FROM payments")["payment_status"] == "Paid"
    # history for customer, visibility for driver, monitoring for admin
    assert [p["payment_status"] for p in world.customer.payment.payment_history()] == ["Paid"]
    assert [p["payment_status"] for p in world.driver.driver.payments()] == ["Paid"]
    assert [p["payment_status"] for p in world.admin.payment.all_payments()] == ["Paid"]
    assert world.driver.driver.view_earnings()["total_earnings"] == Decimal("600.00")
    assert world.admin.admin.dashboard_stats()["revenue"] == Decimal("600.00")


def test_payment_rules(world):
    b = book(world)
    with pytest.raises(ConflictError, match="after the driver has completed"):
        world.customer.payment.make_payment(b["booking_id"])      # too early
    trip = world.driver.driver.accept_trip(b["booking_id"])
    for s in ("Arrived", "Started", "Completed"):
        world.driver.driver.update_trip_status(trip["trip_id"], s)
    with pytest.raises(ValidationError):
        world.customer.payment.make_payment(b["booking_id"], "Card")   # no gateway exists
    assert world.driver.driver.view_earnings()["total_earnings"] == Decimal("0")   # unpaid
    assert world.driver.driver.view_earnings()["pending_amount"] == Decimal("600.00")
    world.customer.payment.make_payment(b["booking_id"])
    with pytest.raises(ConflictError, match="already been paid"):
        world.customer.payment.make_payment(b["booking_id"])


def test_customer_cannot_pay_for_someone_elses_booking(world):
    other = Ctx(world.db)
    other.auth.register_customer("Bimal Rai", "bimal", "b@x.com", "9877777777", PASSWORD, PASSWORD)
    other.login("bimal", PASSWORD)
    b, _ = run_trip_to_completion(world)
    with pytest.raises(NotFoundError):
        other.payment.make_payment(b["booking_id"])


def test_customer_summary_totals(world):
    b, _ = run_trip_to_completion(world)
    s = world.customer.booking.summary()
    assert s["total_bookings"] == 1 and s["completed_trips"] == 1
    assert s["amount_due"] == Decimal("600.00") and s["total_paid"] == Decimal("0")
    world.customer.payment.make_payment(b["booking_id"])
    s = world.customer.booking.summary()
    assert s["total_paid"] == Decimal("600.00") and s["amount_due"] == Decimal("0")


def test_driver_trip_history_and_completed_trips(world):
    run_trip_to_completion(world)
    hist = world.driver.driver.trip_history()
    assert len(hist) == 1 and hist[0]["trip_status"] == "Completed"
    assert world.driver.driver.view_earnings()["completed_trips"] == 1


# ------------------------------------------------------------------- driver CRUD

def test_driver_taxi_crud_and_unique_vehicle(world):
    d = world.driver.driver
    taxi_id = d.add_taxi("ba 3 pa 9999", "Suzuki Alto")
    assert {t["vehicle_number"] for t in d.list_taxis()} == {"BA 1 PA 1234", "BA 3 PA 9999"}
    with pytest.raises(ValidationError) as exc:
        d.add_taxi("BA 1 PA 1234", "Dup")
    assert "vehicle_number" in exc.value.errors
    d.update_taxi(taxi_id, "BA 3 PA 9999", "Suzuki Alto 800", "Inactive")
    assert [t for t in d.list_taxis() if t["taxi_id"] == taxi_id][0]["taxi_status"] == "Inactive"
    d.delete_taxi(taxi_id)
    assert len(d.list_taxis()) == 1


def test_taxi_with_trip_history_cannot_be_deleted(world):
    run_trip_to_completion(world)
    taxi = world.driver.driver.list_taxis()[0]
    with pytest.raises(ConflictError):
        world.driver.driver.delete_taxi(taxi["taxi_id"])
    assert len(world.driver.driver.list_taxis()) == 1       # rolled back


def test_driver_cannot_edit_another_drivers_taxi(world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    other_taxi = second.driver.list_taxis()[0]["taxi_id"]
    with pytest.raises(NotFoundError):
        world.driver.driver.update_taxi(other_taxi, "BA 9 PA 1111", "Hack", "Active")
    with pytest.raises(NotFoundError):
        world.driver.driver.delete_taxi(other_taxi)


def test_driver_licence_update_validation_and_uniqueness(world):
    second = make_driver(world.db, world.admin, "Gita Lama", "gita", "g@x.com", "9844444444",
                         "22222222222", "BA 2 PA 5678")
    with pytest.raises(ValidationError):
        second.driver.update_licence("123")
    with pytest.raises(ValidationError) as exc:
        second.driver.update_licence("12345678901")           # Ram's licence
    assert "licence" in exc.value.errors
    assert second.driver.update_licence("99999999999").licence_number == "99999999999"


# ------------------------------------------------------------------------ admin

def test_admin_dashboard_statistics(world):
    run_trip_to_completion(world)
    s = world.admin.admin.dashboard_stats()
    assert (s["customers"], s["drivers"], s["taxis"], s["bookings"]) == (1, 1, 1, 1)
    assert s["by_status"]["Completed"] == 1 and s["pending_payments"] == Decimal("600.00")
    assert len(s["recent_bookings"]) == 1


def test_admin_driver_approval_and_rejection(world):
    new = Ctx(world.db)
    new.auth.register_driver("New Driver", "newdrv", "n@x.com", "9833333333", "33333333333",
                             PASSWORD, PASSWORD)
    did = new.login("newdrv", PASSWORD) and new.driver.get_driver().driver_id
    assert world.admin.admin.dashboard_stats()["pending_drivers"] == 1
    world.admin.admin.set_driver_approval(did, "Rejected")
    assert new.driver.get_driver().approval_status == "Rejected"
    world.admin.admin.set_driver_approval(did, "Approved")
    assert new.driver.get_driver().is_approved
    with pytest.raises(ValidationError):
        world.admin.admin.set_driver_approval(did, "Pending")
    with pytest.raises(NotFoundError):
        world.admin.admin.set_driver_approval(9999, "Approved")


def test_rejecting_a_driver_forces_unavailable(world):
    did = world.driver.driver.get_driver().driver_id
    world.admin.admin.set_driver_approval(did, "Rejected")
    assert world.driver.driver.get_driver().availability_status == "Unavailable"


def test_admin_customer_crud(world):
    a = world.admin.admin
    uid = a.add_customer("Kiran Shah", "kiran", "k@x.com", "9866666666", PASSWORD)
    a.update_customer(uid, "Kiran B Shah", "kiran2@x.com", "9866666667")
    row = [r for r in a.manage_customers() if r["user_id"] == uid][0]
    assert (row["full_name"], row["email"], row["phone_number"]) == (
        "Kiran B Shah", "kiran2@x.com", "9866666667")
    with pytest.raises(ValidationError):
        a.update_customer(uid, "Kiran", "asha@x.com", "9866666667")       # duplicate email
    with pytest.raises(ValidationError):
        a.add_customer("Bad Phone", "badphone", "bp@x.com", "12", PASSWORD)
    a.reset_password(uid, "BrandNew123")
    Ctx(world.db).login("kiran", "BrandNew123")
    a.delete_user(uid)
    assert uid not in [r["user_id"] for r in a.manage_customers()]
    with pytest.raises(NotFoundError):
        a.update_customer(uid, "Kiran", "k@x.com", "9866666666")


def test_user_with_history_cannot_be_deleted_only_deactivated(world):
    run_trip_to_completion(world)
    uid = world.customer.session.user.user_id
    with pytest.raises(ConflictError, match="Deactivate"):
        world.admin.admin.delete_user(uid)
    assert world.db.query_one("SELECT COUNT(*) AS n FROM users")["n"] == 3
    did = world.driver.session.user.user_id
    with pytest.raises(ConflictError):
        world.admin.admin.delete_user(did)


def test_admin_driver_management(world):
    a = world.admin.admin
    uid = a.add_driver("Dev Rana", "devrana", "dev@x.com", "9877000000", "55555555555", PASSWORD)
    row = [r for r in a.manage_drivers() if r["user_id"] == uid][0]
    assert row["approval_status"] == "Approved" and row["licence_number"] == "55555555555"
    a.update_driver(uid, "Dev K Rana", "dev@x.com", "9877000001", "55555555556")
    row = [r for r in a.manage_drivers() if r["user_id"] == uid][0]
    assert row["full_name"] == "Dev K Rana" and row["licence_number"] == "55555555556"
    with pytest.raises(ValidationError):
        a.update_driver(uid, "Dev", "dev@x.com", "9877000001", "12345678901")   # Ram's licence
    a.set_account_active(uid, False)
    assert [r for r in a.manage_drivers() if r["user_id"] == uid][0]["account"] == "Inactive"


def test_deactivating_a_driver_makes_them_unavailable(world):
    world.admin.admin.set_account_active(world.driver.session.user.user_id, False)
    assert world.customer.booking.search_taxi() == []


def test_admin_taxi_management(world):
    a = world.admin.admin
    did = world.driver.driver.get_driver().driver_id
    tid = a.add_taxi(did, "ba 4 pa 4444", "Hyundai i10")
    assert any(t["vehicle_number"] == "BA 4 PA 4444" for t in a.manage_taxis())
    with pytest.raises(ValidationError):
        a.add_taxi(did, "BA 4 PA 4444", "Dup")
    with pytest.raises(ValidationError):
        a.add_taxi(9999, "BA 5 PA 5555", "No such driver")
    a.update_taxi(tid, "BA 4 PA 4444", "Hyundai i20", "Inactive")
    a.delete_taxi(tid)
    assert len(a.manage_taxis()) == 1


def test_admin_monitors_bookings_trips_and_cancels(world):
    b = book(world)
    trip = world.driver.driver.accept_trip(b["booking_id"])
    a = world.admin.admin
    assert a.manage_bookings()[0]["booking_status"] == "Accepted"
    assert a.monitor_trips()[0]["trip_status"] == "Accepted"
    a.cancel_booking(b["booking_id"])
    assert a.manage_bookings()[0]["booking_status"] == "Cancelled"
    assert a.monitor_trips()[0]["trip_status"] == "Cancelled"
    with pytest.raises(ConflictError):
        a.cancel_booking(b["booking_id"])
    assert trip


def test_admin_payment_management(world):
    b, _ = run_trip_to_completion(world)
    pid = world.admin.payment.all_payments()[0]["payment_id"]
    p = world.admin.payment.update_payment_status(pid, "Failed")
    assert p["payment_status"] == "Failed"
    world.customer.payment.make_payment(b["booking_id"])        # customer can retry a Failed one
    assert world.admin.payment.payment_totals()["Paid"] == Decimal("600.00")
    with pytest.raises(ValidationError):
        world.admin.payment.update_payment_status(pid, "Refunded")


def test_reports_and_csv_export(world, tmp_path):
    b, _ = run_trip_to_completion(world)
    world.customer.payment.make_payment(b["booking_id"])
    a = world.admin.admin
    rev = a.generate_reports("Revenue by day")
    assert Decimal(str(rev["rows"][0]["revenue"])) == Decimal("600.00") and "600.00" in rev["summary"]
    assert a.generate_reports("Bookings by status")["rows"][0]["bookings"] == 1
    earn = a.generate_reports("Driver earnings", "2000-01-01", "2999-12-31")
    assert Decimal(str(earn["rows"][0]["earnings"])) == Decimal("600.00")
    assert a.generate_reports("Customer activity")["rows"][0]["bookings"] == 1
    assert a.generate_reports("Revenue by day", "2001-01-01", "2001-01-31")["rows"] == []
    with pytest.raises(ValidationError):
        a.generate_reports("Revenue by day", "31/01/2026", "")
    with pytest.raises(ValidationError):
        a.generate_reports("Revenue by day", "2026-02-01", "2026-01-01")
    with pytest.raises(ValidationError):
        a.generate_reports("Secrets")
    out = tmp_path / "report.csv"
    a.export_report_csv(rev, str(out))
    text = out.read_text(encoding="utf-8-sig")
    assert "Revenue by day" in text and "600.00" in text


def test_csv_export_neutralises_spreadsheet_formulas(world, tmp_path):
    report = {"title": "t", "period": "p", "summary": "s", "columns": [("a", "A")],
              "rows": [{"a": "=HYPERLINK(\"http://evil\")"}, {"a": "-12.5"}]}
    out = tmp_path / "r.csv"
    world.admin.admin.export_report_csv(report, str(out))
    text = out.read_text(encoding="utf-8-sig")
    assert "'=HYPERLINK" in text and "\n-12.5\n" in text


def test_activity_log_records_the_workflow(world):
    run_trip_to_completion(world)
    actions = {r["action"] for r in world.admin.admin.activity_log()}
    assert {"REGISTER", "LOGIN", "BOOKING_CREATED", "TRIP_ACCEPTED", "TRIP_COMPLETED",
            "DRIVER_APPROVED"} <= actions


def test_repeating_an_admin_decision_is_not_an_error(world):
    """Approving an already-approved driver changes nothing but must not fail
    (MySQL reports 0 *changed* rows, so the connection uses the FOUND_ROWS flag)."""
    did = world.driver.driver.get_driver().driver_id
    world.admin.admin.set_driver_approval(did, "Approved")
    world.admin.admin.set_driver_approval(did, "Approved")
    assert world.driver.driver.get_driver().is_approved


def test_mysql_connection_uses_found_rows_flag():
    import inspect
    from database import Database
    assert "FOUND_ROWS" in inspect.getsource(Database._open)

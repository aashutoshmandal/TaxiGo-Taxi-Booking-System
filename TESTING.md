# Testing results

**Command:** `python -m pytest tests -v` - **156 passed, 0 failed** (build environment: Python 3.13; also byte-compiles on 3.11 and 3.12).

## What was actually verified, and how

| Layer | How it was run | Status |
|---|---|---|
| Business logic, controllers, models, SQL queries, constraints (unique, foreign keys, CHECK, rollback) | pytest on an in-memory **SQLite** copy of `taxi_booking.sql` (the schema is translated automatically from the MySQL script by `tests/sqlite_backend.py`; the production `Database` class, transactions and error translation are used) | **Passed** |
| Same tests on **real MySQL** | `TAXI_TEST_MYSQL=1 python -m pytest tests` | **Not run here** - no MySQL server was available in the build environment. Please run it once on your machine. |
| View code (every page of all three dashboards, forms, buttons) | Headless run with a **stub Tkinter** (`tests/fake_tk.py`) against real controllers and the database: all pages refresh with data, forms show inline errors, the full booking workflow is driven through the screen handlers | **Passed** |
| Real Tkinter rendering (layout, colours, fonts, sizes) | Not possible in the build environment (no Tkinter / display) | **Not verified - check by running `python app.py`** |
| PyMySQL driver itself | Not installed in the build environment; the code uses only standard PyMySQL calls (`connect`, `DictCursor`, `ping`, `commit/rollback`) and `%s` placeholders | **Not run here** |

Static analysis (Pyright) was run on all code: no unresolved names or wrong attribute use; the only remaining
reports are "Optional" type-narrowing hints (e.g. `session.user` starts as `None`).

## Requested test areas

| Requirement | Tests (file) |
|---|---|
| Customer registration | `test_customer_registration`, `test_register_view_...` |
| Driver registration (starts Pending / Unavailable) | `test_driver_registration_starts_pending_and_unavailable` |
| Admin login | `test_admin_login`, `test_login_with_email_and_roles` |
| Incorrect login credentials | `test_incorrect_password_and_unknown_user_give_same_message`, `test_lockout_after_repeated_failures`, `test_sql_injection_in_login_is_harmless` |
| Duplicate email / username / licence | `test_duplicate_email_rejected`, `..._username_...`, `..._licence_...`, `test_database_unique_constraints_are_the_backstop` |
| Invalid phone numbers | `test_phone_valid/invalid`, `test_invalid_phone_rejected` |
| Invalid driving licence numbers | `test_licence_valid/invalid`, `test_invalid_licence_rejected` |
| Booking creation | `test_booking_creation_calculates_fare_and_confirms`, `test_invalid_distance_rejected`, `test_only_one_active_booking_at_a_time` |
| Fare calculation (15 km = Rs. 600) | `test_fare_example_from_brief`, `test_fare_rate_is_rs_40_per_km`, `test_customer_cannot_supply_their_own_fare` |
| Driver acceptance / reject | `test_driver_acceptance_creates_trip_and_customer_sees_status`, `test_reject_hides_request_only_from_that_driver` |
| **Duplicate booking acceptance** | `test_two_drivers_cannot_accept_the_same_booking` (+ UI: `test_second_driver_gets_a_friendly_message_when_booking_is_taken`) |
| Trip completion | `test_trip_status_must_follow_the_order`, `test_trip_completion_creates_pending_cash_payment` |
| Payment processing | `test_payment_processing`, `test_payment_rules`, `test_admin_payment_management` |
| Database connectivity | `test_database_connectivity_ok`, `test_database_down_gives_friendly_error_without_credentials`, `test_real_driver_unreachable_server_...`, `test_failed_transaction_rolls_back` |
| Role-based access | `test_customer_cannot_use_admin_or_driver_functions`, `test_driver_cannot_book_or_administer`, `test_deactivation_blocks_an_already_logged_in_user`, `test_customers_cannot_see_or_cancel_each_others_bookings`, `test_wrong_role_cannot_open_a_dashboard` |
| Full workflow through the screens | `test_full_workflow_through_the_screens` |

## Limits to be aware of

* "Two drivers accept at the same moment" is tested sequentially. The protection is a conditional
  `UPDATE bookings ... WHERE booking_status='Pending' AND driver_id IS NULL`: InnoDB serialises concurrent updates, so the second
  one affects 0 rows and is refused. This is the standard pattern, but it was not stress-tested with two real MySQL connections.
* The screens refresh every 10 seconds (and on *Refresh*); there is no push notification.

## Bugs found and fixed during testing

* A wrong password was treated like an expired session by the forms (would have kicked the user back to the login screen) - now a separate `NotLoggedIn` error.
* The live fare preview raised its validation error without a field name, so the message could not appear under the distance box.
* A view method named `register` overrode a Tkinter internal (`Misc.register`) - renamed.
* Nested database calls inside a transaction could have committed it early - nested transactions now join the outer one.

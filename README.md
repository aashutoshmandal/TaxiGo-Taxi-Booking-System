# TaxiGo - Taxi Booking System

A desktop taxi booking application: **Python 3.10+, Tkinter (ttk), MySQL, PyMySQL**, object-oriented
(models / controllers / services / views). Built from the supplied ERD, UML class diagram, use-case
diagram and activity diagram.

Three role-based dashboards - **Customer**, **Driver**, **Admin** - all reading and writing the real
MySQL database `taxi_booking`. Fare = distance (km) x **Rs. 40**, calculated by the system and never
editable by the customer. Payment is **cash only** (no payment gateway is implemented or claimed).

---

## 1. Install and run in Visual Studio Code

1. **Install** Python 3.10+ (tick *Add to PATH* on Windows), MySQL 8.0+ and VS Code (with the *Python* extension).
   Linux only: `sudo apt install python3-tk`.
2. Open the `TaxiBookingSystem` folder in VS Code (*File > Open Folder*), then open a terminal (*Terminal > New Terminal*).
3. Create a virtual environment and install the dependency:

   ```bash
   python -m venv .venv
   # Windows PowerShell:   .venv\Scripts\Activate.ps1      (cmd: .venv\Scripts\activate.bat)
   # macOS / Linux:        source .venv/bin/activate
   pip install -r requirements.txt
   ```
   In VS Code press `Ctrl+Shift+P` > *Python: Select Interpreter* > choose the `.venv` one.
4. **Configure the database** (section 2), **create the tables** (section 3), **create an admin** (section 4).
5. Run: `python app.py` (or open `app.py` and press the *Run* triangle).

## 2. Database configuration

Credentials are read from a `.env` file (never hard-coded, never shown in the UI, git-ignored).

```bash
copy .env.example .env        # Windows       (macOS/Linux: cp .env.example .env)
```
Edit `.env`:

```
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=taxi_booking
```
Real environment variables with the same names override the file. If MySQL is unreachable the app shows
a friendly *Database connection failed - Retry / Cancel* dialog (the password is never displayed; technical
details go to `logs/app.log`).

## 3. Create the database

Either (no MySQL command line needed):

```bash
python init_db.py            # creates database taxi_booking + all tables (safe to re-run)
python init_db.py --reset    # DROPS the database first (asks you to type its name)
```
or run the script yourself: `mysql -u root -p < database/taxi_booking.sql` (or open it in MySQL Workbench and execute).

The MySQL user needs the `CREATE` privilege. MySQL 8.0.16+ is recommended because it enforces the `CHECK` constraints
(on 5.7 they are parsed but ignored - the application validates the same rules anyway).

## 4. Default admin account

There is deliberately **no hard-coded admin password**. Create the first administrator with:

```bash
python create_admin.py            # asks for name, username, email, phone and a password (hidden input)
python create_admin.py --default  # demo only: username  admin   password  Admin@12345
```
If the username already exists as an admin the script offers to reset its password. After logging in, change a demo
password under *My Account*. Customers and drivers register themselves on the login screen; the admin can also add them.

## 5. Using the system (workflow)

1. Customer registers and logs in -> **Book a Taxi**: pickup, destination, distance. The fare appears automatically
   (e.g. 15 km -> **Rs. 600.00**) and cannot be edited. *Confirm booking* shows a confirmation.
2. Driver registers (account is *Pending*). Admin opens **Drivers** and **Approves** it. Driver adds a taxi
   (**My Taxis**) and sets **Available** on the Dashboard.
3. Approved, available drivers see the request under **Booking Requests** and **Accept** or **Reject** it.
   Only one driver can win a booking; the other gets *"already accepted by another driver"*.
   A rejected request disappears for that driver only - other drivers can still take it.
4. Customer sees the status (Pending -> Accepted -> Arrived -> Started -> Completed) and the driver/taxi details.
   They can cancel while the booking is *Pending* or *Accepted*.
5. Driver uses **Current Trip**: *Mark as arrived* -> *Start trip* -> *Complete trip*. Completing creates a `Pending` cash payment.
6. Customer opens **Payments** and confirms the cash payment -> status `Paid`, with date/time and a transaction reference.
7. Both sides see their history; the admin monitors everything (Bookings, Trips, Payments, System Activity, Reports + CSV export).

Business rules: one active booking per customer; a driver handles one trip at a time; distance must be > 0 and <= 999.99 km;
phone 7-10 digits; licence 10-15 digits; valid e-mail; unique username / e-mail / licence / vehicle number;
password >= 8 chars with a letter and a digit.

## 6. Project structure

```
TaxiBookingSystem/
├── app.py                  entry point (window, navigation, DB-connect retry)
├── config.py               settings (.env), fare rate, constants
├── database.py             PyMySQL layer: parameterised SQL, transactions, error translation
├── errors.py               application exceptions
├── init_db.py              creates the database from the SQL script
├── create_admin.py         creates / resets an admin account
├── database/taxi_booking.sql   MySQL schema (follows the ERD)
├── models/                 user.py (User, Customer, Driver, Admin), taxi, booking, trip, payment, activity
├── controllers/            auth, booking (customer), driver, payment, admin  + base (session, RBAC)
├── services/               fare_service, validation_service, security_service, account_service, format_service
├── views/                  login, register, customer/driver/admin dashboards, shell (sidebar), widgets, theme
├── tests/                  pytest suite (+ SQLite stand-in and a headless Tk stub)
├── assets/  logs/  requirements.txt  requirements-dev.txt  .env.example  README.md
```

### How the diagrams were implemented

| Diagram element | Where |
|---|---|
| `User` + `Customer`/`Driver`/`Admin` inheritance | `models/user.py` (re-exported as `models/customer.py` etc.) |
| `Customer.register / search_taxi / book_taxi / make_payment / view_booking` | `AuthController.register_customer`, `BookingController.search_taxi / book_taxi / view_booking(s)`, `PaymentController.make_payment` |
| `Driver.accept_trip / reject_trip / update_trip_status / view_earnings` | `DriverController` (same names) |
| `Admin.manage_customers / manage_drivers / manage_taxis / manage_bookings / generate_reports` | `AdminController` (same names) |
| `Booking.create_booking / cancel_booking`, `Trip.accept_trip / complete_trip`, `Taxi.update_availability`, `Payment.process_payment / update_payment_status` | `models/booking.py`, `trip.py`, `taxi.py`, `payment.py` (same names) |
| Use-case "Monitor Trips", "Manage Payments", "Generate Reports" | Admin: Trips, Payments, Reports pages |
| Activity diagram flow (validate -> role -> dashboard; book -> fare -> save -> wait -> accept? -> pay) | `AuthController.login`, `app.show_dashboard`, `BookingController.book_taxi`, `DriverController.accept_trip` |

### Design notes - where this goes beyond the ERD (and why)

No relationship in the ERD was removed or re-pointed. These additions were needed for requirements the ERD cannot express:

* `users.is_active` - admin must *activate/deactivate* accounts.
* `drivers.approval_status` (`Pending/Approved/Rejected`) - admin must *approve/reject driver registrations*.
* `payments.transaction_ref` (unique) - payments need a *transaction reference*.
* New table `booking_rejections (booking_id, driver_id)` - several drivers see the same request, so one driver's
  *reject* must hide it only for them (the ERD's one-driver-per-booking column cannot store that).
* New table `activity_logs` - admin must *view system activity*.
* `admin_id` of the class diagram equals `users.user_id` of an `Admin` user (the ERD has no separate admins table).
* `users.phone_number` and `customers.phone_number` both exist in the ERD; the app keeps them in sync.
* The ERD draws the payment relationship from *trips*, but the foreign key listed is `payments.booking_id`; I implemented
  the listed key (trip and booking are 1:1, so the meaning is identical).
* `drivers.availability_status` = `Available/Unavailable`; `taxis.taxi_status` = `Active/Inactive` (the class diagram's
  `Taxi.availability_status` maps to the ERD's `taxi_status`).

## 7. Security

* Passwords: PBKDF2-HMAC-SHA256, 310,000 iterations, random 16-byte salt per user (`users.password_salt`), constant-time
  comparison. Plain-text passwords are never stored or logged. (Standard-library PBKDF2 was chosen over bcrypt so there is
  nothing extra to install; both are acceptable per the brief.)
* Every SQL statement is parameterised (`%s`); no SQL is built from user text -> no SQL injection (tested).
* Role-based access control: each controller method is guarded by `@requires_role(...)` and re-checks that the account is
  still active; dashboards refuse to open for the wrong role. Customers can only read/cancel/pay their *own* bookings.
* Login: identical error for wrong user / wrong password, 5 failed attempts -> 60 s lock-out, failed logins are logged.
* All inputs validated in `services/validation_service.py` (server side of the app) as well as shown inline in the forms.
* Privacy: drivers see only the customer's first name before accepting; phone numbers are shown only after acceptance.
* Credentials only in `.env`; DB errors shown to users never contain credentials. CSV export neutralises spreadsheet formulas.

## 8. Testing

```bash
pip install -r requirements-dev.txt
python -m pytest tests -v
```
Latest run in the build environment: **156 passed** (see `TESTING.md` for the list and the limits of what was verified).
To run the same suite against a **real MySQL server** (recommended once, on your machine):

```bash
# Windows PowerShell:  $env:TAXI_TEST_MYSQL=1 ; python -m pytest tests -v
TAXI_TEST_MYSQL=1 python -m pytest tests -v      # macOS/Linux; uses a throw-away DB "taxi_booking_test"
```

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: pymysql` | activate the venv and `pip install -r requirements.txt` |
| `No module named tkinter` (Linux) | `sudo apt install python3-tk` |
| "MySQL refused the login" | check `DB_USER` / `DB_PASSWORD` in `.env` |
| "database does not exist" | run `python init_db.py` |
| "Cannot connect to the MySQL server" | start the MySQL service; check `DB_HOST` / `DB_PORT` |
| Cannot log in as admin | run `python create_admin.py` |
| Technical details of any error | `logs/app.log` |

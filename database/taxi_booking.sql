-- =============================================================================
--  Taxi Booking System - MySQL 8.0+ schema (database: taxi_booking)
--  Built from the supplied ERD.  Safe to run more than once (IF NOT EXISTS).
--
--  ADDITIONS TO THE ERD (all explained in README.md, section "Design notes"):
--    users.is_active                 activate / deactivate accounts (Admin req.)
--    drivers.approval_status         approve / reject driver registrations
--    payments.transaction_ref        "transaction reference" (Payment req.)
--    booking_rejections  (new table) a driver rejecting a request must hide it
--                                    from that driver only, other drivers can
--                                    still accept it
--    activity_logs       (new table) "View system activity" (Admin req.)
--  No relationship of the ERD was removed or re-pointed.
-- =============================================================================

CREATE DATABASE IF NOT EXISTS taxi_booking
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE taxi_booking;

-- ---------------------------------------------------------------- USERS ------
CREATE TABLE IF NOT EXISTS users (
    user_id        INT AUTO_INCREMENT PRIMARY KEY,
    full_name      VARCHAR(100) NOT NULL,
    username       VARCHAR(50)  NOT NULL,
    email          VARCHAR(100) NOT NULL,
    phone_number   VARCHAR(15)  NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    password_salt  VARCHAR(255) NOT NULL,
    role           ENUM('Customer','Driver','Admin') NOT NULL,
    is_active      TINYINT(1)   NOT NULL DEFAULT 1,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT uq_users_email    UNIQUE (email),
    INDEX idx_users_role (role)
) ENGINE=InnoDB;

-- ------------------------------------------------------------ CUSTOMERS ------
CREATE TABLE IF NOT EXISTS customers (
    customer_id    INT AUTO_INCREMENT PRIMARY KEY,
    user_id        INT NOT NULL,
    phone_number   VARCHAR(15) NOT NULL,
    CONSTRAINT uq_customers_user UNIQUE (user_id),
    CONSTRAINT fk_customers_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- --------------------------------------------------------------- DRIVERS ------
CREATE TABLE IF NOT EXISTS drivers (
    driver_id           INT AUTO_INCREMENT PRIMARY KEY,
    user_id             INT NOT NULL,
    licence_number      VARCHAR(20) NOT NULL,
    availability_status VARCHAR(20) NOT NULL DEFAULT 'Unavailable',
    approval_status     VARCHAR(20) NOT NULL DEFAULT 'Pending',
    CONSTRAINT uq_drivers_user    UNIQUE (user_id),
    CONSTRAINT uq_drivers_licence UNIQUE (licence_number),
    CONSTRAINT chk_drivers_availability
        CHECK (availability_status IN ('Available','Unavailable')),
    CONSTRAINT chk_drivers_approval
        CHECK (approval_status IN ('Pending','Approved','Rejected')),
    INDEX idx_drivers_status (approval_status, availability_status),
    CONSTRAINT fk_drivers_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------- TAXIS ------
CREATE TABLE IF NOT EXISTS taxis (
    taxi_id         INT AUTO_INCREMENT PRIMARY KEY,
    driver_id       INT NOT NULL,
    vehicle_number  VARCHAR(15) NOT NULL,
    taxi_model      VARCHAR(50) NOT NULL,
    taxi_status     VARCHAR(20) NOT NULL DEFAULT 'Active',
    CONSTRAINT uq_taxis_vehicle UNIQUE (vehicle_number),
    CONSTRAINT chk_taxis_status CHECK (taxi_status IN ('Active','Inactive')),
    CONSTRAINT fk_taxis_driver FOREIGN KEY (driver_id)
        REFERENCES drivers (driver_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- -------------------------------------------------------------- BOOKINGS ------
CREATE TABLE IF NOT EXISTS bookings (
    booking_id       INT AUTO_INCREMENT PRIMARY KEY,
    customer_id      INT NOT NULL,
    driver_id        INT NULL,
    taxi_id          INT NULL,
    pickup_location  VARCHAR(100) NOT NULL,
    drop_location    VARCHAR(100) NOT NULL,
    distance_km      DECIMAL(5,2)  NOT NULL,
    fare             DECIMAL(10,2) NOT NULL,
    booking_date     DATETIME      NOT NULL,
    booking_status   VARCHAR(20)   NOT NULL DEFAULT 'Pending',
    CONSTRAINT chk_bookings_distance CHECK (distance_km > 0),
    CONSTRAINT chk_bookings_fare     CHECK (fare >= 0),
    CONSTRAINT chk_bookings_status
        CHECK (booking_status IN ('Pending','Accepted','Arrived','Started','Completed','Cancelled')),
    INDEX idx_bookings_status (booking_status),
    INDEX idx_bookings_customer_date (customer_id, booking_date),
    INDEX idx_bookings_driver (driver_id),
    CONSTRAINT fk_bookings_customer FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_bookings_driver FOREIGN KEY (driver_id)
        REFERENCES drivers (driver_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_bookings_taxi FOREIGN KEY (taxi_id)
        REFERENCES taxis (taxi_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------- TRIPS ------
CREATE TABLE IF NOT EXISTS trips (
    trip_id      INT AUTO_INCREMENT PRIMARY KEY,
    booking_id   INT NOT NULL,
    driver_id    INT NOT NULL,
    start_time   DATETIME NULL,
    end_time     DATETIME NULL,
    trip_status  VARCHAR(20) NOT NULL DEFAULT 'Accepted',
    CONSTRAINT uq_trips_booking UNIQUE (booking_id),
    CONSTRAINT chk_trips_status
        CHECK (trip_status IN ('Accepted','Arrived','Started','Completed','Cancelled')),
    INDEX idx_trips_driver_status (driver_id, trip_status),
    CONSTRAINT fk_trips_booking FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_trips_driver FOREIGN KEY (driver_id)
        REFERENCES drivers (driver_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- -------------------------------------------------------------- PAYMENTS ------
CREATE TABLE IF NOT EXISTS payments (
    payment_id       INT AUTO_INCREMENT PRIMARY KEY,
    booking_id       INT NOT NULL,
    amount           DECIMAL(10,2) NOT NULL,
    payment_method   VARCHAR(30)   NOT NULL DEFAULT 'Cash',
    payment_status   VARCHAR(20)   NOT NULL DEFAULT 'Pending',
    payment_date     DATETIME      NOT NULL,
    transaction_ref  VARCHAR(40)   NOT NULL,
    CONSTRAINT uq_payments_booking UNIQUE (booking_id),
    CONSTRAINT uq_payments_ref     UNIQUE (transaction_ref),
    CONSTRAINT chk_payments_status CHECK (payment_status IN ('Pending','Paid','Failed')),
    CONSTRAINT chk_payments_amount CHECK (amount >= 0),
    INDEX idx_payments_status (payment_status),
    CONSTRAINT fk_payments_booking FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------- BOOKING_REJECTIONS (new) -----
CREATE TABLE IF NOT EXISTS booking_rejections (
    rejection_id  INT AUTO_INCREMENT PRIMARY KEY,
    booking_id    INT NOT NULL,
    driver_id     INT NOT NULL,
    rejected_at   DATETIME NOT NULL,
    CONSTRAINT uq_rejection UNIQUE (booking_id, driver_id),
    CONSTRAINT fk_rejection_booking FOREIGN KEY (booking_id)
        REFERENCES bookings (booking_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_rejection_driver FOREIGN KEY (driver_id)
        REFERENCES drivers (driver_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- --------------------------------------------------- ACTIVITY_LOGS (new) ------
CREATE TABLE IF NOT EXISTS activity_logs (
    log_id      INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT NULL,
    action      VARCHAR(50)  NOT NULL,
    details     VARCHAR(255) NULL,
    created_at  DATETIME     NOT NULL,
    INDEX idx_activity_created (created_at),
    CONSTRAINT fk_activity_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

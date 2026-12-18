from decimal import Decimal

import pytest

from errors import ValidationError
from services.fare_service import calculate_fare, format_money
from services.validation_service import Validator, check


@pytest.mark.parametrize("phone", ["1234567", "9812345678", "123456789"])
def test_phone_valid(phone):
    assert Validator.phone(phone) == phone


@pytest.mark.parametrize("phone", ["123456", "12345678901", "98123abc45", "", "+9779812345",
                                   "981 234 5678", None])
def test_phone_invalid(phone):
    with pytest.raises(ValidationError, match="7 to 10 digits"):
        Validator.phone(phone)


@pytest.mark.parametrize("lic", ["1234567890", "123456789012345"])
def test_licence_valid(lic):
    assert Validator.licence(lic) == lic


@pytest.mark.parametrize("lic", ["123456789", "1234567890123456", "ABC4567890123", "", "12 345 678 90"])
def test_licence_invalid(lic):
    with pytest.raises(ValidationError, match="10 to 15 digits"):
        Validator.licence(lic)


@pytest.mark.parametrize("email", ["a@b.com", "first.last+tag@mail.example.org"])
def test_email_valid_is_lowercased(email):
    assert Validator.email(email.upper()) == email


@pytest.mark.parametrize("email", ["plain", "a@b", "@b.com", "a@.com", "a b@c.com", "a@b..com", ""])
def test_email_invalid(email):
    with pytest.raises(ValidationError):
        Validator.email(email)


@pytest.mark.parametrize("raw,expected", [("15", "15.00"), ("7.5", "7.50"), ("0.005", None),
                                          ("12.345", "12.35"), ("999.99", "999.99")])
def test_distance_valid_and_rounding(raw, expected):
    if expected is None:       # rounds to 0.01
        assert Validator.distance(raw) == Decimal("0.01")
    else:
        assert Validator.distance(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["0", "0.00", "-5", "abc", "", "1e3", "NaN", "inf", "1,5", "1000",
                                 "999.995", None, "5 km"])
def test_distance_invalid(raw):
    with pytest.raises(ValidationError):
        Validator.distance(raw)


@pytest.mark.parametrize("pw", ["short1", "allletters", "12345678", ""])
def test_password_weak(pw):
    with pytest.raises(ValidationError):
        Validator.password(pw)


def test_vehicle_number_normalised():
    assert Validator.vehicle_number("  ba 1  pa 1234 ") == "BA 1 PA 1234"
    with pytest.raises(ValidationError):
        Validator.vehicle_number("A")
    with pytest.raises(ValidationError):
        Validator.vehicle_number("BA<script>")


def test_check_collects_all_errors():
    with pytest.raises(ValidationError) as exc:
        check({"phone": (Validator.phone, "1"), "email": (Validator.email, "x")})
    assert set(exc.value.errors) == {"phone", "email"}


def test_fare_example_from_brief():
    assert calculate_fare("15") == Decimal("600.00")       # 15 km x Rs. 40 = Rs. 600


@pytest.mark.parametrize("km,fare", [("1", "40.00"), ("7.5", "300.00"), ("0.01", "0.40"),
                                     ("999.99", "39999.60"), (Decimal("2.25"), "90.00")])
def test_fare_rate_is_rs_40_per_km(km, fare):
    assert calculate_fare(km) == Decimal(fare)


def test_fare_rejects_invalid_distance():
    with pytest.raises(ValidationError):
        calculate_fare("-3")


def test_format_money():
    assert format_money(Decimal("1234.5")) == "Rs. 1,234.50"

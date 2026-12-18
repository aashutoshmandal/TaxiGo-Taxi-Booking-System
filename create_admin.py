"""Create (or reset the password of) an administrator account.

    python create_admin.py             interactive (recommended)
    python create_admin.py --default   username 'admin', password 'Admin@12345'
                                       (demo only - change it after first login!)

The password is hashed with PBKDF2; no plain-text password is stored.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from database import Database
from errors import AppError
from models.user import User
from services import account_service
from services.validation_service import Validator, check

DEFAULT = dict(full_name="System Administrator", username="admin",
               email="admin@taxigo.local", phone="9800000000", password="Admin@12345")


def ask(prompt: str, default: str = "") -> str:
    value = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return value or default


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Create or reset an admin account.")
    parser.add_argument("--default", action="store_true", help="use the demo credentials")
    args = parser.parse_args(argv)

    if args.default:
        data = dict(DEFAULT)
        print("WARNING: creating the demo admin account (admin / Admin@12345).")
        print("         Log in and change the password immediately.")
    else:
        data = dict(
            full_name=ask("Full name", DEFAULT["full_name"]),
            username=ask("Username", DEFAULT["username"]),
            email=ask("Email", DEFAULT["email"]),
            phone=ask("Phone (7-10 digits)", DEFAULT["phone"]),
        )
        data["password"] = getpass.getpass("Password (min 8 chars, letters + digits): ")
        if data["password"] != getpass.getpass("Repeat password: "):
            print("Passwords do not match.")
            return 1

    db = Database()
    try:
        db.connect()
        existing = User.find_id(db, data["username"])
        if existing:
            row = User.get_row(db, existing)
            if row["role"] != "Admin":
                print(f"Username '{data['username']}' belongs to a {row['role']} account.")
                return 1
            answer = input(f"Admin '{data['username']}' exists. Reset its password? [y/N] ")
            if answer.lower() != "y":
                print("Nothing changed.")
                return 0
            pwd = check({"password": (Validator.password, data["password"])})["password"]
            User.set_password(db, existing, pwd)
            User.set_active(db, existing, True)
            print("Password reset.")
            return 0
        cleaned = account_service.clean_account_fields(data)
        account_service.create_admin(db, cleaned)
        print(f"Admin account '{cleaned['username']}' created. You can now run:  python app.py")
        return 0
    except AppError as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

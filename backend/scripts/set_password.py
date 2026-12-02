#!/usr/bin/env python3
"""
Set or reset the password of an existing account.

Accounts created before passwords existed have none, so they cannot sign in
with email until one is set here (signing in with Google still works).

Usage (from the backend folder):
    python3 scripts/set_password.py you@example.com
"""

import getpass
from datetime import datetime
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import User
from app.security import hash_password

MIN_LENGTH = 8
MAX_LENGTH = 128


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    email = sys.argv[1].strip()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            print(f"No account with the email {email}.")
            return 1

        password = getpass.getpass("New password: ")
        if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
            print(f"The password must be {MIN_LENGTH} to {MAX_LENGTH} characters long.")
            return 1
        if getpass.getpass("Repeat it: ") != password:
            print("The two passwords do not match.")
            return 1

        user.password_hash = hash_password(password)
        # Whoever runs this script controls the server and vouches for the account.
        if user.email_verified_at is None:
            user.email_verified_at = datetime.utcnow()
        db.commit()
        print(f"Password set for {email}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

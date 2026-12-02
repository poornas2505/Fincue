#!/usr/bin/env python3
"""
Re-encrypt stored Plaid access tokens with the current ENCRYPTION_KEY.

How to rotate the key:

1. Generate a new key:            python3 scripts/generate_keys.py
2. In backend/.env, move the old value to ENCRYPTION_KEY_PREVIOUS and put the
   new value in ENCRYPTION_KEY:

       ENCRYPTION_KEY=<new key>
       ENCRYPTION_KEY_PREVIOUS=<old key>

3. Restart the backend and the worker. Old rows still decrypt through
   ENCRYPTION_KEY_PREVIOUS, and new rows are written with the new key.
4. Preview, then re-encrypt:

       python3 scripts/rotate_encryption_key.py            # dry run
       python3 scripts/rotate_encryption_key.py --execute  # write changes

5. When the script reports that nothing is left on an old key, remove
   ENCRYPTION_KEY_PREVIOUS from backend/.env and restart.

Pending collaborator invitations keep working while the old key is listed in
ENCRYPTION_KEY_PREVIOUS. They expire within a day, so no rewrite is needed.
"""

import argparse
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.fernet import InvalidToken

from app.database import SessionLocal
from app.models import Item
from app.security import encryption


def rotate(db, execute: bool) -> dict:
    """Re-encrypt every item token that is not on the current key."""
    counts = {"current": 0, "rotated": 0, "unreadable": 0}
    unreadable_ids = []

    for item in db.query(Item).order_by(Item.created_at).all():
        token_enc = bytes(item.access_token_enc)
        if encryption.uses_current_key(token_enc, item.user_id):
            counts["current"] += 1
            continue
        try:
            plaintext = encryption.decrypt(token_enc, item.user_id)
        except InvalidToken:
            counts["unreadable"] += 1
            unreadable_ids.append(str(item.id))
            continue
        if execute:
            item.access_token_enc = encryption.encrypt(plaintext, item.user_id)
        counts["rotated"] += 1

    if execute:
        db.commit()
    counts["unreadable_ids"] = unreadable_ids
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write the re-encrypted tokens. Without this flag nothing is changed.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        counts = rotate(db, args.execute)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    verb = "Re-encrypted" if args.execute else "Would re-encrypt"
    print(f"Already on the current key: {counts['current']}")
    print(f"{verb}: {counts['rotated']}")
    print(f"Could not be read with any configured key: {counts['unreadable']}")
    for item_id in counts["unreadable_ids"]:
        print(f"  item {item_id}")
    if not args.execute and counts["rotated"]:
        print("\nDry run. Run again with --execute to write the changes.")
    if counts["unreadable"]:
        print(
            "\nSome tokens match none of the configured keys. Keep the old key in "
            "ENCRYPTION_KEY_PREVIOUS until this is resolved, or relink those banks."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

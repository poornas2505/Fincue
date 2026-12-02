"""L1: CSV exports must not let bank-supplied text run as a spreadsheet formula."""
import csv
import io
from datetime import datetime
from decimal import Decimal

import pytest

from app.routers.exports import csv_safe


@pytest.mark.parametrize(
    "value",
    ["=HYPERLINK(\"http://evil.example\")", "+1+1", "-2+3", "@SUM(A1)", "\tcmd", "\rcmd"],
)
def test_formula_like_text_is_quoted(value):
    assert csv_safe(value) == "'" + value


@pytest.mark.parametrize("value", ["Coffee Shop", "AT&T", "", "Shop = Good", "a-b"])
def test_ordinary_text_is_unchanged(value):
    assert csv_safe(value) == value


@pytest.mark.parametrize("value", [-12.5, 0, 3, None, Decimal("-4.20")])
def test_numbers_and_empty_values_are_unchanged(value):
    # Amounts must stay numeric, including negative ones.
    assert csv_safe(value) is value


def test_transactions_export_escapes_merchant_and_keeps_amounts(db, make_user, client_as):
    from app.models import Account, Item, Transaction

    user = make_user()
    other = make_user()
    rows = []
    for txn_id, (owner, merchant) in enumerate(((user, "=cmd|' /C calc'!A0"), (other, "Other Person Shop")), start=1):
        item = Item(user_id=owner.id, institution_id="ins_1", access_token_enc=b"x")
        db.add(item)
        db.flush()
        account = Account(
            item_id=item.id,
            institution_id="ins_1",
            provider_account_id=f"acct-{owner.id}",
            name="@Checking",
            mask="0001",
        )
        db.add(account)
        db.flush()
        db.add(
            Transaction(
                id=txn_id,  # SQLite does not auto-number a BigInteger key
                account_pk=account.id,
                provider_transaction_id=f"txn-{owner.id}",
                posted_at=datetime(2026, 1, 15),
                amount=Decimal("-42.50"),
                currency="USD",
                merchant=merchant,
                category="Shopping",
                is_pending=False,
            )
        )
        rows.append(merchant)
    db.commit()

    response = client_as(user).get("/exports/transactions.csv")
    assert response.status_code == 200
    parsed = list(csv.reader(io.StringIO(response.text)))
    assert parsed[0] == ["Date", "Account", "Merchant", "Category", "Amount", "Currency", "Pending"]
    # Only the caller's own transaction is exported.
    assert len(parsed) == 2
    date, account_name, merchant, category, amount, currency, pending = parsed[1]
    assert merchant == "'=cmd|' /C calc'!A0"
    assert account_name == "'@Checking"
    assert amount == "-42.5"  # a negative amount is a number, not text to escape
    assert (date, category, currency, pending) == ("2026-01-15", "Shopping", "USD", "No")

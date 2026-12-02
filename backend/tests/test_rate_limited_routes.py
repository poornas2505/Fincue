"""The limits attached to sign-in, sign-up and sync, and that normal use is unaffected."""
import uuid

import pytest

from tests.conftest import sign_up
from app.models import Item, User
from app.routers import sync
from app.security import create_access_token

PASSWORD = "correct horse battery"


@pytest.fixture()
def register(client, verification_emails):
    def _register(client, email):
        return sign_up(client, verification_emails, email, PASSWORD)
    return _register


def login(client, email, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_password_guessing_is_cut_off_after_five_tries_a_minute(client, register):
    assert register(client, "user@example.com").status_code == 200
    codes = [login(client, "user@example.com", f"wrong-guess-{n}").status_code for n in range(6)]
    # One of the five was used by the sign-up above.
    assert codes == [401, 401, 401, 401, 429, 429]
    # The right password is refused too until the minute is up.
    blocked = login(client, "user@example.com")
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_normal_sign_up_then_sign_in_still_works(client, register):
    assert register(client, "user@example.com").status_code == 200
    response = login(client, "user@example.com")
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "user@example.com"


def test_signed_in_requests_are_not_limited_by_the_sign_in_allowance(client, register):
    token = register(client, "user@example.com").json()["access_token"]
    for _ in range(6):
        login(client, "user@example.com", "wrong")
    headers = {"Authorization": f"Bearer {token}"}
    assert all(client.get("/auth/me", headers=headers).status_code == 200 for _ in range(10))


@pytest.fixture()
def synced_user(db_session, monkeypatch):
    """A user with one linked item, and a sync service that does not call Plaid."""
    user = User(email="owner@example.com", name="Owner")
    db_session.add(user)
    db_session.flush()
    item = Item(id=uuid.uuid4(), user_id=user.id, plaid_item_id="p", institution_id="ins_1", access_token_enc=b"x", status="active")
    db_session.add(item)
    db_session.commit()

    calls = []

    class FakeTransactionSync:
        def sync_transactions(self, db, item_id, backfill_days):
            calls.append(("transactions", backfill_days))
            return {"item_id": item_id, "added": 1, "modified": 0, "removed": 0, "duration_ms": 1}

    class FakeInvestmentSync:
        def sync_investments(self, db, item_id, force_refresh):
            calls.append(("investments", force_refresh))
            return {"item_id": item_id, "holdings": 1, "inv_txns": 1, "duration_ms": 1}

    monkeypatch.setattr(sync, "transaction_sync_service", FakeTransactionSync())
    monkeypatch.setattr(sync, "investment_sync_service", FakeInvestmentSync())
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
    return {"item_id": str(item.id), "headers": headers, "calls": calls}


def test_sync_still_works_for_a_signed_in_user(client, synced_user):
    body = {"item_id": synced_user["item_id"]}
    transactions = client.post("/sync/transactions", json=body, headers=synced_user["headers"])
    investments = client.post("/sync/investments", json=body, headers=synced_user["headers"])
    assert transactions.status_code == 200 and transactions.json()["added"] == 1
    assert investments.status_code == 200 and investments.json()["added"] == 2
    assert synced_user["calls"] == [("transactions", 90), ("investments", False)]


def test_sync_is_limited_per_user_across_both_routes(client, db_session, synced_user):
    body = {"item_id": synced_user["item_id"]}
    codes = [
        client.post(f"/sync/{kind}", json=body, headers=synced_user["headers"]).status_code
        for kind in ["transactions", "investments"] * 5 + ["transactions"]
    ]
    assert codes == [200] * 10 + [429]
    assert len(synced_user["calls"]) == 10

    # Someone else's allowance is untouched (404 because the item is not theirs).
    other = User(email="other@example.com", name="Other")
    db_session.add(other)
    db_session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(other.id)}"}
    assert client.post("/sync/transactions", json=body, headers=other_headers).status_code == 404


def test_sync_still_requires_sign_in(client, synced_user):
    assert client.post("/sync/transactions", json={"item_id": synced_user["item_id"]}).status_code == 401


@pytest.mark.parametrize("days, status", [(0, 200), (730, 200), (731, 422), (100000, 422), (-1, 422)])
def test_backfill_days_is_capped_at_two_years(client, synced_user, days, status):
    response = client.post(
        "/sync/transactions",
        json={"item_id": synced_user["item_id"], "backfill_days": days},
        headers=synced_user["headers"],
    )
    assert response.status_code == status

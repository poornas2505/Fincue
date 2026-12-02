"""Two-user tests: one user must never reach another user's data.

Covers the trip endpoints (transactions are linked by sequential integer
ID, so the ownership filter is the only thing between users) and the
mortgage account link on properties.
"""
import uuid
from datetime import datetime
from decimal import Decimal

import pytest

from app.models import Account, Balance, Item, Property, Transaction, Trip, User
from app.security import create_access_token
from app.services.insights import insights_service


class Actor:
    """A user with one linked item and one account."""

    def __init__(self, db, label):
        tag = uuid.uuid4().hex[:8]
        self.user = User(email=f"{label}-{tag}@example.com", name=label, state="CA")
        db.add(self.user)
        db.flush()
        self.item = Item(
            user_id=self.user.id, institution_id="ins_test", access_token_enc=b"x"
        )
        db.add(self.item)
        db.flush()
        self.account = Account(
            item_id=self.item.id,
            institution_id="ins_test",
            provider_account_id=f"acct-{tag}",
            name=f"{label} checking",
            type="depository",
        )
        db.add(self.account)
        db.commit()
        self.db = db
        self.headers = {
            "Authorization": f"Bearer {create_access_token(self.user.id)}"
        }

    def add_txn(self, amount, when, category="Travel", is_online=False):
        txn = Transaction(
            account_pk=self.account.id,
            provider_transaction_id=uuid.uuid4().hex,
            posted_at=when,
            amount=Decimal(str(amount)),
            merchant="Test Merchant",
            category=category,
            is_online=is_online,
        )
        self.db.add(txn)
        self.db.commit()
        return txn.id


@pytest.fixture()
def owner(db_session):
    return Actor(db_session, "owner")


@pytest.fixture()
def attacker(db_session):
    return Actor(db_session, "attacker")


def trip_id_of(db, txn_id):
    db.expire_all()
    return db.get(Transaction, txn_id).trip_id


def new_trip_body(txn_ids, start="2031-03-01", end="2031-03-05", name="Trip"):
    return {
        "name": name,
        "location": "Hawaii",
        "start_date": start,
        "end_date": end,
        "transaction_ids": txn_ids,
    }


# --- Trips: isolation -------------------------------------------------------


def test_new_trip_cannot_link_another_users_transaction(client, db_session, owner, attacker):
    victim_txn = owner.add_txn(432.10, datetime(2020, 6, 1, 12))

    response = client.post(
        "/trips/confirm", json=new_trip_body([victim_txn]), headers=attacker.headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["transaction_count"] == 0
    assert body["total_amount"] == 0
    assert trip_id_of(db_session, victim_txn) is None


def test_existing_trip_cannot_link_another_users_transaction(
    client, db_session, owner, attacker
):
    victim_txn = owner.add_txn(77.00, datetime(2020, 6, 1, 12))
    own_txn = attacker.add_txn(10.00, datetime(2031, 3, 2, 12))
    trip = client.post(
        "/trips/confirm", json=new_trip_body([own_txn]), headers=attacker.headers
    ).json()
    assert trip["transaction_count"] == 1

    response = client.post(
        "/trips/confirm",
        json={"existing_trip_id": trip["id"], "transaction_ids": [victim_txn]},
        headers=attacker.headers,
    )

    assert response.status_code == 200
    assert response.json()["transaction_count"] == 1
    assert response.json()["total_amount"] == 10.00
    assert trip_id_of(db_session, victim_txn) is None


def test_cannot_steal_transaction_from_another_users_trip(client, db_session, owner, attacker):
    victim_txn = owner.add_txn(250.00, datetime(2031, 4, 2, 12))
    owner_trip = client.post(
        "/trips/confirm",
        json=new_trip_body([victim_txn], "2031-04-01", "2031-04-05"),
        headers=owner.headers,
    ).json()

    client.post(
        "/trips/confirm", json=new_trip_body([victim_txn]), headers=attacker.headers
    )

    assert str(trip_id_of(db_session, victim_txn)) == owner_trip["id"]


def test_another_users_trip_is_not_reachable(client, db_session, owner, attacker):
    victim_txn = owner.add_txn(90.00, datetime(2031, 5, 2, 12))
    own_txn = attacker.add_txn(5.00, datetime(2020, 1, 1, 12))
    owner_trip = client.post(
        "/trips/confirm",
        json=new_trip_body([victim_txn], "2031-05-01", "2031-05-05"),
        headers=owner.headers,
    ).json()
    trip_url = f"/trips/{owner_trip['id']}"

    listed = client.get("/trips", headers=attacker.headers).json()
    assert owner_trip["id"] not in [t["id"] for t in listed]
    assert (
        client.put(trip_url, json={"name": "x"}, headers=attacker.headers).status_code
        == 404
    )
    assert client.post(f"{trip_url}/relink", headers=attacker.headers).status_code == 404
    assert (
        client.delete(
            f"{trip_url}/transactions/{victim_txn}", headers=attacker.headers
        ).status_code
        == 404
    )
    assert client.delete(trip_url, headers=attacker.headers).status_code == 404
    assert (
        client.post(
            "/trips/confirm",
            json={"existing_trip_id": owner_trip["id"], "transaction_ids": [own_txn]},
            headers=attacker.headers,
        ).status_code
        == 404
    )

    assert str(trip_id_of(db_session, victim_txn)) == owner_trip["id"]
    assert trip_id_of(db_session, own_txn) is None


def test_previously_cross_linked_row_is_not_reported(client, db_session, owner, attacker):
    """Rows cross-linked before the fix must not leak amounts through totals."""
    victim_txn = owner.add_txn(999.99, datetime(2020, 6, 1, 12))
    own_txn = attacker.add_txn(20.00, datetime(2031, 6, 2, 12))
    trip = client.post(
        "/trips/confirm",
        json=new_trip_body([own_txn], "2031-06-01", "2031-06-05"),
        headers=attacker.headers,
    ).json()
    db_session.get(Transaction, victim_txn).trip_id = uuid.UUID(trip["id"])
    db_session.commit()

    listed = client.get("/trips", headers=attacker.headers).json()
    after = client.get(
        "/trips/after-date?after_date=2031-01-01", headers=attacker.headers
    ).json()
    renamed = client.put(
        f"/trips/{trip['id']}", json={"name": "Renamed"}, headers=attacker.headers
    ).json()

    for summary in (
        next(t for t in listed if t["id"] == trip["id"]),
        next(t for t in after if t["id"] == trip["id"]),
        renamed,
    ):
        assert summary["transaction_count"] == 1
        assert summary["total_amount"] == 20.00

    deleted = client.delete(f"/trips/{trip['id']}", headers=attacker.headers)
    assert deleted.status_code == 200
    assert deleted.json()["unlinked_transactions"] == 1
    assert trip_id_of(db_session, victim_txn) is None


# --- Trips: the owner's own flow still works --------------------------------


def test_owner_trip_flow_end_to_end(client, db_session, owner):
    flight = owner.add_txn(300.00, datetime(2031, 7, 1, 9), is_online=True)
    in_store = owner.add_txn(40.00, datetime(2031, 7, 3, 12), category="Shops")
    late = owner.add_txn(15.00, datetime(2031, 7, 8, 12), category="Shops")
    extra = owner.add_txn(60.00, datetime(2031, 9, 1, 12), is_online=True)

    # Create: the named transaction plus in-range in-store spending is linked.
    created = client.post(
        "/trips/confirm",
        json=new_trip_body([flight], "2031-07-01", "2031-07-05", "Summer"),
        headers=owner.headers,
    )
    assert created.status_code == 200
    trip = created.json()
    assert trip["transaction_count"] == 2
    assert trip["total_amount"] == 340.00
    assert trip_id_of(db_session, late) is None
    trip_url = f"/trips/{trip['id']}"

    # Add a transaction to the existing trip.
    added = client.post(
        "/trips/confirm",
        json={"existing_trip_id": trip["id"], "transaction_ids": [extra]},
        headers=owner.headers,
    ).json()
    assert added["id"] == trip["id"]
    assert added["transaction_count"] == 3
    assert added["total_amount"] == 400.00

    # List and after-date both report it.
    listed = client.get("/trips", headers=owner.headers).json()
    assert next(t for t in listed if t["id"] == trip["id"])["total_amount"] == 400.00
    after = client.get(
        "/trips/after-date?after_date=2031-07-01", headers=owner.headers
    ).json()
    assert next(t for t in after if t["id"] == trip["id"])["transaction_count"] == 3

    # Extending the dates pulls in the later in-store transaction.
    updated = client.put(
        trip_url,
        json={"name": "Summer (long)", "end_date": "2031-07-10"},
        headers=owner.headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Summer (long)"
    assert str(trip_id_of(db_session, late)) == trip["id"]

    # Remove one transaction.
    removed = client.delete(f"{trip_url}/transactions/{in_store}", headers=owner.headers)
    assert removed.status_code == 200
    assert trip_id_of(db_session, in_store) is None
    assert str(trip_id_of(db_session, flight)) == trip["id"]

    # Relink rebuilds the trip from its date range: in-range spending comes
    # back, the out-of-range transaction that was added by hand drops off.
    relinked = client.post(f"{trip_url}/relink", headers=owner.headers)
    assert relinked.status_code == 200
    assert relinked.json()["id"] == trip["id"]
    assert relinked.json()["transaction_count"] == 3
    assert relinked.json()["total_amount"] == 355.00
    for txn_id in (flight, in_store, late):
        assert str(trip_id_of(db_session, txn_id)) == trip["id"]
    assert trip_id_of(db_session, extra) is None

    # Relinking again gives the same result.
    again = client.post(f"{trip_url}/relink", headers=owner.headers).json()
    assert again["transaction_count"] == 3

    # Delete unlinks everything.

    deleted = client.delete(trip_url, headers=owner.headers)
    assert deleted.status_code == 200
    for txn_id in (flight, in_store, late, extra):
        assert trip_id_of(db_session, txn_id) is None
    db_session.expire_all()
    assert db_session.get(Trip, uuid.UUID(trip["id"])) is None


# --- Properties: mortgage account -------------------------------------------


def property_body(account_id=None):
    body = {"address": f"{uuid.uuid4().hex[:8]} Test St"}
    if account_id is not None:
        body["mortgage_account_id"] = str(account_id)
    return body


def test_create_property_rejects_another_users_mortgage_account(
    client, db_session, owner, attacker
):
    body = property_body(owner.account.id)

    response = client.post("/properties/", json=body, headers=attacker.headers)

    assert response.status_code == 404
    assert db_session.query(Property).filter(Property.address == body["address"]).count() == 0


def test_update_property_rejects_another_users_mortgage_account(
    client, db_session, owner, attacker
):
    created = client.post(
        "/properties/", json=property_body(), headers=attacker.headers
    ).json()

    response = client.put(
        f"/properties/{created['id']}",
        json={"mortgage_account_id": str(owner.account.id)},
        headers=attacker.headers,
    )

    assert response.status_code == 404
    db_session.expire_all()
    assert db_session.get(Property, uuid.UUID(created["id"])).mortgage_account_id is None


def test_own_mortgage_account_can_be_linked(client, db_session, owner):
    created = client.post(
        "/properties/", json=property_body(owner.account.id), headers=owner.headers
    )
    assert created.status_code == 200
    assert created.json()["mortgage_account_id"] == str(owner.account.id)

    other = client.post("/properties/", json=property_body(), headers=owner.headers).json()
    updated = client.put(
        f"/properties/{other['id']}",
        json={"mortgage_account_id": str(owner.account.id), "mortgage_balance": 1000},
        headers=owner.headers,
    )
    assert updated.status_code == 200
    assert updated.json()["mortgage_account_id"] == str(owner.account.id)


def test_equity_ignores_a_mortgage_account_the_user_does_not_own(db_session, owner, attacker):
    """A property row that already points at a foreign account must not read it."""
    db_session.add(Balance(account_pk=owner.account.id, current=Decimal("-250000.00")))
    for actor in (owner, attacker):
        db_session.add(
            Property(
                user_id=actor.user.id,
                address=f"{uuid.uuid4().hex[:8]} Test St",
                current_value=Decimal("600000.00"),
                mortgage_account_id=owner.account.id,
            )
        )
    db_session.commit()

    owner_equity = insights_service.calculate_property_equity(db_session, owner.user.id)
    attacker_equity = insights_service.calculate_property_equity(db_session, attacker.user.id)

    assert owner_equity["total_mortgage_balance"] == 250000.00
    assert owner_equity["total_equity"] == 350000.00
    assert attacker_equity["total_mortgage_balance"] == 0.0
    assert attacker_equity["total_equity"] == 600000.00

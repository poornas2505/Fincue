"""POST /webhooks/plaid end to end: only genuine Plaid webhooks are logged or queue work."""
import json
import time
import uuid

import pytest

from app.models import EventLog, Item, User
from app.routers import webhooks
from app.services.plaid_webhook_verification import PlaidWebhookVerifier, WebhookKeyUnavailable
from tests.plaid_signing import SigningKey

PLAID_ITEM_ID = "plaid-item-abc"


class Queue:
    """Records what would have been sent to Celery."""

    def __init__(self):
        self.calls = []

    def delay(self, *args, **kwargs):
        self.calls.append(args)


@pytest.fixture()
def key():
    return SigningKey()


@pytest.fixture()
def transactions_queue(monkeypatch):
    queue = Queue()
    monkeypatch.setattr(webhooks, "sync_transactions_task", queue)
    return queue


@pytest.fixture()
def investments_queue(monkeypatch):
    queue = Queue()
    monkeypatch.setattr(webhooks, "sync_investments_task", queue)
    return queue


@pytest.fixture(autouse=True)
def _plaid_keys(monkeypatch, key, transactions_queue, investments_queue):
    """Plaid's key lookup answers from the test key, and nothing reaches Celery."""
    verifier = PlaidWebhookVerifier(
        fetch_key=lambda key_id: key.jwk() if key_id == key.key_id else None
    )
    monkeypatch.setattr(webhooks, "plaid_webhook_verifier", verifier)


@pytest.fixture()
def item(db_session):
    user = User(email="owner@example.com", name="Owner")
    db_session.add(user)
    db_session.flush()
    item = Item(
        id=uuid.uuid4(),
        user_id=user.id,
        plaid_item_id=PLAID_ITEM_ID,
        access_token_enc=b"x",
        institution_id="ins_1",
        status="active",
    )
    db_session.add(item)
    db_session.commit()
    return item


def body_for(webhook_type="TRANSACTIONS", code="DEFAULT_UPDATE", item_id=PLAID_ITEM_ID):
    return json.dumps(
        {"webhook_type": webhook_type, "webhook_code": code, "item_id": item_id}
    ).encode()


def post(client, body, token=None, **headers):
    if token is not None:
        headers["Plaid-Verification"] = token
    headers.setdefault("Content-Type", "application/json")
    return client.post("/webhooks/plaid", content=body, headers=headers)


def logged(db_session):
    return db_session.query(EventLog).count()


# --- genuine webhooks keep working ---

def test_a_signed_webhook_is_logged_and_queues_a_sync(client, db_session, key, item, transactions_queue):
    body = body_for()
    response = post(client, body, key.sign(body))
    assert response.status_code == 200
    assert response.json() == {"acknowledged": True}
    assert transactions_queue.calls == [(str(item.id), 90)]
    event = db_session.query(EventLog).one()
    assert event.event == "webhook_TRANSACTIONS_DEFAULT_UPDATE"
    assert event.payload["item_id"] == PLAID_ITEM_ID


@pytest.mark.parametrize(
    "code, backfill", [("INITIAL_UPDATE", 730), ("HISTORICAL_UPDATE", 730), ("TRANSACTIONS_REMOVED", 0)]
)
def test_transaction_webhook_codes_queue_the_same_work_as_before(
    client, key, item, transactions_queue, code, backfill
):
    body = body_for(code=code)
    assert post(client, body, key.sign(body)).status_code == 200
    assert transactions_queue.calls == [(str(item.id), backfill)]


@pytest.mark.parametrize("webhook_type", ["HOLDINGS", "INVESTMENTS_TRANSACTIONS"])
def test_investment_webhooks_queue_an_investment_sync(
    client, key, item, investments_queue, transactions_queue, webhook_type
):
    body = body_for(webhook_type=webhook_type)
    assert post(client, body, key.sign(body)).status_code == 200
    assert investments_queue.calls == [(str(item.id), False)]
    assert transactions_queue.calls == []


def test_other_signed_webhooks_are_logged_and_acknowledged(client, db_session, key, item, transactions_queue):
    body = body_for(webhook_type="ITEM", code="ERROR")
    assert post(client, body, key.sign(body)).json() == {"acknowledged": True}
    assert logged(db_session) == 1
    assert transactions_queue.calls == []


def test_the_response_does_not_reveal_whether_an_item_exists(client, key, item, transactions_queue):
    known, unknown = body_for(), body_for(item_id="no-such-item")
    no_item = json.dumps({"webhook_type": "TRANSACTIONS", "webhook_code": "DEFAULT_UPDATE"}).encode()
    answers = [post(client, b, key.sign(b)) for b in (known, unknown, no_item)]
    assert [a.status_code for a in answers] == [200, 200, 200]
    assert [a.json() for a in answers] == [{"acknowledged": True}] * 3
    assert len(transactions_queue.calls) == 1


# --- forged webhooks do nothing ---

def test_a_webhook_with_no_signature_is_refused(client, db_session, item, transactions_queue):
    response = post(client, body_for())
    assert response.status_code == 401
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_the_audit_exploit_no_longer_queues_a_backfill(client, db_session, item, transactions_queue):
    """The forged HISTORICAL_UPDATE loop from finding H2."""
    forged = body_for(code="HISTORICAL_UPDATE")
    codes = {post(client, forged, token).status_code for token in (None, "", "abc", "a.b.c")}
    assert codes == {401}
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_a_signature_from_another_key_is_refused(client, db_session, key, item, transactions_queue):
    body = body_for()
    impostor = SigningKey(key_id=key.key_id)
    assert post(client, body, impostor.sign(body)).status_code == 401
    assert post(client, body, SigningKey(key_id="unknown").sign(body)).status_code == 401
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_a_genuine_signature_cannot_be_reused_for_another_body(client, db_session, key, item, transactions_queue):
    token = key.sign(body_for(item_id="some-other-item"))
    assert post(client, body_for(code="HISTORICAL_UPDATE"), token).status_code == 401
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_an_old_webhook_is_refused(client, db_session, key, item, transactions_queue):
    body = body_for()
    assert post(client, body, key.sign(body, iat=int(time.time()) - 600)).status_code == 401
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_a_replayed_webhook_is_acknowledged_but_does_nothing_more(client, db_session, key, item, transactions_queue):
    body = body_for()
    token = key.sign(body)
    assert [post(client, body, token).status_code for _ in range(5)] == [200] * 5
    assert len(transactions_queue.calls) == 1
    assert logged(db_session) == 1


def test_different_webhooks_for_one_item_are_not_treated_as_duplicates(client, key, item, transactions_queue):
    for code in ("INITIAL_UPDATE", "HISTORICAL_UPDATE", "DEFAULT_UPDATE"):
        body = body_for(code=code)
        post(client, body, key.sign(body))
    assert len(transactions_queue.calls) == 3


# --- limits ---

def test_an_oversized_body_is_refused(client, db_session, key):
    body = json.dumps({"webhook_type": "X", "padding": "a" * (webhooks.MAX_WEBHOOK_BODY_BYTES + 1)}).encode()
    assert post(client, body, key.sign(body)).status_code == 413
    assert logged(db_session) == 0


def test_a_signed_body_that_is_not_a_json_object_is_refused(client, db_session, key):
    for body in (b"not json", b"[1, 2, 3]"):
        assert post(client, body, key.sign(body)).status_code == 400
    assert logged(db_session) == 0


def test_a_plaid_outage_gives_a_retryable_error(client, db_session, monkeypatch, key, item, transactions_queue):
    def unreachable(key_id):
        raise WebhookKeyUnavailable("timeout")

    monkeypatch.setattr(webhooks, "plaid_webhook_verifier", PlaidWebhookVerifier(fetch_key=unreachable))
    body = body_for()
    assert post(client, body, key.sign(body)).status_code == 503
    assert logged(db_session) == 0
    assert transactions_queue.calls == []


def test_the_webhook_endpoint_is_rate_limited(client, db_session):
    limit = webhooks.WEBHOOK_REQUESTS_PER_MINUTE
    codes = [post(client, body_for()).status_code for _ in range(limit + 1)]
    assert codes[:limit] == [401] * limit
    assert codes[limit] == 429
    assert logged(db_session) == 0

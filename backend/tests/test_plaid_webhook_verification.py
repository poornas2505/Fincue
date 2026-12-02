"""Plaid-Verification tokens: what is accepted and what is refused."""
import base64
import hashlib
import hmac
import json
import time

import pytest

from app.services.plaid_webhook_verification import (
    KEY_CACHE_SECONDS,
    UNKNOWN_KEY_CACHE_SECONDS,
    PlaidWebhookVerifier,
    WebhookKeyUnavailable,
    WebhookVerificationError,
)
from tests.plaid_signing import SigningKey, b64url

BODY = b'{"webhook_type":"TRANSACTIONS","webhook_code":"DEFAULT_UPDATE","item_id":"item-1"}'


class KeyServer:
    """Stands in for Plaid's /webhook_verification_key/get."""

    def __init__(self, *keys):
        self.keys = {key.key_id: key.jwk() for key in keys}
        self.calls = []

    def __call__(self, key_id):
        self.calls.append(key_id)
        return self.keys.get(key_id)


@pytest.fixture
def key():
    return SigningKey()


@pytest.fixture
def server(key):
    return KeyServer(key)


@pytest.fixture
def verifier(server):
    return PlaidWebhookVerifier(fetch_key=server)


def test_accepts_a_genuine_webhook(verifier, key):
    verifier.verify(key.sign(BODY), BODY)


def test_accepts_a_token_just_inside_the_time_limit(verifier, key):
    verifier.verify(key.sign(BODY, iat=int(time.time()) - 4 * 60), BODY)


@pytest.mark.parametrize("token", [None, "", "not-a-jwt", "a.b", "a.b.c.d", "!!!.???.***"])
def test_refuses_missing_or_malformed_tokens(verifier, token):
    with pytest.raises(WebhookVerificationError):
        verifier.verify(token, BODY)


def test_refuses_an_oversized_token(verifier, server):
    with pytest.raises(WebhookVerificationError):
        verifier.verify("a" * 5000 + ".b.c", BODY)
    assert server.calls == []


def test_refuses_a_changed_body(verifier, key):
    token = key.sign(BODY)
    with pytest.raises(WebhookVerificationError, match="body"):
        verifier.verify(token, BODY.replace(b"item-1", b"item-2"))


def test_refuses_a_token_older_than_five_minutes(verifier, key):
    token = key.sign(BODY, iat=int(time.time()) - 5 * 60 - 5)
    with pytest.raises(WebhookVerificationError, match="old"):
        verifier.verify(token, BODY)


def test_refuses_a_token_dated_in_the_future(verifier, key):
    token = key.sign(BODY, iat=int(time.time()) + 10 * 60)
    with pytest.raises(WebhookVerificationError):
        verifier.verify(token, BODY)


@pytest.mark.parametrize("iat", ["now", None, True])
def test_refuses_a_missing_or_non_numeric_issue_time(verifier, key, iat):
    token = key.sign(BODY, claims={"iat": iat})
    with pytest.raises(WebhookVerificationError):
        verifier.verify(token, BODY)


def test_refuses_a_token_with_no_body_hash(verifier, key):
    token = key.sign(BODY, claims={"request_body_sha256": None})
    with pytest.raises(WebhookVerificationError):
        verifier.verify(token, BODY)


def test_refuses_a_token_signed_by_someone_else(verifier, key):
    impostor = SigningKey(key_id=key.key_id)
    with pytest.raises(WebhookVerificationError, match="signature"):
        verifier.verify(impostor.sign(BODY), BODY)


def test_refuses_edited_claims(verifier, key):
    header, _, signature = key.sign(BODY, iat=int(time.time()) - 3600).split(".")
    fresh_claims = b64url(
        json.dumps(
            {"iat": int(time.time()), "request_body_sha256": hashlib.sha256(BODY).hexdigest()}
        ).encode()
    )
    with pytest.raises(WebhookVerificationError, match="signature"):
        verifier.verify(f"{header}.{fresh_claims}.{signature}", BODY)


def test_refuses_an_unsigned_token(verifier, key):
    header = b64url(json.dumps({"alg": "none", "kid": key.key_id}).encode())
    claims = key.sign(BODY).split(".")[1]
    with pytest.raises(WebhookVerificationError, match="algorithm"):
        verifier.verify(f"{header}.{claims}.", BODY)


def test_refuses_an_hmac_token_keyed_with_the_public_key(verifier, key, server):
    """The classic algorithm-confusion forgery must not work."""
    header = b64url(json.dumps({"alg": "HS256", "kid": key.key_id}).encode())
    claims = key.sign(BODY).split(".")[1]
    secret = json.dumps(server.keys[key.key_id]).encode()
    mac = hmac.new(secret, f"{header}.{claims}".encode(), hashlib.sha256).digest()
    with pytest.raises(WebhookVerificationError, match="algorithm"):
        verifier.verify(f"{header}.{claims}.{b64url(mac)}", BODY)
    assert server.calls == []


def test_refuses_a_token_with_no_key_id(verifier, key):
    with pytest.raises(WebhookVerificationError, match="key id"):
        verifier.verify(key.sign(BODY, header={"kid": None}), BODY)


def test_refuses_a_key_plaid_does_not_know(verifier):
    stranger = SigningKey(key_id="not-plaids")
    with pytest.raises(WebhookVerificationError, match="unknown key"):
        verifier.verify(stranger.sign(BODY), BODY)


def test_refuses_a_key_plaid_has_expired(key):
    verifier = PlaidWebhookVerifier(fetch_key=lambda kid: key.jwk(expired_at=1700000500))
    with pytest.raises(WebhookVerificationError, match="expired"):
        verifier.verify(key.sign(BODY), BODY)


def test_refuses_a_key_of_the_wrong_type(key):
    jwk = dict(key.jwk(), kty="RSA")
    verifier = PlaidWebhookVerifier(fetch_key=lambda kid: jwk)
    with pytest.raises(WebhookVerificationError, match="key type"):
        verifier.verify(key.sign(BODY), BODY)


def test_refuses_a_signature_of_the_wrong_length(verifier, key):
    header, claims, _ = key.sign(BODY).split(".")
    with pytest.raises(WebhookVerificationError, match="signature"):
        verifier.verify(f"{header}.{claims}.{b64url(b'short')}", BODY)


def test_fetches_each_key_once_and_reuses_it(verifier, key, server):
    for _ in range(5):
        verifier.verify(key.sign(BODY), BODY)
    assert server.calls == [key.key_id]


def test_fetches_a_key_again_after_the_cache_time(key, server):
    now = [time.time()]
    verifier = PlaidWebhookVerifier(fetch_key=server, clock=lambda: now[0])
    verifier.verify(key.sign(BODY, iat=int(now[0])), BODY)
    now[0] += KEY_CACHE_SECONDS + 1
    # Plaid has rotated the key out in the meantime.
    server.keys[key.key_id] = key.jwk(expired_at=int(now[0]))
    with pytest.raises(WebhookVerificationError, match="expired"):
        verifier.verify(key.sign(BODY, iat=int(now[0])), BODY)
    assert len(server.calls) == 2


def test_unknown_key_ids_do_not_call_plaid_every_time(server):
    now = [time.time()]
    verifier = PlaidWebhookVerifier(fetch_key=server, clock=lambda: now[0])
    stranger = SigningKey(key_id="junk")
    for _ in range(10):
        with pytest.raises(WebhookVerificationError):
            verifier.verify(stranger.sign(BODY), BODY)
    assert server.calls == ["junk"]

    now[0] += UNKNOWN_KEY_CACHE_SECONDS + 1
    with pytest.raises(WebhookVerificationError):
        verifier.verify(stranger.sign(BODY, iat=int(now[0])), BODY)
    assert server.calls == ["junk", "junk"]


def test_a_plaid_outage_is_reported_as_an_outage_and_not_cached(key):
    attempts = []

    def flaky(key_id):
        attempts.append(key_id)
        if len(attempts) == 1:
            raise WebhookKeyUnavailable("timeout")
        return key.jwk()

    verifier = PlaidWebhookVerifier(fetch_key=flaky)
    with pytest.raises(WebhookKeyUnavailable):
        verifier.verify(key.sign(BODY), BODY)
    verifier.verify(key.sign(BODY), BODY)


def test_matches_a_token_built_independently_with_python_jose(verifier, key):
    """Cross-check against a second JWT implementation, so the test helper
    and the verifier cannot both be wrong in the same way."""
    jose_jwt = pytest.importorskip("jose.jwt")
    from cryptography.hazmat.primitives import serialization

    pem = key._private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    token = jose_jwt.encode(
        {"iat": int(time.time()), "request_body_sha256": hashlib.sha256(BODY).hexdigest()},
        pem,
        algorithm="ES256",
        headers={"kid": key.key_id},
    )
    verifier.verify(token, BODY)
    assert base64.urlsafe_b64decode(token.split(".")[0] + "==")


# --- fetching the key through the Plaid SDK ---

def _sdk_key_response(jwk):
    from plaid.model.jwk_public_key import JWKPublicKey
    from plaid.model.webhook_verification_key_get_response import (
        WebhookVerificationKeyGetResponse,
    )

    return WebhookVerificationKeyGetResponse(key=JWKPublicKey(**jwk), request_id="req-1")


def test_a_key_returned_by_the_plaid_sdk_verifies_a_webhook(monkeypatch, key):
    from app.plaid_client import plaid_client
    from app.services import plaid_webhook_verification as module

    requests = []

    def fake_get(request):
        requests.append(request)
        return _sdk_key_response(key.jwk())

    monkeypatch.setattr(plaid_client.client, "webhook_verification_key_get", fake_get)
    verifier = PlaidWebhookVerifier(fetch_key=module._fetch_key_from_plaid)
    verifier.verify(key.sign(BODY), BODY)
    assert requests[0].key_id == key.key_id


def test_an_expired_key_returned_by_the_plaid_sdk_is_refused(monkeypatch, key):
    from app.plaid_client import plaid_client
    from app.services import plaid_webhook_verification as module

    monkeypatch.setattr(
        plaid_client.client,
        "webhook_verification_key_get",
        lambda request: _sdk_key_response(key.jwk(expired_at=1700000500)),
    )
    verifier = PlaidWebhookVerifier(fetch_key=module._fetch_key_from_plaid)
    with pytest.raises(WebhookVerificationError, match="expired"):
        verifier.verify(key.sign(BODY), BODY)


@pytest.mark.parametrize("status, outcome", [(400, None), (404, None), (500, "outage"), (None, "outage")])
def test_plaid_api_errors_are_sorted_into_unknown_key_or_outage(monkeypatch, status, outcome):
    import plaid

    from app.plaid_client import plaid_client
    from app.services import plaid_webhook_verification as module

    def failing(request):
        raise plaid.ApiException(status=status, reason="x")

    monkeypatch.setattr(plaid_client.client, "webhook_verification_key_get", failing)
    if outcome == "outage":
        with pytest.raises(WebhookKeyUnavailable):
            module._fetch_key_from_plaid("kid")
    else:
        assert module._fetch_key_from_plaid("kid") is None


def test_a_network_failure_reaching_plaid_is_an_outage(monkeypatch):
    from app.plaid_client import plaid_client
    from app.services import plaid_webhook_verification as module

    def failing(request):
        raise ConnectionError("no route")

    monkeypatch.setattr(plaid_client.client, "webhook_verification_key_get", failing)
    with pytest.raises(WebhookKeyUnavailable):
        module._fetch_key_from_plaid("kid")

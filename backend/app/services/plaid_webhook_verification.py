"""Verify that a webhook really came from Plaid.

Plaid signs every webhook with an ES256 JWT in the ``Plaid-Verification``
header. The JWT carries the SHA-256 of the request body, so a valid signature
plus a matching hash proves both the sender and the content.

See https://plaid.com/docs/api/webhooks/webhook-verification/
"""
import base64
import binascii
import hashlib
import hmac
import json
import threading
import time
from typing import Any, Callable, Dict, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

# A webhook older than this is rejected, which limits replay of a captured request.
MAX_TOKEN_AGE_SECONDS = 5 * 60
# Allowance for the clock on this computer running slightly behind Plaid's.
CLOCK_SKEW_SECONDS = 30
# A known key is fetched again after this long, so a key Plaid has expired stops being trusted.
KEY_CACHE_SECONDS = 60 * 60
# An unknown key id is remembered briefly, so junk tokens cannot make us call Plaid in a loop.
UNKNOWN_KEY_CACHE_SECONDS = 60
MAX_CACHED_KEYS = 32
# Real Plaid tokens are a few hundred bytes.
MAX_TOKEN_LENGTH = 4096

_P256_COORDINATE_BYTES = 32


class WebhookVerificationError(Exception):
    """The webhook could not be shown to come from Plaid."""


class WebhookKeyUnavailable(Exception):
    """Plaid could not be reached to fetch the verification key."""


def _b64url_decode(value: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError) as exc:
        raise WebhookVerificationError("malformed token") from exc


def _json_segment(value: str) -> Dict[str, Any]:
    try:
        parsed = json.loads(_b64url_decode(value))
    except (ValueError, UnicodeDecodeError) as exc:
        raise WebhookVerificationError("malformed token") from exc
    if not isinstance(parsed, dict):
        raise WebhookVerificationError("malformed token")
    return parsed


def _fetch_key_from_plaid(key_id: str) -> Optional[Dict[str, Any]]:
    """Ask Plaid for the public key with this id. None means Plaid does not know it."""
    import plaid
    from plaid.model.webhook_verification_key_get_request import (
        WebhookVerificationKeyGetRequest,
    )

    from app.plaid_client import plaid_client

    try:
        response = plaid_client.client.webhook_verification_key_get(
            WebhookVerificationKeyGetRequest(key_id=key_id)
        )
    except plaid.ApiException as exc:
        # 4xx means the key id is not one of Plaid's. Anything else is an outage.
        if exc.status is not None and 400 <= exc.status < 500:
            return None
        raise WebhookKeyUnavailable(str(exc.status)) from exc
    except Exception as exc:  # network failure, timeout
        raise WebhookKeyUnavailable(type(exc).__name__) from exc

    key = response["key"]
    return key.to_dict() if hasattr(key, "to_dict") else dict(key)


class PlaidWebhookVerifier:
    """Checks ``Plaid-Verification`` tokens and caches Plaid's public keys by key id."""

    def __init__(
        self,
        fetch_key: Callable[[str], Optional[Dict[str, Any]]] = _fetch_key_from_plaid,
        clock: Callable[[], float] = time.time,
    ):
        self._fetch_key = fetch_key
        self._clock = clock
        self._lock = threading.Lock()
        # key id -> (time fetched, key or None when Plaid does not know the id)
        self._keys: Dict[str, tuple] = {}

    def verify(self, token: Optional[str], body: bytes) -> None:
        """Raise WebhookVerificationError unless ``token`` is Plaid's signature for ``body``."""
        if not token or len(token) > MAX_TOKEN_LENGTH:
            raise WebhookVerificationError("missing or oversized token")

        parts = token.strip().split(".")
        if len(parts) != 3:
            raise WebhookVerificationError("malformed token")
        header_b64, claims_b64, signature_b64 = parts

        header = _json_segment(header_b64)
        # Only ES256 is accepted. This also rules out "none" and HMAC tokens.
        if header.get("alg") != "ES256":
            raise WebhookVerificationError("unexpected algorithm")
        key_id = header.get("kid")
        if not isinstance(key_id, str) or not key_id or len(key_id) > 128:
            raise WebhookVerificationError("missing key id")

        public_key = self._public_key(key_id)

        signature = _b64url_decode(signature_b64)
        if len(signature) != 2 * _P256_COORDINATE_BYTES:
            raise WebhookVerificationError("bad signature")
        der_signature = encode_dss_signature(
            int.from_bytes(signature[:_P256_COORDINATE_BYTES], "big"),
            int.from_bytes(signature[_P256_COORDINATE_BYTES:], "big"),
        )
        try:
            public_key.verify(
                der_signature,
                f"{header_b64}.{claims_b64}".encode("ascii", "replace"),
                ec.ECDSA(hashes.SHA256()),
            )
        except InvalidSignature as exc:
            raise WebhookVerificationError("bad signature") from exc

        # The claims are only read once the signature has been checked.
        claims = _json_segment(claims_b64)

        issued_at = claims.get("iat")
        if isinstance(issued_at, bool) or not isinstance(issued_at, (int, float)):
            raise WebhookVerificationError("missing issue time")
        age = self._clock() - issued_at
        if age > MAX_TOKEN_AGE_SECONDS or age < -CLOCK_SKEW_SECONDS:
            raise WebhookVerificationError("token too old")

        claimed_hash = claims.get("request_body_sha256")
        if not isinstance(claimed_hash, str):
            raise WebhookVerificationError("missing body hash")
        actual_hash = hashlib.sha256(body).hexdigest()
        if not hmac.compare_digest(claimed_hash.encode("utf-8"), actual_hash.encode("ascii")):
            raise WebhookVerificationError("body does not match signature")

    def _public_key(self, key_id: str) -> ec.EllipticCurvePublicKey:
        jwk = self._cached_key(key_id)
        if jwk is None:
            raise WebhookVerificationError("unknown key")
        # Plaid sets expired_at when it rotates a key out.
        if jwk.get("expired_at") is not None:
            raise WebhookVerificationError("expired key")
        if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
            raise WebhookVerificationError("unexpected key type")
        try:
            numbers = ec.EllipticCurvePublicNumbers(
                int.from_bytes(_b64url_decode(jwk["x"]), "big"),
                int.from_bytes(_b64url_decode(jwk["y"]), "big"),
                ec.SECP256R1(),
            )
            return numbers.public_key()
        except (KeyError, TypeError, ValueError) as exc:
            raise WebhookVerificationError("unusable key") from exc

    def _cached_key(self, key_id: str) -> Optional[Dict[str, Any]]:
        now = self._clock()
        with self._lock:
            cached = self._keys.get(key_id)
        if cached is not None:
            fetched_at, jwk = cached
            lifetime = KEY_CACHE_SECONDS if jwk is not None else UNKNOWN_KEY_CACHE_SECONDS
            if 0 <= now - fetched_at < lifetime:
                return jwk

        jwk = self._fetch_key(key_id)

        with self._lock:
            if key_id not in self._keys and len(self._keys) >= MAX_CACHED_KEYS:
                oldest = min(self._keys, key=lambda k: self._keys[k][0])
                del self._keys[oldest]
            self._keys[key_id] = (now, jwk)
        return jwk


plaid_webhook_verifier = PlaidWebhookVerifier()

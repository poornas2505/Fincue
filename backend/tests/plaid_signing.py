"""Builds signed Plaid-Verification tokens for tests, the way Plaid does."""
import base64
import hashlib
import json
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class SigningKey:
    """A P-256 key pair standing in for one of Plaid's webhook keys."""

    def __init__(self, key_id: str = "test-key-1"):
        self.key_id = key_id
        self._private = ec.generate_private_key(ec.SECP256R1())

    def jwk(self, expired_at=None) -> dict:
        numbers = self._private.public_key().public_numbers()
        return {
            "alg": "ES256",
            "crv": "P-256",
            "kid": self.key_id,
            "kty": "EC",
            "use": "sig",
            "x": b64url(numbers.x.to_bytes(32, "big")),
            "y": b64url(numbers.y.to_bytes(32, "big")),
            "created_at": 1700000000,
            "expired_at": expired_at,
        }

    def sign(self, body: bytes, *, iat=None, header=None, claims=None) -> str:
        """Return a token for ``body``. ``header`` and ``claims`` override the defaults."""
        full_header = {"alg": "ES256", "kid": self.key_id, "typ": "JWT"}
        full_header.update(header or {})
        full_claims = {
            "iat": int(time.time()) if iat is None else iat,
            "request_body_sha256": hashlib.sha256(body).hexdigest(),
        }
        full_claims.update(claims or {})
        signing_input = (
            b64url(json.dumps(full_header).encode())
            + "."
            + b64url(json.dumps(full_claims).encode())
        )
        r, s = decode_dss_signature(
            self._private.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256()))
        )
        return signing_input + "." + b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))

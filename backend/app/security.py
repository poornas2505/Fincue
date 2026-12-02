"""Security utilities for encryption and JWT handling."""
import base64
import hashlib
import hmac
import secrets
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from jose import JWTError, jwt
from datetime import datetime, timedelta
from typing import Optional, Tuple
from uuid import UUID

from app.config import settings


class Encryption:
    """
    Per-user encryption for sensitive data.
    
    Uses key derivation to create unique encryption keys per user:
    - Master key (from .env) + User ID → User-specific key
    - Each user's data encrypted with their own derived key
    - Provides user-level data isolation for security and compliance
    """
    
    def __init__(self):
        # Master key from environment (application-level secret)
        master_key = settings.encryption_key.encode() if isinstance(settings.encryption_key, str) else settings.encryption_key
        self.master_key = master_key
    
    def _derive_user_key(self, user_id: UUID) -> bytes:
        """
        Derive a unique encryption key for a specific user.
        
        Uses PBKDF2 (Password-Based Key Derivation Function 2) with:
        - Master key as the password
        - User ID as the salt (deterministic)
        - 100,000 iterations for security
        
        This ensures:
        - Same user always gets the same key (deterministic)
        - Different users get different keys (isolation)
        - Key derivation is computationally expensive (prevents brute force)
        """
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,  # 32 bytes = 256 bits
            salt=user_id.bytes,  # User ID as salt (deterministic per user)
            iterations=100000,  # High iteration count for security
        )
        key = base64.urlsafe_b64encode(kdf.derive(self.master_key))
        return key
    
    def encrypt(self, data: str, user_id: UUID) -> bytes:
        """
        Encrypt data for a specific user.
        
        Args:
            data: Plaintext string to encrypt
            user_id: UUID of the user (used to derive encryption key)
        
        Returns:
            Encrypted bytes (can be stored in database)
        """
        user_key = self._derive_user_key(user_id)
        cipher = Fernet(user_key)
        return cipher.encrypt(data.encode())
    
    def decrypt(self, encrypted_data: bytes, user_id: UUID) -> str:
        """
        Decrypt data for a specific user using per-user encryption.
        
        Args:
            encrypted_data: Encrypted bytes from database
            user_id: UUID of the user (must match the user who encrypted it)
        
        Returns:
            Decrypted plaintext string
        
        Raises:
            InvalidToken: If user_id doesn't match or data is corrupted
        """
        user_key = self._derive_user_key(user_id)
        cipher = Fernet(user_key)
        return cipher.decrypt(encrypted_data).decode()


encryption = Encryption()


# Password hashing. scrypt from the standard library, so no extra dependency.
# Stored format: scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>
_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_SCRYPT_DKLEN
    )


def hash_password(password: str) -> str:
    """Hash a password with a fresh random salt."""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    return "$".join([
        "scrypt",
        str(_SCRYPT_N),
        str(_SCRYPT_R),
        str(_SCRYPT_P),
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    ])


# Checked when the account is missing or has no password, so a failed login
# costs the same time whether or not the email exists.
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    """Check a password against a stored hash. False for a missing or malformed hash."""
    try:
        scheme, n, r, p, salt_b64, digest_b64 = (password_hash or _DUMMY_PASSWORD_HASH).split("$")
        if scheme != "scrypt":
            raise ValueError("unknown scheme")
        expected = base64.b64decode(digest_b64)
        actual = _scrypt(password, base64.b64decode(salt_b64), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected) and bool(password_hash)


# Access tokens. HS256 is fixed here on purpose: the algorithm must never come
# from the environment or from the token itself.
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "beewise"
JWT_AUDIENCE = "beewise-api"


def create_access_token(
    user_id: UUID,
    token_version: int = 0,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a short-lived JWT access token.

    token_version is the user's current User.token_version. Bumping that column
    (sign-out) makes every token issued before it invalid.
    """
    now = datetime.utcnow()
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_minutes))
    to_encode = {
        "sub": str(user_id),
        "ver": int(token_version or 0),
        "iat": now,
        "exp": expire,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    return jwt.encode(to_encode, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def decode_access_claims(token: str) -> Optional[Tuple[UUID, int]]:
    """Decode a JWT and return (user_id, token_version), or None if it is not valid."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
            options={
                "require_exp": True,
                "require_iat": True,
                "require_sub": True,
                "require_aud": True,
                "require_iss": True,
            },
        )
        return UUID(payload["sub"]), int(payload["ver"])
    except (JWTError, KeyError, ValueError, TypeError):
        return None


def decode_access_token(token: str) -> Optional[UUID]:
    """Decode a JWT and return the user id only. Callers that authenticate a
    request must use decode_access_claims and compare the token version."""
    claims = decode_access_claims(token)
    return claims[0] if claims else None


# Opaque random secrets (refresh tokens, one-time sign-in codes). Only the
# SHA-256 hash is stored, so a database read does not yield usable secrets.
def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

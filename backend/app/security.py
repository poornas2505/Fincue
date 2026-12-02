"""Security utilities for encryption and JWT handling."""
import base64
import hashlib
import hmac
import secrets
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import jwt
from jwt.exceptions import PyJWTError
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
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
        # Keys that were the master key before a rotation. New data is never
        # written with these. They only let old rows be read until
        # scripts/rotate_encryption_key.py has re-encrypted them.
        self.previous_master_keys: List[bytes] = [
            key.strip().encode()
            for key in (settings.encryption_key_previous or "").split(",")
            if key.strip()
        ]
    
    def _derive_user_key(self, user_id: UUID, master_key: Optional[bytes] = None) -> bytes:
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
        key = base64.urlsafe_b64encode(kdf.derive(master_key or self.master_key))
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
        try:
            return cipher.decrypt(encrypted_data).decode()
        except InvalidToken:
            # Written before a key rotation: try the older keys, newest first.
            for previous_key in self.previous_master_keys:
                old_cipher = Fernet(self._derive_user_key(user_id, previous_key))
                try:
                    return old_cipher.decrypt(encrypted_data).decode()
                except InvalidToken:
                    continue
            raise

    def uses_current_key(self, encrypted_data: bytes, user_id: UUID) -> bool:
        """True when the data was encrypted with the current master key."""
        cipher = Fernet(self._derive_user_key(user_id))
        try:
            cipher.decrypt(encrypted_data)
            return True
        except InvalidToken:
            return False

    def _invitation_hash(self, value: str, master_key: bytes) -> str:
        key = hashlib.sha256(b"beewise-invitation-v1:" + master_key).digest()
        return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()

    def hash_invitation_secret(self, value: str) -> str:
        """
        One-way keyed hash of an invitation token or code, for storage.

        The database keeps only this hash, so reading the table does not let
        someone accept a pending invitation. The hash is keyed with the master
        key because a 6-digit code alone has too few values to hide with a
        plain hash.
        """
        return self._invitation_hash(value, self.master_key)

    def invitation_secret_hashes(self, value: str) -> List[str]:
        """Hashes to match a submitted token or code against, current key first."""
        return [
            self._invitation_hash(value, key)
            for key in [self.master_key, *self.previous_master_keys]
        ]


encryption = Encryption()


# Password hashing. scrypt from the standard library, so no extra dependency.
# Stored format: scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>
# The cost is stored with each hash, so raising it here keeps old hashes
# working. They are replaced at the owner's next sign-in (password_needs_rehash).
# N=2**17 with r=8 uses about 128 MB for a fraction of a second per check.
_SCRYPT_N = 2 ** 17
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
# Refuse stored costs above this, so a corrupted row cannot ask for huge memory.
_SCRYPT_MAX_N = 2 ** 20


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    if n > _SCRYPT_MAX_N or r > 32 or p > 16:
        raise ValueError("scrypt cost out of range")
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=_SCRYPT_DKLEN,
        # scrypt needs about 128 * n * r bytes. OpenSSL's default cap is 32 MB.
        maxmem=128 * n * r * (p + 1) + 1024 * 1024,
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


def password_needs_rehash(password_hash: Optional[str]) -> bool:
    """True when a stored hash was made with a lower cost than the current one."""
    try:
        scheme, n, r, p, _salt, _digest = (password_hash or "").split("$")
        return scheme != "scrypt" or (int(n), int(r), int(p)) != (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    except ValueError:
        return False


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
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
        return UUID(payload["sub"]), int(payload["ver"])
    except (PyJWTError, KeyError, ValueError, TypeError):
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

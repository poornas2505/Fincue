"""Security utilities for encryption and JWT handling."""
import base64
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from jose import JWTError, jwt
from datetime import datetime, timedelta
from typing import Optional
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


def create_access_token(user_id: UUID, expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT access token."""
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(days=7)
    
    to_encode = {
        "sub": str(user_id),
        "exp": expire
    }
    encoded_jwt = jwt.encode(to_encode, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return encoded_jwt


def decode_access_token(token: str) -> Optional[UUID]:
    """Decode JWT and return user_id."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id: str = payload.get("sub")
        if user_id is None:
            return None
        return UUID(user_id)
    except JWTError:
        return None


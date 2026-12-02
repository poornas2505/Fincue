#!/usr/bin/env python3
"""Generate encryption and JWT keys for BeeWise."""

from cryptography.fernet import Fernet
import secrets

print("=== BeeWise Security Keys Generator ===\n")

# Generate Fernet encryption key
encryption_key = Fernet.generate_key().decode()
print("ENCRYPTION_KEY (copy to .env):")
print(encryption_key)
print()

# Generate JWT secret
jwt_secret = secrets.token_urlsafe(32)
print("JWT_SECRET (copy to .env):")
print(jwt_secret)
print()

print("Add these to your backend/.env file:")
print(f"ENCRYPTION_KEY={encryption_key}")
print(f"JWT_SECRET={jwt_secret}")


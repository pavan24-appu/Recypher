"""Argon2id password hashing.

argon2-cffi draws a fresh 16-byte salt from ``os.urandom`` for every hash, so every
user (and every password change) gets its own cryptographic salt. The salt and the
cost parameters are embedded in the PHC-format string stored in ``users.password_hash``.
"""
from __future__ import annotations

import re

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# OWASP 2024+ guidance for Argon2id: m=64 MiB, t=3, p=4 comfortably exceeds the minimum.
_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=64 * 1024,  # KiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Used to equalise timing when the account does not exist (prevents user enumeration).
_DUMMY_HASH = _hasher.hash("recypher-dummy-password-for-timing-equalisation")

_COMMON = {
    "password1234", "123456789012", "qwertyuiopas", "letmein12345", "welcome12345",
    "recypher1234", "administrator", "password@123", "iloveyou1234",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Constant-shape verification; returns False for unknown users too."""
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def password_policy_errors(password: str, email: str) -> list[str]:
    errors: list[str] = []
    if len(password) < 12:
        errors.append("Password must be at least 12 characters.")
    if len(password) > 256:
        errors.append("Password must be at most 256 characters.")
    if password.lower() in _COMMON:
        errors.append("Password is too common.")
    local = email.split("@", 1)[0].lower()
    if len(local) >= 4 and local in password.lower():
        errors.append("Password must not contain your email name.")
    if len(set(password)) < 6:
        errors.append("Password has too few distinct characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[^A-Za-z]", password):
        errors.append("Use a mix of letters and numbers or symbols.")
    return errors

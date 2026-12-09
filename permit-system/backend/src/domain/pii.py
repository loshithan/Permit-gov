"""PII helpers: salted hashing, masking, and Fernet envelope-style encryption (Constitution IV)."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from ..config import get_settings


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(get_settings().pii_key.encode()).digest())
    return Fernet(key)


def encrypt(value: str | None) -> str | None:
    return None if value is None else _fernet().encrypt(value.encode()).decode()


def decrypt(token: str | None) -> str | None:
    return None if token is None else _fernet().decrypt(token.encode()).decode()


def salted_hash(value: str) -> str:
    return hashlib.sha256((get_settings().pii_salt + value.strip().upper()).encode()).hexdigest()


def mask_nic(nic: str) -> str:
    nic = nic.strip()
    return "****" + nic[-5:] if len(nic) > 5 else "****"

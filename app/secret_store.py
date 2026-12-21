"""Authenticated encryption for third-party credentials stored in PostgreSQL."""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken


class SecretStoreError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.getenv("APP_ENCRYPTION_KEY", "").strip()
    if not key:
        raise SecretStoreError("APP_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise SecretStoreError("APP_ENCRYPTION_KEY must be a Fernet URL-safe base64 key.") from exc


def encrypt_secret(value: str) -> str:
    if not value:
        raise SecretStoreError("Secret cannot be empty.")
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise SecretStoreError("Stored integration secret cannot be decrypted; check APP_ENCRYPTION_KEY.") from exc

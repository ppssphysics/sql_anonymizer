"""Encryption of sensitive blobs at rest (mappings, anonymized SQL, job labels).

Fernet (AES-128-CBC + HMAC-SHA256, authenticated). ``DATA_ENCRYPTION_KEY`` holds one or more
comma-separated keys: the first one encrypts, all of them decrypt, so keys can be rotated by
putting a new key first. The key never lives in the database: a database dump alone reveals
nothing.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class CryptoError(ValueError):
    """Bad key configuration or undecryptable data. Messages never contain key material."""


def _parse(keys: str) -> list[Fernet]:
    parts = [k.strip() for k in keys.split(",") if k.strip()]
    if not parts:
        raise CryptoError("DATA_ENCRYPTION_KEY is empty.")
    fernets = []
    for i, key in enumerate(parts, start=1):
        try:
            fernets.append(Fernet(key.encode()))
        except (ValueError, TypeError):
            raise CryptoError(
                f"DATA_ENCRYPTION_KEY: key #{i} is not a valid Fernet key (32 url-safe "
                "base64-encoded bytes)."
            ) from None
    return fernets


def validate_keys(keys: str) -> None:
    _parse(keys)


class Cipher:
    def __init__(self, keys: str) -> None:
        self._f = MultiFernet(_parse(keys))

    def encrypt(self, data: bytes) -> bytes:
        return self._f.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        try:
            return self._f.decrypt(token)
        except InvalidToken:
            raise CryptoError("Stored data could not be decrypted with the configured key(s).") from None

    def encrypt_text(self, text: str) -> bytes:
        return self.encrypt(text.encode("utf-8"))

    def decrypt_text(self, token: bytes) -> str:
        return self.decrypt(token).decode("utf-8")

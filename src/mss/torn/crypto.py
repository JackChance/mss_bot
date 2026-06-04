"""Symmetric encryption for API keys stored at rest.

Registered worker keys are custom-scoped (small blast radius), but they are still
secrets, so we never persist them in plaintext. We use Fernet (AES-128-CBC +
HMAC) with a master secret supplied via ``MSS_KEY_ENCRYPTION_SECRET``.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

__all__ = ["KeyCipher", "InvalidToken"]


class KeyCipher:
    """Encrypts/decrypts Torn API keys for storage."""

    def __init__(self, secret: str) -> None:
        # Fernet validates the key is 32 url-safe base64 bytes; surface a clear
        # error early if the operator pasted something malformed.
        self._fernet = Fernet(secret.encode() if isinstance(secret, str) else secret)

    def encrypt(self, api_key: str) -> str:
        return self._fernet.encrypt(api_key.encode()).decode()

    def decrypt(self, token: str) -> str:
        return self._fernet.decrypt(token.encode()).decode()

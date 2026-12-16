"""AES-256-GCM credential encryption vault (KMS/master-key backed)."""

from __future__ import annotations

import base64
import os
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


class CryptoVaultError(Exception):
    """Raised on encryption/decryption failure or ciphertext tampering."""


class CryptoVault:
    """
    Encrypts BYOK LLM keys, Jira API tokens, and Google OAuth refresh tokens at rest
    using AES-256-GCM with a unique random 96-bit nonce per record.

    Wire format: `<key_version>:<base64(nonce[12] + ciphertext + tag[16])>`
    """

    NONCE_BYTES = 12
    KEY_BYTES = 32

    def __init__(self, master_key_b64: str | None = None, key_version: str | None = None) -> None:
        settings = get_settings()
        raw_b64 = master_key_b64 or settings.master_encryption_key.get_secret_value()
        self.key_version = key_version or settings.master_encryption_key_version

        try:
            key_bytes = base64.urlsafe_b64decode(raw_b64.encode("ascii"))
        except Exception as exc:
            raise CryptoVaultError("Invalid base64 master encryption key") from exc

        if len(key_bytes) != self.KEY_BYTES:
            raise CryptoVaultError(
                f"AES-256-GCM requires a {self.KEY_BYTES}-byte master key, got {len(key_bytes)} bytes"
            )

        self._aesgcm = AESGCM(key_bytes)

    def encrypt(self, plaintext: str, aad: str | None = None) -> str:
        if not plaintext:
            raise CryptoVaultError("Plaintext secret must be non-empty")
        nonce = os.urandom(self.NONCE_BYTES)
        aad_bytes = aad.encode("utf-8") if aad else None
        ciphertext = self._aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad_bytes)
        blob = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{self.key_version}:{blob}"

    def decrypt(self, encrypted_value: str, aad: str | None = None) -> str:
        try:
            version, blob = encrypted_value.split(":", 1)
            if not version or not blob:
                raise ValueError("Malformed encrypted payload")
            raw = base64.urlsafe_b64decode(blob.encode("ascii"))
            if len(raw) <= self.NONCE_BYTES + 16:
                raise ValueError("Encrypted payload too short")
            nonce, ciphertext = raw[: self.NONCE_BYTES], raw[self.NONCE_BYTES :]
            aad_bytes = aad.encode("utf-8") if aad else None
            plaintext_bytes = self._aesgcm.decrypt(nonce, ciphertext, aad_bytes)
            return plaintext_bytes.decode("utf-8")
        except (InvalidTag, ValueError, UnicodeDecodeError) as exc:
            raise CryptoVaultError("Decryption failed: invalid or tampered ciphertext") from exc

    @staticmethod
    def mask_secret(secret: str) -> str:
        """Return a safe display preview (never the raw secret)."""
        cleaned = secret.strip()
        if len(cleaned) <= 8:
            return "••••••••"
        return f"{cleaned[:4]}••••••••{cleaned[-4:]}"

"""Unit tests for CryptoVault (AES-256-GCM) and secret-redacting JSON logging."""

from __future__ import annotations

import base64
import json
import logging
import os
import pytest

from app.core.logging import JsonLogFormatter, SecretRedactionFilter, redact_secrets
from app.core.security import CryptoVault, CryptoVaultError


def _random_key_b64() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


def test_encrypt_decrypt_roundtrip_and_unique_nonces() -> None:
    vault = CryptoVault(master_key_b64=_random_key_b64(), key_version="v1")
    secret = "sk-ant-api03-super-secret-key-987654321"

    ct1 = vault.encrypt(secret, aad="user-1:claude")
    ct2 = vault.encrypt(secret, aad="user-1:claude")

    assert ct1 != ct2  # random 96-bit nonce produces distinct ciphertexts
    assert ct1.startswith("v1:")
    assert secret not in ct1
    assert vault.decrypt(ct1, aad="user-1:claude") == secret
    assert vault.decrypt(ct2, aad="user-1:claude") == secret


def test_decrypt_detects_tampered_ciphertext_and_wrong_aad() -> None:
    vault = CryptoVault(master_key_b64=_random_key_b64(), key_version="v1")
    ct = vault.encrypt("AIzaSyD-1234567890abcdefghijk", aad="user-1:gemini")

    # Tamper with ciphertext bytes
    version, blob = ct.split(":", 1)
    raw = bytearray(base64.urlsafe_b64decode(blob.encode("ascii")))
    raw[-1] ^= 0xFF
    tampered = f"{version}:{base64.urlsafe_b64encode(bytes(raw)).decode('ascii')}"

    with pytest.raises(CryptoVaultError):
        vault.decrypt(tampered, aad="user-1:gemini")

    # Wrong AAD must also fail authentication tag verification
    with pytest.raises(CryptoVaultError):
        vault.decrypt(ct, aad="user-2:gemini")


def test_invalid_master_key_length_rejected() -> None:
    short_key = base64.urlsafe_b64encode(b"too-short").decode("ascii")
    with pytest.raises(CryptoVaultError):
        CryptoVault(master_key_b64=short_key)


def test_mask_secret_never_returns_raw_key() -> None:
    assert CryptoVault.mask_secret("AIzaSyD123456789xK2") == "AIza••••••••9xK2"
    assert CryptoVault.mask_secret("short") == "••••••••"


def test_json_logger_redacts_byok_and_jira_secrets() -> None:
    sample = (
        "Failed calling Gemini AIzaSyB1234567890abcdefghij "
        "Claude sk-ant-api03-abcdef1234567890 "
        "GPT sk-proj-1234567890abcdefgh "
        "Jira ATATT3xFfGF01234567890abcdef "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
    )
    redacted = redact_secrets(sample)
    assert "AIzaSyB" not in redacted
    assert "sk-ant-" not in redacted
    assert "sk-proj-" not in redacted
    assert "ATATT3x" not in redacted
    assert "eyJhbGci" not in redacted

    record = logging.LogRecord(
        name="pm.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="api_key=supersecretvalue12345",
        args=(),
        exc_info=None,
    )
    SecretRedactionFilter().filter(record)
    formatted = json.loads(JsonLogFormatter().format(record))
    assert "supersecretvalue12345" not in formatted["message"]
    assert "[REDACTED]" in formatted["message"]

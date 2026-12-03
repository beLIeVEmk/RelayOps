"""Unit tests for signing secret generation, encryption, and HMAC helpers."""

import hashlib
import hmac

import pytest

from app.config import Settings
from app.core.signing import (
    compute_hmac_signature,
    decrypt_secret,
    encrypt_secret,
    generate_signing_secret,
)


def test_generate_signing_secret_format_and_uniqueness() -> None:
    """Generated signing secrets use the expected prefix and are unique."""
    s1 = generate_signing_secret()
    s2 = generate_signing_secret()

    assert s1.startswith("whsec_")
    assert s2.startswith("whsec_")
    assert len(s1) > 32
    assert s1 != s2


def test_encrypt_and_decrypt_secret_roundtrip() -> None:
    """Secrets encrypt to opaque ciphertext and decrypt back identically."""
    settings = Settings(encryption_key="unit-test-encryption-key")
    plaintext = generate_signing_secret()

    encrypted = encrypt_secret(plaintext, settings=settings)
    assert encrypted != plaintext
    assert plaintext not in encrypted

    decrypted = decrypt_secret(encrypted, settings=settings)
    assert decrypted == plaintext


def test_decrypt_secret_fails_with_wrong_key_or_tampered_ciphertext() -> None:
    """Decryption rejects ciphertext created with a different key or modified bytes."""
    s1 = Settings(encryption_key="key-one")
    s2 = Settings(encryption_key="key-two")

    encrypted = encrypt_secret("whsec_example_secret", settings=s1)

    with pytest.raises(ValueError, match="Unable to decrypt"):
        decrypt_secret(encrypted, settings=s2)

    with pytest.raises(ValueError, match="Unable to decrypt"):
        decrypt_secret(encrypted + "tamper", settings=s1)


def test_compute_hmac_signature_matches_standard_hmac_sha256() -> None:
    """HMAC signature uses sha256=<hex> over exact raw payload bytes."""
    payload = b'{"event_id":"EVT001","event_type":"order.created"}'
    secret = "whsec_test_secret"

    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    assert compute_hmac_signature(payload, secret) == expected

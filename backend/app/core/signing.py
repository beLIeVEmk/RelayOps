"""Cryptographic signing secret generation, at-rest encryption, and HMAC helpers."""

import base64
import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken

from app.config import Settings, get_settings
from app.core.constants import SIGNING_SECRET_PREFIX


def generate_signing_secret() -> str:
    """Generate a cryptographically secure webhook signing secret."""
    return f"{SIGNING_SECRET_PREFIX}{secrets.token_urlsafe(32)}"


def _derive_fernet_key(raw_key: str) -> bytes:
    """Derive a URL-safe 32-byte Fernet key from the configured encryption key."""
    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _get_fernet(settings: Settings | None = None) -> Fernet:
    cfg = settings or get_settings()
    return Fernet(_derive_fernet_key(cfg.encryption_key))


def encrypt_secret(plaintext_secret: str, settings: Settings | None = None) -> str:
    """Encrypt a signing secret for storage at rest."""
    token = _get_fernet(settings).encrypt(plaintext_secret.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_secret(encrypted_secret: str, settings: Settings | None = None) -> str:
    """Decrypt a stored signing secret."""
    try:
        plaintext = _get_fernet(settings).decrypt(encrypted_secret.encode("utf-8"))
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt signing secret") from exc
    return plaintext.decode("utf-8")


def compute_hmac_signature(payload: bytes, secret: str) -> str:
    """Compute an HMAC-SHA256 signature header value for outbound webhook payloads."""
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"

"""Common reusable static helper utilities across RelayOps modules."""

import hashlib
import json
from typing import Any

from bson import ObjectId

from app.core.exceptions import NotFoundException


def parse_object_id(raw_id: str) -> ObjectId | None:
    """Parse a string into a MongoDB ObjectId, returning None if invalid."""
    return ObjectId(raw_id) if ObjectId.is_valid(raw_id) else None


def require_object_id(raw_id: str, *, code: str, message: str) -> ObjectId:
    """Parse a string ObjectId or raise NotFoundException."""
    oid = parse_object_id(raw_id)
    if oid is None:
        raise NotFoundException(message=message, code=code)
    return oid


def canonical_json(data: Any) -> str:
    """Serialize data into deterministic compact JSON for hashing and size checks."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(text: str) -> str:
    """Return the lowercase SHA-256 hex digest of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def truncate_text(text: str | None, max_chars: int) -> str | None:
    """Trim whitespace and truncate text to at most max_chars characters."""
    if not text:
        return None
    stripped = text.strip()
    return stripped[:max_chars] if stripped else None


def clean_required_text(value: str, field_name: str) -> str:
    """Strip whitespace from a string and reject empty values."""
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty")
    return stripped


def normalize_event_type(raw: str) -> str:
    """Validate and normalize a single event_type identifier."""
    item = raw.strip()
    if not item:
        raise ValueError("Event type must not be empty")
    if any(ch.isspace() for ch in item):
        raise ValueError("Event types must not contain whitespace")
    if len(item) > 100:
        raise ValueError("Event type name must be at most 100 characters")
    return item

"""Shared input normalization and validation helpers."""


def normalize_event_type_name(raw: str) -> str:
    """Validate and normalize a single event_type identifier."""
    item = raw.strip()
    if not item:
        raise ValueError("Event type must not be empty")
    if any(ch.isspace() for ch in item):
        raise ValueError("Event types must not contain whitespace")
    if len(item) > 100:
        raise ValueError("Event type name must be at most 100 characters")
    return item

"""Standard API response builders."""

from typing import Any


def success_response(
    data: Any = None,
    message: str | None = None,
    pagination: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Build a standard JSON success envelope."""
    body: dict[str, Any] = {"success": True}
    if message is not None:
        body["message"] = message
    if data is not None:
        body["data"] = data
    if pagination is not None:
        body["pagination"] = pagination
    return body


def error_response(code: str, message: str) -> dict[str, Any]:
    """Build a standard JSON error envelope."""
    return {
        "success": False,
        "error": {
            "code": code,
            "message": message,
        },
    }

"""Shape checks shared by the services that read Ravelry responses."""

from typing import Any

from app.ravelry.errors import RavelryNotFound, RavelryResponseError


def paginator_count(payload: dict[str, Any], key: str) -> int | None:
    """Return a paginator total, or None when Ravelry omits or garbles it."""
    paginator = payload.get("paginator")
    value = paginator.get(key) if isinstance(paginator, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def require_items(payload: Any, key: str, label: str) -> list[dict[str, Any]]:
    """Return the list of objects under a key of a list response."""
    if not isinstance(payload, dict):
        raise RavelryResponseError(f"Ravelry {label} list was not a JSON object")
    items = payload.get(key)
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise RavelryResponseError(
            f"Ravelry {label} list did not contain a list of {label} objects"
        )
    return items


def require_owned_item(
    payload: Any, key: str, label: str, *, item_id: int, username: str
) -> dict[str, Any]:
    """Return a detail object after checking its ID and its owner.

    Ravelry ignores the username in project URLs and serves any public project
    by ID, so ownership is always checked on the response.
    """
    item = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(item, dict):
        raise RavelryResponseError(
            f"Ravelry {label} detail did not contain a {label} object"
        )
    owner = item.get("user")
    owner_name = owner.get("username") if isinstance(owner, dict) else None
    if not isinstance(owner_name, str):
        raise RavelryResponseError(f"Ravelry {label} detail did not name its owner")
    if owner_name.casefold() != username.casefold():
        raise RavelryNotFound(
            f"{label.capitalize()} belongs to a different Ravelry account",
            status_code=404,
        )
    if item.get("id") != item_id:
        raise RavelryResponseError(
            f"Ravelry {label} detail did not match the requested ID"
        )
    return item


def require_reference_data(payload: Any, key: str) -> dict[str, Any]:
    """Return a reference response after checking that its entries have IDs."""
    if not isinstance(payload, dict):
        raise RavelryResponseError(f"Ravelry {key} response was not a JSON object")
    entries = payload.get(key)
    if not isinstance(entries, list) or any(
        not isinstance(entry, dict) or not isinstance(entry.get("id"), int)
        for entry in entries
    ):
        raise RavelryResponseError(
            f"Ravelry {key} response did not contain a list of entries"
        )
    return payload

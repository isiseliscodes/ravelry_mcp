"""How create and update requests are sent and their answers checked."""

import json
from collections.abc import Collection, Mapping
from typing import Any

from app.ravelry.errors import RavelryResponseError, RavelrySavedDifferently
from app.ravelry.protocols import RavelryClient


def encode_data(payload: Mapping[str, Any]) -> dict[str, str]:
    """Wrap a payload in the "data" form field that Ravelry expects."""
    return {"data": json.dumps(payload)}


def submit_data(
    client: RavelryClient, path: str, payload: Mapping[str, Any], *, key: str
) -> dict[str, Any]:
    """Send a payload in Ravelry's "data" field and return the saved object."""
    response = client.post(path, data=encode_data(payload))
    saved = response.get(key) if isinstance(response, dict) else None
    if not isinstance(saved, dict):
        raise RavelryResponseError(f"Ravelry write response had no {key} object")
    return saved


def reject_mismatches(
    saved: Mapping[str, Any], mismatched: Collection[str], label: str
) -> None:
    """Report requested fields that Ravelry stored with another value."""
    if mismatched:
        raise RavelrySavedDifferently(
            f"Ravelry saved {label} {saved.get('id')} with different values "
            f"than requested for {', '.join(mismatched)}. Check it on "
            f"ravelry.com before trying again.",
            saved_id=saved.get("id"),
        )

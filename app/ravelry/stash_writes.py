"""Create and update yarn stash entries with validated input."""

import json
from collections.abc import Iterable
from math import isclose
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import (
    CLEARABLE_STASH_FIELDS,
    HANDSPUN_ONLY_STASH_STATUS_ID,
)
from app.ravelry.errors import (
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryValidationError,
)
from app.ravelry.project_input import validate_clear_fields
from app.ravelry.protocols import RavelryClient
from app.ravelry.stash import RavelryStashService
from app.ravelry.stash_input import (
    QUANTITY_FIELD_NAMES,
    StashChanges,
    build_stash_payload,
)


class RavelryStashWriteService:
    """Write yarn stash entries for one account."""

    def __init__(
        self, client: RavelryClient, stash: RavelryStashService, username: str
    ) -> None:
        self._client = client
        self._stash = stash
        self._base_path = f"/people/{quote(username, safe='')}/stash"

    def create_stash(self, changes: StashChanges) -> dict[str, Any]:
        """Create an entry named by the user or linked to a Ravelry yarn."""
        payload = build_stash_payload(changes)
        if changes.name is None and changes.yarn_id is None:
            raise RavelryValidationError("Provide a name or a yarn_id.")
        _check_status_fits_handspun(
            payload.get("stash_status_id"), payload.get("handspun", False)
        )
        return self._submit(f"{self._base_path}/create.json", payload, changes)

    def update_stash(
        self,
        stash_id: int,
        changes: StashChanges,
        clear_fields: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Change only the given fields of an entry owned by the account."""
        cleared = validate_clear_fields(clear_fields, CLEARABLE_STASH_FIELDS)
        payload = build_stash_payload(changes, cleared)
        if not payload:
            raise RavelryValidationError("Provide at least one field to change.")

        existing = self._stash.get_stash(stash_id)  # also checks ownership
        if changes.name is not None and existing.get("yarn"):
            raise RavelryValidationError(
                "This entry is linked to a Ravelry yarn and takes its name from it, "
                "so it cannot be renamed."
            )
        if "stash_status_id" in payload or "handspun" in payload:
            _check_status_fits_handspun(
                payload.get("stash_status_id", _status_id(existing)),
                payload.get("handspun", bool(existing.get("handspun"))),
            )
        return self._submit(f"{self._base_path}/{stash_id}.json", payload, changes)

    def _submit(
        self, path: str, payload: dict[str, Any], changes: StashChanges
    ) -> dict[str, Any]:
        response = self._client.post(path, data={"data": json.dumps(payload)})
        entry = response.get("stash") if isinstance(response, dict) else None
        if not isinstance(entry, dict):
            raise RavelryResponseError("Ravelry write response had no stash object")
        mismatched = _find_mismatches(payload, changes, entry)
        if mismatched:
            raise RavelrySavedDifferently(
                f"Ravelry saved stash entry {entry.get('id')} with different values "
                f"than requested for {', '.join(mismatched)}. Check it on "
                f"ravelry.com before trying again."
            )
        return entry


def _check_status_fits_handspun(status_id: int | None, handspun: bool) -> None:
    if status_id == HANDSPUN_ONLY_STASH_STATUS_ID and not handspun:
        raise RavelryValidationError(
            'The stash status "In progress" is only for handspun entries.'
        )


def _status_id(entry: dict[str, Any]) -> int | None:
    status = entry.get("stash_status")
    return status.get("id") if isinstance(status, dict) else None


def _primary_pack(entry: dict[str, Any]) -> dict[str, Any]:
    """Return the pack that describes the entry; the others are allocations."""
    packs = entry.get("packs")
    for pack in packs if isinstance(packs, list) else ():
        if isinstance(pack, dict) and not pack.get("primary_pack_id"):
            return pack
    return {}


def _find_mismatches(
    payload: dict[str, Any], changes: StashChanges, entry: dict[str, Any]
) -> list[str]:
    """Name the requested fields that Ravelry stored with another value."""
    yarn = entry.get("yarn")
    pack = _primary_pack(entry)
    requested_pack = payload.get("pack", {})
    mismatched = []
    if changes.handspun not in (None, entry.get("handspun")):
        mismatched.append("handspun")
    if payload.get("stash_status_id") not in (None, _status_id(entry)):
        mismatched.append("status")
    if changes.yarn_id is not None:
        saved_yarn_id = yarn.get("id") if isinstance(yarn, dict) else None
        if saved_yarn_id != changes.yarn_id:
            mismatched.append("yarn_id")
    if requested_pack.get("personal_name") not in (None, entry.get("name")):
        mismatched.append("name")
    mismatched.extend(
        field
        for field in QUANTITY_FIELD_NAMES
        if getattr(changes, field) is not None
        and not _is_same_quantity(field, getattr(changes, field), pack.get(field))
    )
    return mismatched


def _is_same_quantity(field: str, requested: float, saved: Any) -> bool:
    """Compare quantities, allowing for the rounding Ravelry applies."""
    tolerance = 1.0 if field == "grams_per_skein" else 0.1
    try:
        return isclose(float(saved), requested, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False

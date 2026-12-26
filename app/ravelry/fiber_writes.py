"""Create and update fiber stash entries with validated input."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import CLEARABLE_FIBER_FIELDS, STASH_STATUSES
from app.ravelry.errors import RavelryValidationError
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.project_input import resolve_reference_id, validate_clear_fields
from app.ravelry.protocols import RavelryClient
from app.ravelry.stash import status_id_of
from app.ravelry.stash_input import reject_set_and_cleared, require_text
from app.ravelry.writes import reject_mismatches, submit_data

# These fields are saved through the nested fiber_pack. Ravelry accepts a
# top-level fiber_company_name too, but silently ignores it.
_PACK_FIELDS = {"fiber_company_name": "personal_brand", "colorway": "colorway"}


@dataclass(frozen=True, kw_only=True)
class FiberChanges:
    """Fields to set on a fiber stash entry; None means "leave unchanged"."""

    name: str | None = None
    fiber_company_name: str | None = None
    colorway: str | None = None
    location: str | None = None
    notes: str | None = None
    status: int | str | None = None


class RavelryFiberWriteService:
    """Write fiber stash entries for one account."""

    def __init__(
        self, client: RavelryClient, fiber: RavelryFiberService, username: str
    ) -> None:
        self._client = client
        self._fiber = fiber
        self._base_path = f"/people/{quote(username, safe='')}/fiber"

    def create_fiber(self, changes: FiberChanges) -> dict[str, Any]:
        """Create a fiber entry; only the name is required."""
        if changes.name is None:
            raise RavelryValidationError("Provide a name.")
        payload = _build_payload(changes)
        return self._submit(f"{self._base_path}/create.json", payload)

    def update_fiber(
        self,
        fiber_id: int,
        changes: FiberChanges,
        clear_fields: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Change only the given fields of an entry owned by the account."""
        cleared = validate_clear_fields(clear_fields, CLEARABLE_FIBER_FIELDS)
        payload = _build_payload(changes, cleared)
        if not payload:
            raise RavelryValidationError("Provide at least one field to change.")
        self._fiber.get_fiber(fiber_id)  # checks ownership
        return self._submit(f"{self._base_path}/{fiber_id}.json", payload)

    def _submit(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        entry = submit_data(self._client, path, payload, key="fiber_stash")
        mismatched = []
        if payload.get("name") not in (None, entry.get("name")):
            mismatched.append("name")
        if payload.get("stash_status_id") not in (None, status_id_of(entry)):
            mismatched.append("status")
        reject_mismatches(entry, mismatched, "fiber entry")
        return entry


def _build_payload(
    changes: FiberChanges, cleared: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """Validate the changes and return them in Ravelry's FiberStash (POST) shape."""
    reject_set_and_cleared(changes, cleared)
    texts = dict.fromkeys(cleared, "")
    for field in ("name", *CLEARABLE_FIBER_FIELDS):
        value = getattr(changes, field)
        if value is not None:
            texts[field] = require_text(value, field)

    payload: dict[str, Any] = {
        field: text for field, text in texts.items() if field not in _PACK_FIELDS
    }
    pack = {_PACK_FIELDS[f]: text for f, text in texts.items() if f in _PACK_FIELDS}
    if pack:
        payload["fiber_pack"] = pack
    if changes.status is not None:
        # Ravelry accepts an unknown ID here and blanks the status.
        payload["stash_status_id"] = resolve_reference_id(
            changes.status, STASH_STATUSES, "stash status"
        )
    return payload

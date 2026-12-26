"""Validation of yarn stash input and its translation to Ravelry's payload."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Any

from app.ravelry.constants import STASH_STATUSES
from app.ravelry.errors import RavelryValidationError
from app.ravelry.project_input import resolve_reference_id

# Each quantity maps to the pack field that holds it and the unit it is given in.
_QUANTITY_FIELDS: Mapping[str, tuple[str, str | None, str | None]] = {
    "skeins": ("skeins", None, None),
    "yards_per_skein": ("skein_length", "length_units", "yards"),
    "meters_per_skein": ("skein_length", "length_units", "meters"),
    "grams_per_skein": ("skein_weight", "weight_units", "grams"),
    "ounces_per_skein": ("skein_weight", "weight_units", "ounces"),
}
QUANTITY_FIELD_NAMES = tuple(_QUANTITY_FIELDS)


@dataclass(frozen=True, kw_only=True)
class StashChanges:
    """Fields to set on a yarn stash entry; None means "leave unchanged"."""

    name: str | None = None
    yarn_id: int | None = None
    handspun: bool | None = None
    status: int | str | None = None
    colorway: str | None = None
    dye_lot: str | None = None
    location: str | None = None
    notes: str | None = None
    tags: list[str] | None = None
    skeins: float | None = None
    yards_per_skein: float | None = None
    meters_per_skein: float | None = None
    grams_per_skein: float | None = None
    ounces_per_skein: float | None = None


def build_stash_payload(
    changes: StashChanges, cleared: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """Validate the changes and return them in Ravelry's Stash (POST) shape."""
    if changes.name is not None and changes.yarn_id is not None:
        raise RavelryValidationError(
            "Give either name or yarn_id: an entry linked to a Ravelry yarn "
            "takes its name from that yarn."
        )
    reject_set_and_cleared(changes, cleared)

    payload: dict[str, Any] = {}
    if changes.yarn_id is not None:
        if changes.yarn_id < 1:
            raise RavelryValidationError("yarn_id must be greater than zero.")
        payload["yarn_id"] = changes.yarn_id
    if changes.handspun is not None:
        payload["handspun"] = changes.handspun
    if changes.status is not None:
        payload["stash_status_id"] = resolve_reference_id(
            changes.status, STASH_STATUSES, "stash status"
        )
    for field in ("dye_lot", "location"):
        value = getattr(changes, field)
        if value is not None:
            payload[field] = require_text(value, field)
    if changes.notes is not None:
        if not changes.notes.strip():
            raise RavelryValidationError("notes must not be blank; use clear_fields.")
        payload["notes"] = changes.notes
    if changes.tags is not None:
        payload["tag_list"] = _format_tags(changes.tags)

    pack = _build_quantities(changes)
    if changes.name is not None:
        pack["personal_name"] = require_text(changes.name, "name")
    if changes.colorway is not None:
        pack["colorway"] = require_text(changes.colorway, "colorway")

    for field in sorted(cleared):
        if field == "colorway":
            pack["colorway"] = ""
        else:
            payload["tag_list" if field == "tags" else field] = ""
    if pack:
        payload["pack"] = pack
    return payload


def reject_set_and_cleared(changes: object, cleared: Iterable[str]) -> None:
    """Reject fields that are both given a value and listed for clearing."""
    conflicts = sorted(f for f in cleared if getattr(changes, f) is not None)
    if conflicts:
        raise RavelryValidationError(
            f"Cannot both set and clear {', '.join(conflicts)}."
        )


def require_text(value: str, field: str) -> str:
    """Return trimmed text, which must not be blank."""
    text = value.strip()
    if not text:
        raise RavelryValidationError(f"{field} must not be blank.")
    return text


def _format_tags(tags: Iterable[str]) -> str:
    """Join tags with spaces, Ravelry's separator."""
    cleaned = [tag.strip() for tag in tags]
    if not cleaned:
        raise RavelryValidationError("tags must not be empty; use clear_fields.")
    invalid = [tag for tag in cleaned if not tag or re.search(r"[\s,]", tag)]
    if invalid:
        raise RavelryValidationError(
            f"Tags cannot be blank or contain spaces or commas: {invalid!r}. "
            "Use a hyphen instead."
        )
    return " ".join(cleaned)


def _build_quantities(changes: StashChanges) -> dict[str, Any]:
    pack: dict[str, Any] = {}
    for field, (pack_field, unit_field, unit) in _QUANTITY_FIELDS.items():
        value = getattr(changes, field)
        if value is None:
            continue
        if isinstance(value, bool) or not isfinite(value) or value <= 0:
            raise RavelryValidationError(f"{field} must be greater than zero.")
        if pack_field in pack:
            raise RavelryValidationError(
                "Give the length in yards or meters and the weight in grams or "
                "ounces, not both."
            )
        pack[pack_field] = str(value)
        if unit_field is not None:
            pack[unit_field] = unit
    return pack

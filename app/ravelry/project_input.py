"""Validation of project write input. Nothing here contacts Ravelry.

Ravelry accepts almost any value and silently stores something else (an unknown
craft or status ID blanks the field, progress 150 becomes 127, 30 February
becomes the 28th), so every value is checked before it is sent.
"""

import re
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from app.ravelry.constants import (
    CLEARABLE_PROJECT_FIELDS,
    MAX_PROJECT_PROGRESS,
    MAX_PROJECT_YEAR,
    MIN_PROJECT_PROGRESS,
    MIN_PROJECT_YEAR,
    RAVELRY_DATE_FORMAT,
)
from app.ravelry.errors import RavelryValidationError

_DATE_PATTERN = re.compile(r"^(\d{4})[-/](\d{2})[-/](\d{2})$")


def find_reference_id(name: str, entries: Iterable[dict[str, Any]]) -> int | None:
    """Return the ID of the entry whose name or permalink matches, ignoring case."""
    folded = name.strip().casefold()
    for entry in entries:
        names = (str(entry.get("name", "")), str(entry.get("permalink", "")))
        if folded in (candidate.casefold() for candidate in names):
            return entry["id"]
    return None


def resolve_reference_id(
    value: object, entries: Sequence[dict[str, Any]], label: str
) -> int:
    """Resolve a reference name, permalink or numeric ID to a valid Ravelry ID."""
    valid_ids = {entry["id"] for entry in entries if "id" in entry}
    resolved: int | None = None
    if isinstance(value, bool):
        resolved = None
    elif isinstance(value, int):
        resolved = value if value in valid_ids else None
    elif isinstance(value, str):
        text = value.strip()
        if text.isdecimal():
            resolved = int(text) if int(text) in valid_ids else None
        else:
            resolved = find_reference_id(text, entries)
    if resolved is None:
        options = ", ".join(
            f"{entry.get('name')} ({entry['id']})" for entry in entries if "id" in entry
        )
        raise RavelryValidationError(
            f"Unknown {label} {value!r}. Valid options: {options}."
        )
    return resolved


def validate_name(value: str) -> str:
    """Return the trimmed project name, which must not be empty."""
    name = value.strip()
    if not name:
        raise RavelryValidationError("Project name must not be empty.")
    return name


def validate_progress(value: int) -> int:
    """Return a progress percentage, which must be a whole number from 0 to 100."""
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not MIN_PROJECT_PROGRESS <= value <= MAX_PROJECT_PROGRESS
    ):
        raise RavelryValidationError(
            f"Progress must be a whole number from {MIN_PROJECT_PROGRESS} "
            f"to {MAX_PROJECT_PROGRESS}; use 0 to restart a project."
        )
    return value


def parse_project_date(value: str, field: str) -> date:
    """Parse YYYY-MM-DD or YYYY/MM/DD into a real calendar date."""
    match = _DATE_PATTERN.match(value.strip())
    if match is None:
        raise RavelryValidationError(
            f"{field} must be a date written YYYY-MM-DD or YYYY/MM/DD, got {value!r}."
        )
    year, month, day = (int(part) for part in match.groups())
    if not MIN_PROJECT_YEAR <= year <= MAX_PROJECT_YEAR:
        raise RavelryValidationError(
            f"{field} year must be between {MIN_PROJECT_YEAR} and {MAX_PROJECT_YEAR}."
        )
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise RavelryValidationError(
            f"{field} {value!r} is not a real calendar date."
        ) from exc


def format_project_date(value: date) -> str:
    """Format a date the way Ravelry stores and returns it."""
    return value.strftime(RAVELRY_DATE_FORMAT)


def parse_stored_date(value: object) -> date | None:
    """Parse a date from a Ravelry response, or None if empty or unrecognised."""
    if not isinstance(value, str):
        return None
    match = _DATE_PATTERN.match(value)
    if match is None:
        return None
    try:
        return date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def validate_clear_fields(
    fields: Iterable[str], clearable: Sequence[str] = CLEARABLE_PROJECT_FIELDS
) -> frozenset[str]:
    """Return the fields to clear, rejecting any that cannot be cleared."""
    requested = frozenset(fields)
    unsupported = sorted(requested - set(clearable))
    if unsupported:
        raise RavelryValidationError(
            f"Cannot clear {', '.join(unsupported)}. "
            f"Clearable fields: {', '.join(clearable)}."
        )
    return requested


def validate_date_order(started: date | None, completed: date | None) -> None:
    """Reject a project that finishes before it starts."""
    if started is not None and completed is not None and started > completed:
        raise RavelryValidationError(
            f"started ({format_project_date(started)}) must not be after "
            f"completed ({format_project_date(completed)})."
        )

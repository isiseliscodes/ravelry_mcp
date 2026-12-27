"""Add, move and edit entries of the pattern queue with validated input."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import CLEARABLE_QUEUE_FIELDS, MAX_MAKE_FOR_LENGTH
from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelryValidationError,
)
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.project_input import (
    parse_project_date,
    parse_stored_date,
    validate_clear_fields,
)
from app.ravelry.protocols import RavelryClient
from app.ravelry.queue import RavelryQueueService
from app.ravelry.writes import reject_mismatches, submit_data

_DATE_FIELDS = ("start_on", "finish_by")
_DATE_LENGTH = len("YYYY-MM-DD")


@dataclass(frozen=True)
class QueueDetails:
    """The text and dates of a queue entry; None means not given."""

    notes: str | None = None
    make_for: str | None = None
    start_on: str | None = None
    finish_by: str | None = None


class RavelryQueueWriteService:
    """Write the queue of one account. Nothing here removes an entry."""

    def __init__(
        self,
        client: RavelryClient,
        queue: RavelryQueueService,
        patterns: RavelryPatternsService,
        username: str,
    ) -> None:
        self._client = client
        self._queue = queue
        self._patterns = patterns
        self._base_path = f"/people/{quote(username, safe='')}/queue"

    def add(
        self,
        pattern_id: int,
        *,
        position: int | None = None,
        details: QueueDetails = QueueDetails(),
    ) -> dict[str, Any]:
        """Add a pattern that is not in the queue yet, by default at the end."""
        payload = _details_payload(details)
        _check_date_order(payload, {})
        entries = self._queue.list_all()
        for entry in entries:
            if entry.get("pattern_id") == pattern_id:
                raise RavelryValidationError(
                    f"That pattern is already in the queue, at position "
                    f"{entry.get('position_in_queue')}, as entry {entry.get('id')}."
                )
        if position is not None:
            payload["sort_order"] = _validate_position(position, len(entries) + 1)
        payload["pattern_id"] = self._patterns.require_pattern_id(pattern_id)

        created = submit_data(
            self._client,
            f"{self._base_path}/create.json",
            payload,
            key="queued_project",
        )
        queue_id = created.get("id")
        if not isinstance(queue_id, int):
            raise RavelryResponseError("Ravelry did not return the new entry's ID")
        return self._confirm(queue_id, payload)

    def move(self, queue_id: int, position: int | None = None) -> dict[str, Any]:
        """Move an entry to a position, or to the end when none is given."""
        entries = self._queue.list_all()
        entry = _find_own_entry(entries, queue_id)
        target = (
            len(entries)
            if position is None
            else _validate_position(position, len(entries))
        )
        if entry.get("position_in_queue") != target:
            self._client.post(
                f"{self._base_path}/{queue_id}/reposition.json",
                data={"insert_at": target},
            )
        return self._confirm(queue_id, {"sort_order": target})

    def update(
        self,
        queue_id: int,
        details: QueueDetails,
        clear_fields: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Change only the given details of an entry."""
        cleared = validate_clear_fields(clear_fields, CLEARABLE_QUEUE_FIELDS)
        payload = _details_payload(details)
        conflicts = sorted(cleared & payload.keys())
        if conflicts:
            raise RavelryValidationError(
                f"Cannot both set and clear {', '.join(conflicts)}."
            )
        payload.update(dict.fromkeys(sorted(cleared), ""))
        if not payload:
            raise RavelryValidationError("Provide at least one field to change.")
        _check_date_order(payload, _find_own_entry(self._queue.list_all(), queue_id))
        submit_data(
            self._client,
            f"{self._base_path}/{queue_id}/update.json",
            payload,
            key="queued_project",
        )
        return self._confirm(queue_id, payload)

    def _confirm(self, queue_id: int, sent: Mapping[str, Any]) -> dict[str, Any]:
        """Read the entry back and compare it with what was sent."""
        saved = self._queue.get_entry(queue_id)
        mismatched = [
            "position" if field == "sort_order" else field
            for field, value in sent.items()
            if _stored_value(saved, field) != _sent_value(field, value)
        ]
        reject_mismatches(saved, mismatched, "queue entry")
        return saved


def _find_own_entry(entries: list[dict[str, Any]], queue_id: int) -> dict[str, Any]:
    """Return an entry of the account's own queue.

    A queue detail does not say whose it is, so the list is what proves it.
    """
    for entry in entries:
        if entry.get("id") == queue_id:
            return entry
    raise RavelryNotFound("Entry is not in the account's queue", status_code=404)


def _validate_position(position: int, last: int) -> int:
    if (
        isinstance(position, bool)
        or not isinstance(position, int)
        or not 1 <= position <= last
    ):
        raise RavelryValidationError(
            f"position must be a whole number from 1 to {last}."
        )
    return position


def _details_payload(details: QueueDetails) -> dict[str, Any]:
    """Return the given details as Ravelry expects them."""
    payload: dict[str, Any] = {}
    if details.notes is not None:
        payload["notes"] = details.notes
    if details.make_for is not None:
        if len(details.make_for) > MAX_MAKE_FOR_LENGTH:
            raise RavelryValidationError(
                f"make_for must have at most {MAX_MAKE_FOR_LENGTH} characters."
            )
        payload["make_for"] = details.make_for
    for field in _DATE_FIELDS:
        value = getattr(details, field)
        if value is not None:
            payload[field] = parse_project_date(value, field).isoformat()
    return payload


def _check_date_order(payload: Mapping[str, Any], existing: Mapping[str, Any]) -> None:
    """Reject a plan that ends before it starts, if this change sets a date."""
    if not any(payload.get(field) for field in _DATE_FIELDS):
        return
    start_on, finish_by = (
        _date_of(payload[field] if field in payload else existing.get(field))
        for field in _DATE_FIELDS
    )
    if start_on is not None and finish_by is not None and start_on > finish_by:
        raise RavelryValidationError(
            f"start_on ({start_on}) must not be after finish_by ({finish_by})."
        )


def _date_of(value: object) -> date | None:
    """Read a date from a Ravelry value, ignoring any time after it."""
    return parse_stored_date(value[:_DATE_LENGTH]) if isinstance(value, str) else None


def _sent_value(field: str, value: Any) -> Any:
    return _date_of(value) if field in _DATE_FIELDS else _comparable(value)


def _stored_value(saved: Mapping[str, Any], field: str) -> Any:
    if field == "sort_order":
        return saved.get("position_in_queue")
    value = saved.get(field)
    return _date_of(value) if field in _DATE_FIELDS else _comparable(value)


def _comparable(value: Any) -> Any:
    """Ignore differences in line endings and outer spaces, which are harmless."""
    if value is None:
        return ""
    return value.replace("\r\n", "\n").strip() if isinstance(value, str) else value

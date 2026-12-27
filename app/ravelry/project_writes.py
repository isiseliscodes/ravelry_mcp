"""Create and update Ravelry knitting projects with validated input."""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app.ravelry.constants import DEFAULT_CRAFT_NAME, FINISHED_STATUS_NAME
from app.ravelry.errors import RavelryValidationError
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.project_input import (
    find_reference_id,
    format_project_date,
    parse_project_date,
    parse_stored_date,
    resolve_reference_id,
    validate_clear_fields,
    validate_date_order,
    validate_name,
    validate_progress,
)
from app.ravelry.projects import RavelryProjectsService
from app.ravelry.protocols import RavelryClient
from app.ravelry.writes import reject_mismatches, submit_data

Reference = int | str
_VERIFIED_FIELDS = (
    "craft_id",
    "project_status_id",
    "progress",
    "started",
    "completed",
    "pattern_id",
)


def utc_now() -> datetime:
    return datetime.now(UTC)


class RavelryProjectWriteService:
    """Write projects for one account, checking input before contacting Ravelry."""

    def __init__(
        self,
        client: RavelryClient,
        projects: RavelryProjectsService,
        patterns: RavelryPatternsService,
        username: str,
        timezone: ZoneInfo,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._client = client
        self._projects = projects
        self._patterns = patterns
        self._username = quote(username, safe="")
        self._timezone = timezone
        self._clock = clock

    def create_project(
        self,
        *,
        name: str,
        craft: Reference | None = None,
        status: Reference | None = None,
        progress: int | None = None,
        started: str | None = None,
        completed: str | None = None,
        notes: str | None = None,
        pattern_id: int | None = None,
    ) -> dict[str, Any]:
        """Create a project; craft defaults to Knitting."""
        payload: dict[str, Any] = {"name": validate_name(name)}
        if progress is not None:
            payload["progress"] = validate_progress(progress)
        if notes is not None:
            payload["notes"] = notes
        started_date = self._parse_optional_date(started, "started")
        completed_date = self._parse_optional_date(completed, "completed")

        crafts = self._projects.get_crafts()["crafts"]
        payload["craft_id"] = resolve_reference_id(
            DEFAULT_CRAFT_NAME if craft is None else craft, crafts, "craft"
        )
        status_id = self._resolve_status(status)
        if status_id is not None:
            payload["project_status_id"] = status_id

        if completed_date is None and self._is_finished(status_id):
            completed_date = self._today()
        validate_date_order(started_date, completed_date)
        if pattern_id is not None:
            payload["pattern_id"] = self._patterns.require_pattern_id(pattern_id)
        self._add_dates(payload, started_date, completed_date)
        return self._submit(f"/projects/{self._username}/create.json", payload)

    def update_project(
        self,
        project_id: int,
        *,
        name: str | None = None,
        craft: Reference | None = None,
        status: Reference | None = None,
        progress: int | None = None,
        started: str | None = None,
        completed: str | None = None,
        notes: str | None = None,
        pattern_id: int | None = None,
        clear_fields: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Change only the given fields of a project owned by the account."""
        cleared = validate_clear_fields(clear_fields)
        given = {"started": started, "completed": completed, "notes": notes}
        conflicts = sorted(f for f in cleared if given[f] is not None)
        if conflicts:
            raise RavelryValidationError(
                f"Cannot both set and clear {', '.join(conflicts)}."
            )
        payload: dict[str, Any] = {}
        if name is not None:
            payload["name"] = validate_name(name)
        if progress is not None:
            payload["progress"] = validate_progress(progress)
        if notes is not None:
            payload["notes"] = notes
        started_date = self._parse_optional_date(started, "started")
        completed_date = self._parse_optional_date(completed, "completed")
        has_changes = (
            craft is not None
            or status is not None
            or pattern_id is not None
            or bool(cleared)
            or bool(payload)
        )
        if not (has_changes or started_date or completed_date):
            raise RavelryValidationError("Provide at least one field to change.")

        if craft is not None:
            payload["craft_id"] = resolve_reference_id(
                craft, self._projects.get_crafts()["crafts"], "craft"
            )
        status_id = self._resolve_status(status)
        if status_id is not None:
            payload["project_status_id"] = status_id

        existing = self._projects.get_project(project_id)  # also checks ownership
        existing_started = parse_stored_date(existing.get("started"))
        existing_completed = parse_stored_date(existing.get("completed"))
        if (
            completed_date is None
            and "completed" not in cleared
            and existing_completed is None
            and self._is_finished(status_id)
        ):
            completed_date = self._today()
        effective_started = self._effective_date(
            "started" in cleared, started_date, existing_started
        )
        effective_completed = self._effective_date(
            "completed" in cleared, completed_date, existing_completed
        )
        # Dates already stored out of order must not block unrelated changes.
        if started_date is not None or completed_date is not None:
            validate_date_order(effective_started, effective_completed)
        if pattern_id is not None:
            payload["pattern_id"] = self._patterns.require_pattern_id(pattern_id)
        self._add_dates(payload, started_date, completed_date)
        for field in sorted(cleared):
            payload[field] = ""
        return self._submit(f"/projects/{self._username}/{project_id}.json", payload)

    @staticmethod
    def _parse_optional_date(value: str | None, field: str) -> date | None:
        return None if value is None else parse_project_date(value, field)

    @staticmethod
    def _effective_date(
        cleared: bool, given: date | None, existing: date | None
    ) -> date | None:
        return None if cleared else (given or existing)

    @staticmethod
    def _add_dates(
        payload: dict[str, Any], started: date | None, completed: date | None
    ) -> None:
        if started is not None:
            payload["started"] = format_project_date(started)
        if completed is not None:
            payload["completed"] = format_project_date(completed)

    def _resolve_status(self, status: Reference | None) -> int | None:
        if status is None:
            return None
        statuses = self._projects.get_project_statuses()["project_statuses"]
        return resolve_reference_id(status, statuses, "status")

    def _is_finished(self, status_id: int | None) -> bool:
        if status_id is None:
            return False
        statuses = self._projects.get_project_statuses()["project_statuses"]
        return status_id == find_reference_id(FINISHED_STATUS_NAME, statuses)

    def _today(self) -> date:
        return self._clock().astimezone(self._timezone).date()

    def _submit(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        project = submit_data(self._client, path, payload, key="project")
        mismatched = [
            field
            for field in _VERIFIED_FIELDS
            if field in payload and project.get(field) != payload[field]
        ]
        reject_mismatches(project, mismatched, "project")
        return project

"""Business rules for handspun projects."""

from collections.abc import Callable, Mapping
from copy import deepcopy
from datetime import UTC, date, datetime
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo

from app.handspun.constants import (
    DEFAULT_PAGE_SIZE,
    DEFAULT_STATUS_ID,
    FINISHED_STATUS_ID,
    MAX_INTEGER,
    MAX_NAME_LENGTH,
    MAX_PAGE,
    MAX_PAGE_SIZE,
    MAX_PROGRESS,
    MIN_PROGRESS,
    PROJECT_STATUSES,
    TWIST_DIRECTIONS,
)
from app.handspun.domain import HandspunPage, HandspunProject
from app.handspun.errors import HandspunValidationError
from app.handspun.repository import HandspunRepository

_DEFAULTS: dict[str, Any] = {
    "project_status_id": DEFAULT_STATUS_ID,
    "progress": MIN_PROGRESS,
    "started": None,
    "completed": None,
    "notes": None,
    "grist": None,
    "wpi": None,
    "twist_direction": None,
    "plies": None,
    "tools": [],
    "skein_names": [],
    "fiber_stash_id": None,
    "stash_id": None,
    "ravelry_id": None,
}
EDITABLE_FIELDS = frozenset({"name", "synchronized", *_DEFAULTS})
_REQUIRED_FIELDS = ("name", "project_status_id", "progress", "synchronized")
_DATE_FIELDS = ("started", "completed")
_TEXT_FIELDS = ("name", "notes")
_LIST_FIELDS = ("tools", "skein_names")
_POSITIVE_INTEGER_FIELDS = (
    "wpi",
    "plies",
    "fiber_stash_id",
    "stash_id",
    "ravelry_id",
)
# These say where the project is on Ravelry and how it compares, not what it is.
_SYNC_FIELDS = frozenset({"ravelry_id", "synchronized"})


def utc_now() -> datetime:
    return datetime.now(UTC)


class HandspunService:
    """Create, read and update handspun projects.

    Changes are mappings of field names to values. A field that is absent stays
    as it is; a field set to None is cleared.
    """

    def __init__(
        self,
        repository: HandspunRepository,
        timezone: ZoneInfo,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repository = repository
        self._timezone = timezone
        self._clock = clock

    def create_project(
        self, username: str, changes: Mapping[str, Any]
    ) -> HandspunProject:
        """Create a project; only the name is required."""
        return self._repository.add(self._new_project(username, changes))

    def check_new_project(self, changes: Mapping[str, Any]) -> None:
        """Raise if a project with these values could not be created."""
        self._new_project("", changes)

    def import_projects(
        self, username: str, projects: Mapping[str, Mapping[str, Any]]
    ) -> None:
        """Create all the projects, given by permalink, or none of them."""
        self._repository.add_all(
            [
                {**self._new_project(username, changes), "permalink": permalink}
                for permalink, changes in projects.items()
            ]
        )

    def list_permalinks(self, username: str) -> set[str]:
        """Return the permalinks of the projects imported for the user."""
        return self._repository.list_permalinks(username)

    def _new_project(self, username: str, changes: Mapping[str, Any]) -> dict[str, Any]:
        if changes.get("name") is None:
            raise HandspunValidationError("name is required.")
        if "synchronized" in changes:
            raise HandspunValidationError(
                "synchronized cannot be set on a new project, which always starts "
                "as not synchronized."
            )
        now = self._clock()
        values = {**deepcopy(_DEFAULTS), **_validate(changes)}
        if "completed" not in changes:
            values.update(self._completion_date(values))
        _validate_date_order(values["started"], values["completed"])
        return {
            **values,
            "synchronized": False,
            "username": username,
            "created_at": now,
            "updated_at": now,
        }

    def get_project(self, username: str, project_id: int) -> HandspunProject:
        """Return one project of the user."""
        return self._repository.get(username, project_id)

    def list_projects(
        self, username: str, *, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> HandspunPage:
        """Return one page of the user's projects, newest first."""
        if not 1 <= page <= MAX_PAGE:
            raise HandspunValidationError(f"page must be between 1 and {MAX_PAGE}.")
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            raise HandspunValidationError(
                f"page_size must be between 1 and {MAX_PAGE_SIZE}."
            )
        return self._repository.list(username, page=page, page_size=page_size)

    def list_all_projects(self, username: str) -> list[HandspunProject]:
        """Return every project of the user, newest first."""
        projects: list[HandspunProject] = []
        for page in range(1, MAX_PAGE + 1):
            result = self._repository.list(username, page=page, page_size=MAX_PAGE_SIZE)
            projects += result.projects
            if len(result.projects) < MAX_PAGE_SIZE:
                break
        return projects

    def update_project(
        self, username: str, project_id: int, changes: Mapping[str, Any]
    ) -> HandspunProject:
        """Change only the given fields of one project of the user.

        A change to its data, or a link to another project on Ravelry, also marks
        the project as not synchronized.
        """
        values = _validate(changes)
        if not values:
            raise HandspunValidationError("Provide at least one field to change.")
        if values.get("synchronized") and set(values) - _SYNC_FIELDS:
            raise HandspunValidationError(
                "Set synchronized to true without changing the project's data, after "
                "checking that Ravelry has the same data."
            )

        def decide(existing: HandspunProject) -> dict[str, Any]:
            decided = dict(values)
            if (
                "completed" not in values
                and existing.completed is None
                and existing.project_status_id != FINISHED_STATUS_ID
            ):
                decided.update(self._completion_date(values))
            _validate_date_order(
                decided.get("started", existing.started),
                decided.get("completed", existing.completed),
            )
            changed = {
                field
                for field, value in decided.items()
                if getattr(existing, field) != value
            }
            relinked = "ravelry_id" in changed and existing.ravelry_id is not None
            if changed - _SYNC_FIELDS or (relinked and not values.get("synchronized")):
                decided["synchronized"] = False
            return {**decided, "updated_at": self._clock()}

        return self._repository.update(username, project_id, decide)

    def _completion_date(self, values: Mapping[str, Any]) -> dict[str, date]:
        """Return today's local date for a project that is being finished."""
        if values.get("project_status_id") != FINISHED_STATUS_ID:
            return {}
        return {"completed": self._clock().astimezone(self._timezone).date()}


def _validate(changes: Mapping[str, Any]) -> dict[str, Any]:
    """Return normalized values for the given fields or raise on the first error."""
    unknown = sorted(set(changes) - EDITABLE_FIELDS)
    if unknown:
        raise HandspunValidationError(f"Unknown field(s): {', '.join(unknown)}.")
    values = dict(changes)
    for field in _REQUIRED_FIELDS:
        if field in values and values[field] is None:
            raise HandspunValidationError(f"{field} cannot be cleared.")
    for field in _DATE_FIELDS:
        # datetime is a subclass of date, but it is a different thing.
        if values.get(field) is not None and type(values[field]) is not date:
            raise HandspunValidationError(f"{field} must be a date.")
    for field in _TEXT_FIELDS:
        if values.get(field) is not None and not _is_text(values[field]):
            raise HandspunValidationError(f"{field} must be text.")
    for field in _LIST_FIELDS:
        if field in values:
            values[field] = _validate_texts(field, values[field])

    if "name" in values:
        values["name"] = values["name"].strip()
        if not 1 <= len(values["name"]) <= MAX_NAME_LENGTH:
            raise HandspunValidationError(
                f"name must have 1 to {MAX_NAME_LENGTH} characters."
            )
    if "project_status_id" in values:
        _validate_status(values["project_status_id"])
    if "progress" in values and not (
        _is_integer(values["progress"])
        and MIN_PROGRESS <= values["progress"] <= MAX_PROGRESS
    ):
        raise HandspunValidationError(
            f"progress must be a whole number from {MIN_PROGRESS} to {MAX_PROGRESS}."
        )
    if "synchronized" in values and not isinstance(values["synchronized"], bool):
        raise HandspunValidationError("synchronized must be true or false.")
    twist = values.get("twist_direction")
    if twist is not None and twist not in TWIST_DIRECTIONS:
        raise HandspunValidationError("twist_direction must be S or Z.")
    if values.get("grist") is not None and not _is_positive_number(values["grist"]):
        raise HandspunValidationError("grist must be a number greater than zero.")
    for field in _POSITIVE_INTEGER_FIELDS:
        value = values.get(field)
        if value is not None and not (_is_integer(value) and 0 < value <= MAX_INTEGER):
            raise HandspunValidationError(
                f"{field} must be a whole number greater than zero."
            )
    return values


def _is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        value.encode()
    except UnicodeEncodeError:  # half of a surrogate pair, impossible to send back
        return False
    return True


def _is_positive_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return isfinite(value) and value > 0
    except OverflowError:  # a whole number too large for a float
        return False


def _validate_status(status_id: object) -> None:
    if not _is_integer(status_id) or status_id not in PROJECT_STATUSES:
        options = ", ".join(f"{name} ({id_})" for id_, name in PROJECT_STATUSES.items())
        raise HandspunValidationError(
            f"Unknown project_status_id {status_id!r}. Valid options: {options}."
        )


def _validate_texts(field: str, texts: object) -> list[str]:
    if texts is None:
        return []
    if not isinstance(texts, list) or not all(_is_text(t) for t in texts):
        raise HandspunValidationError(f"{field} must be a list of texts.")
    cleaned = [text.strip() for text in texts]
    if not all(cleaned):
        raise HandspunValidationError(f"{field} must not contain blank entries.")
    return cleaned


def _validate_date_order(started: date | None, completed: date | None) -> None:
    if started is not None and completed is not None and started > completed:
        raise HandspunValidationError(
            f"started ({started}) must not be after completed ({completed})."
        )

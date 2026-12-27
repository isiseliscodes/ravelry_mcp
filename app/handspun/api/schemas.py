"""JSON shapes of the handspun API, following Ravelry's conventions."""

from datetime import UTC, date, datetime
from math import ceil
from typing import Annotated, Any, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer

from app.handspun.constants import (
    MAX_NAME_LENGTH,
    MAX_PROGRESS,
    MIN_PROGRESS,
    PROJECT_STATUSES,
)
from app.handspun.domain import HandspunPage, HandspunProject
from app.ravelry.errors import RavelryValidationError
from app.ravelry.project_input import format_project_date, parse_project_date


def _parse_date(value: object) -> object:
    if not isinstance(value, str):
        return value
    try:
        return parse_project_date(value, "date")
    except RavelryValidationError as exc:
        raise ValueError(str(exc)) from exc


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y/%m/%d %H:%M:%S +0000")


def _empty_to_none(value: object) -> object:
    """Ravelry clears a field that is sent as an empty string."""
    return None if value == "" else value


RavelryDate = Annotated[
    date,
    PlainSerializer(format_project_date),
    Field(json_schema_extra={"example": "2026/12/01", "format": "YYYY/MM/DD"}),
]
RavelryTimestamp = Annotated[
    datetime,
    PlainSerializer(_format_timestamp, return_type=str),
]
# Not a "type" alias: those become shared definitions, which would leave broken
# references once the schema is embedded in the OpenAPI document.
T = TypeVar("T")
Clearable = Annotated[T | None, BeforeValidator(_empty_to_none)]
InputDate = Annotated[
    date | None,
    BeforeValidator(_parse_date),
    BeforeValidator(_empty_to_none),
]


class HandspunProjectPost(BaseModel):
    """Fields to set. Absent fields stay as they are; null or "" clears one."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: Annotated[
        str | None, Field(max_length=MAX_NAME_LENGTH, description="Required to create")
    ] = None
    project_status_id: Annotated[
        int | None,
        Field(
            description=", ".join(f"{id_} = {n}" for id_, n in PROJECT_STATUSES.items())
        ),
    ] = None
    progress: Annotated[int | None, Field(ge=MIN_PROGRESS, le=MAX_PROGRESS)] = None
    started: InputDate = None
    completed: Annotated[
        InputDate,
        Field(description="Today by default when the status becomes Finished"),
    ] = None
    notes: Clearable[str] = None
    grist: Annotated[Clearable[float], Field(description="Yards per pound")] = None
    wpi: Annotated[Clearable[int], Field(description="Wraps per inch")] = None
    twist_direction: Annotated[Clearable[str], Field(description="S or Z")] = None
    plies: Clearable[int] = None
    tools: Clearable[list[str]] = None
    skein_names: Clearable[list[str]] = None
    fiber_stash_id: Annotated[
        Clearable[int], Field(description="Source fiber stash entry on Ravelry")
    ] = None
    stash_id: Annotated[
        Clearable[int], Field(description="Resulting yarn stash entry on Ravelry")
    ] = None
    ravelry_id: Annotated[
        Clearable[int], Field(description="ID of this handspun project on Ravelry")
    ] = None
    synchronized: Annotated[
        bool | None,
        Field(
            description="Whether Ravelry has the same data. Only for updates; true "
            "cannot be sent with changes to the data, and any later one resets it"
        ),
    ] = None

    def changes(self) -> dict[str, Any]:
        """Return only the fields that were sent."""
        return {name: getattr(self, name) for name in self.model_fields_set}


class User(BaseModel):
    """Owner of a project."""

    username: str


class HandspunProjectOut(BaseModel):
    """A handspun project."""

    id: int
    name: str
    project_status_id: int
    status_name: str
    progress: int
    started: RavelryDate | None
    completed: RavelryDate | None
    notes: str | None
    grist: float | None
    wpi: int | None
    twist_direction: str | None
    plies: int | None
    tools: list[str]
    skein_names: list[str]
    fiber_stash_id: int | None
    stash_id: int | None
    permalink: str | None
    ravelry_id: int | None
    synchronized: bool
    created_at: RavelryTimestamp
    updated_at: RavelryTimestamp
    user: User

    @classmethod
    def from_domain(cls, project: HandspunProject) -> "HandspunProjectOut":
        """Build the JSON shape of a stored project."""
        return cls(
            **{
                name: getattr(project, name)
                for name in cls.model_fields
                if name not in ("status_name", "user")
            },
            status_name=PROJECT_STATUSES[project.project_status_id],
            user=User(username=project.username),
        )


class HandspunProjectResponse(BaseModel):
    """Answer of the detail, create and update routes."""

    handspun_project: HandspunProjectOut


class Paginator(BaseModel):
    """Position in a paginated list, as in Ravelry's API."""

    page_count: int
    page: int
    page_size: int
    results: int
    last_page: int


class HandspunProjectsResponse(BaseModel):
    """Answer of the list route."""

    handspun_projects: list[HandspunProjectOut]
    paginator: Paginator

    @classmethod
    def from_page(
        cls, result: HandspunPage, page: int, page_size: int
    ) -> "HandspunProjectsResponse":
        """Build the JSON shape of one page of projects."""
        page_count = max(1, ceil(result.total / page_size))
        return cls(
            handspun_projects=[
                HandspunProjectOut.from_domain(project) for project in result.projects
            ],
            paginator=Paginator(
                page_count=page_count,
                page=page,
                page_size=page_size,
                results=result.total,
                last_page=page_count,
            ),
        )


class ErrorResponse(BaseModel):
    """Answer of every failed request."""

    errors: list[str]

"""MCP tools that create and update Ravelry projects."""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import ProjectDetailData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.cache import TTLCache
from app.ravelry.constants import MAX_PROJECT_PROGRESS, MIN_PROJECT_PROGRESS
from app.ravelry.errors import RavelryError
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.project_writes import (
    RavelryProjectWriteService,
    Reference,
    utc_now,
)
from app.ravelry.projects import RavelryProjectsService
from app.ravelry.protocols import RavelryClient

Progress = Annotated[
    int | None, Field(ge=MIN_PROJECT_PROGRESS, le=MAX_PROJECT_PROGRESS)
]
PatternId = Annotated[int | None, Field(gt=0)]
ClearableField = Literal["started", "completed", "notes"]


def _build_service(
    settings: Settings,
    client: RavelryClient,
    reference_cache: TTLCache | None,
    clock: Callable[[], datetime],
) -> RavelryProjectWriteService:
    projects = RavelryProjectsService(
        client, settings.ravelry_username, reference_cache
    )
    return RavelryProjectWriteService(
        client,
        projects,
        RavelryPatternsService(client),
        settings.ravelry_username,
        ZoneInfo(settings.ravelry_timezone),
        clock,
    )


def create_create_project_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
    reference_cache: TTLCache | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> Callable[..., ToolSuccess[ProjectDetailData]]:
    """Build the create_project handler with its dependencies injected."""

    def create_project(
        name: str,
        craft: Reference | None = None,
        status: Reference | None = None,
        progress: Progress = None,
        started: str | None = None,
        completed: str | None = None,
        notes: str | None = None,
        pattern_id: PatternId = None,
    ) -> ToolSuccess[ProjectDetailData]:
        """Create a Ravelry project in the configured account.

        craft and status accept a name (for example "Knitting", "In progress") or
        a numeric ID; craft defaults to Knitting. Dates are YYYY-MM-DD. Setting
        status to Finished without a completed date uses today's date in
        RAVELRY_TIMEZONE. pattern_id links a pattern from Ravelry's database;
        find it with search_patterns. Calling this twice creates two projects.
        """
        try:
            with client_factory(settings) as client:
                project = _build_service(
                    settings, client, reference_cache, clock
                ).create_project(
                    name=name,
                    craft=craft,
                    status=status,
                    progress=progress,
                    started=started,
                    completed=completed,
                    notes=notes,
                    pattern_id=pattern_id,
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[ProjectDetailData](data=ProjectDetailData(project=project))

    return create_project


def create_update_project_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
    reference_cache: TTLCache | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> Callable[..., ToolSuccess[ProjectDetailData]]:
    """Build the update_project handler with its dependencies injected."""

    def update_project(
        project_id: Annotated[int, Field(gt=0)],
        name: str | None = None,
        craft: Reference | None = None,
        status: Reference | None = None,
        progress: Progress = None,
        started: str | None = None,
        completed: str | None = None,
        notes: str | None = None,
        pattern_id: PatternId = None,
        clear_fields: list[ClearableField] | None = None,
    ) -> ToolSuccess[ProjectDetailData]:
        """Update a project in the configured account; omitted fields stay as is.

        craft and status accept a name or a numeric ID. Dates are YYYY-MM-DD.
        progress is 0 to 100; use 0 to restart. pattern_id links a pattern from
        Ravelry's database, replacing any other; find it with search_patterns.
        To remove a date or the notes, list it in clear_fields (started,
        completed, notes) instead of passing an empty value. Status, craft, name,
        progress and the pattern cannot be cleared.
        """
        try:
            with client_factory(settings) as client:
                project = _build_service(
                    settings, client, reference_cache, clock
                ).update_project(
                    project_id,
                    name=name,
                    craft=craft,
                    status=status,
                    progress=progress,
                    started=started,
                    completed=completed,
                    notes=notes,
                    pattern_id=pattern_id,
                    clear_fields=clear_fields or (),
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[ProjectDetailData](data=ProjectDetailData(project=project))

    return update_project

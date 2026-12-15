"""Read-only MCP tools for Ravelry projects."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import ProjectDetailData, ProjectsPageData, ToolSuccess
from app.ravelry.client import HttpRavelryClient
from app.ravelry.constants import DEFAULT_PROJECT_PAGE_SIZE, MAX_PROJECT_PAGE_SIZE
from app.ravelry.errors import RavelryError
from app.ravelry.projects import RavelryProjectsService, TTLCache
from app.ravelry.protocols import RavelryClient

ProjectClientFactory = Callable[[Settings], AbstractContextManager[RavelryClient]]


def create_project_client(settings: Settings) -> AbstractContextManager[RavelryClient]:
    """Create the configured HTTP client for project read operations."""
    return HttpRavelryClient(
        settings.ravelry_access_key,
        settings.ravelry_personal_key,
    )


def create_list_projects_handler(
    settings: Settings,
    client_factory: ProjectClientFactory = create_project_client,
    reference_cache: TTLCache | None = None,
) -> Callable[..., ToolSuccess[ProjectsPageData]]:
    """Build a paginated project-list handler with injected dependencies."""

    def list_projects(
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_PROJECT_PAGE_SIZE)
        ] = DEFAULT_PROJECT_PAGE_SIZE,
    ) -> ToolSuccess[ProjectsPageData]:
        """List one page of projects for the configured Ravelry account."""
        try:
            with client_factory(settings) as client:
                result = RavelryProjectsService(
                    client,
                    settings.ravelry_username,
                    reference_cache,
                ).list_projects(page=page, page_size=page_size)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[ProjectsPageData](
            data=ProjectsPageData(
                page=page,
                page_size=page_size,
                total=result.total,
                page_count=result.page_count,
                projects=result.projects,
            )
        )

    return list_projects


def create_get_project_handler(
    settings: Settings,
    client_factory: ProjectClientFactory = create_project_client,
    reference_cache: TTLCache | None = None,
) -> Callable[[Annotated[int, Field(gt=0)]], ToolSuccess[ProjectDetailData]]:
    """Build a project-detail handler with its dependencies injected."""

    def get_project(
        project_id: Annotated[int, Field(gt=0)],
    ) -> ToolSuccess[ProjectDetailData]:
        """Return one project by its Ravelry project ID."""
        try:
            with client_factory(settings) as client:
                project = RavelryProjectsService(
                    client,
                    settings.ravelry_username,
                    reference_cache,
                ).get_project(project_id)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[ProjectDetailData](data=ProjectDetailData(project=project))

    return get_project

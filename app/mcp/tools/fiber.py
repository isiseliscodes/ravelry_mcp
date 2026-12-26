"""Read-only MCP tools for the Ravelry fiber stash."""

from collections.abc import Callable
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import FiberDetailData, FiberPageData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.constants import DEFAULT_STASH_PAGE_SIZE, MAX_STASH_PAGE_SIZE
from app.ravelry.errors import RavelryError
from app.ravelry.fiber import RavelryFiberService


def create_list_fiber_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[FiberPageData]]:
    """Build the list_fiber handler with its dependencies injected."""

    def list_fiber(
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_STASH_PAGE_SIZE)
        ] = DEFAULT_STASH_PAGE_SIZE,
    ) -> ToolSuccess[FiberPageData]:
        """List one page of the configured account's fiber stash."""
        try:
            with client_factory(settings) as client:
                result = RavelryFiberService(
                    client, settings.ravelry_username
                ).list_fiber(page=page, page_size=page_size)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[FiberPageData](
            data=FiberPageData(
                page=page,
                page_size=page_size,
                total=result.total,
                page_count=result.page_count,
                fiber_stash=result.entries,
            )
        )

    return list_fiber


def create_get_fiber_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[FiberDetailData]]:
    """Build the get_fiber handler with its dependencies injected."""

    def get_fiber(
        fiber_id: Annotated[int, Field(gt=0)],
    ) -> ToolSuccess[FiberDetailData]:
        """Return one fiber stash entry by its Ravelry fiber ID."""
        try:
            with client_factory(settings) as client:
                entry = RavelryFiberService(
                    client, settings.ravelry_username
                ).get_fiber(fiber_id)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[FiberDetailData](data=FiberDetailData(fiber_stash=entry))

    return get_fiber

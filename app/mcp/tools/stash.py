"""Read-only MCP tools for the Ravelry yarn stash."""

from collections.abc import Callable
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import StashDetailData, StashPageData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.constants import DEFAULT_STASH_PAGE_SIZE, MAX_STASH_PAGE_SIZE
from app.ravelry.errors import RavelryError
from app.ravelry.stash import RavelryStashService


def create_list_stash_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[StashPageData]]:
    """Build the list_stash handler with its dependencies injected."""

    def list_stash(
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_STASH_PAGE_SIZE)
        ] = DEFAULT_STASH_PAGE_SIZE,
        handspun: bool | None = None,
    ) -> ToolSuccess[StashPageData]:
        """List one page of the configured account's yarn stash.

        Set handspun to true for only handspun skeins, or false for only
        commercial yarn; leave it out for everything.
        """
        try:
            with client_factory(settings) as client:
                result = RavelryStashService(
                    client, settings.ravelry_username
                ).list_stash(page=page, page_size=page_size, handspun=handspun)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[StashPageData](
            data=StashPageData(
                page=page,
                page_size=page_size,
                total=result.total,
                page_count=result.page_count,
                stash=result.entries,
            )
        )

    return list_stash


def create_get_stash_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[StashDetailData]]:
    """Build the get_stash handler with its dependencies injected."""

    def get_stash(
        stash_id: Annotated[int, Field(gt=0)],
    ) -> ToolSuccess[StashDetailData]:
        """Return one yarn stash entry by its Ravelry stash ID."""
        try:
            with client_factory(settings) as client:
                entry = RavelryStashService(
                    client, settings.ravelry_username
                ).get_stash(stash_id)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[StashDetailData](data=StashDetailData(stash=entry))

    return get_stash

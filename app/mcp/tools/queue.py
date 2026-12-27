"""Read-only MCP tool for the pattern queue."""

from collections.abc import Callable
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import QueuePageData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.constants import DEFAULT_STASH_PAGE_SIZE, MAX_STASH_PAGE_SIZE
from app.ravelry.errors import RavelryError
from app.ravelry.queue import RavelryQueueService


def create_list_queue_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[QueuePageData]]:
    """Build the list_queue handler with its dependencies injected."""

    def list_queue(
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_STASH_PAGE_SIZE)
        ] = DEFAULT_STASH_PAGE_SIZE,
    ) -> ToolSuccess[QueuePageData]:
        """List one page of the configured account's Ravelry queue.

        The queue holds the patterns the user plans to make, ordered by
        position_in_queue, which starts at 1. The id of an entry is the queue_id
        that move_in_queue and update_queue_entry take; it is not its pattern_id.
        """
        try:
            with client_factory(settings) as client:
                result = RavelryQueueService(
                    client, settings.ravelry_username
                ).list_queue(page=page, page_size=page_size)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[QueuePageData](
            data=QueuePageData(
                page=page,
                page_size=page_size,
                total=result.total,
                page_count=result.page_count,
                queued_projects=result.entries,
            )
        )

    return list_queue

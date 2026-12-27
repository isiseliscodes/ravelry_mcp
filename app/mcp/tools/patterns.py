"""Read-only MCP tool that searches Ravelry's pattern database."""

from collections.abc import Callable
from typing import Annotated

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import PatternsPageData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.constants import DEFAULT_PATTERN_PAGE_SIZE, MAX_PATTERN_PAGE_SIZE
from app.ravelry.errors import RavelryError
from app.ravelry.patterns import RavelryPatternsService


def create_search_patterns_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[PatternsPageData]]:
    """Build the search_patterns handler with its dependencies injected."""

    def search_patterns(
        query: str,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_PATTERN_PAGE_SIZE)
        ] = DEFAULT_PATTERN_PAGE_SIZE,
    ) -> ToolSuccess[PatternsPageData]:
        """Search all patterns on Ravelry by text, such as a name and designer.

        The id of a result is the pattern_id that create_project and
        update_project take. Several patterns can share a name, so check the
        designer (pattern_author) or the permalink, the last part of the
        pattern's address on ravelry.com, before using an id.
        """
        try:
            with client_factory(settings) as client:
                result = RavelryPatternsService(client).search(
                    query, page=page, page_size=page_size
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[PatternsPageData](
            data=PatternsPageData(
                page=page,
                page_size=page_size,
                total=result.total,
                page_count=result.page_count,
                patterns=result.patterns,
            )
        )

    return search_patterns

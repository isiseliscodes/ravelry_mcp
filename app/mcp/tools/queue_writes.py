"""MCP tools that add, move and edit entries of the pattern queue."""

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import QueueEntryData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.errors import RavelryError
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.protocols import RavelryClient
from app.ravelry.queue import RavelryQueueService
from app.ravelry.queue_writes import QueueDetails, RavelryQueueWriteService

QueueId = Annotated[int, Field(gt=0)]
Position = Annotated[int | None, Field(ge=1)]
ClearableField = Literal["notes", "make_for", "start_on", "finish_by"]


def _build_service(
    settings: Settings, client: RavelryClient
) -> RavelryQueueWriteService:
    return RavelryQueueWriteService(
        client,
        RavelryQueueService(client, settings.ravelry_username),
        RavelryPatternsService(client),
        settings.ravelry_username,
    )


def create_add_to_queue_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[QueueEntryData]]:
    """Build the add_to_queue handler with its dependencies injected."""

    def add_to_queue(
        pattern_id: Annotated[int, Field(gt=0)],
        position: Position = None,
        notes: str | None = None,
        make_for: str | None = None,
        start_on: str | None = None,
        finish_by: str | None = None,
    ) -> ToolSuccess[QueueEntryData]:
        """Add a pattern to the configured account's Ravelry queue.

        Find pattern_id with search_patterns. position 1 is the top of the
        queue; without it the pattern goes to the end. make_for says who it is
        for. Dates are YYYY-MM-DD. A pattern already in the queue is rejected
        with its entry and position, so it is never added twice.
        """
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).add(
                    pattern_id,
                    position=position,
                    details=QueueDetails(notes, make_for, start_on, finish_by),
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[QueueEntryData](data=QueueEntryData(queued_project=entry))

    return add_to_queue


def create_move_in_queue_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[QueueEntryData]]:
    """Build the move_in_queue handler with its dependencies injected."""

    def move_in_queue(
        queue_id: QueueId, position: Position = None
    ) -> ToolSuccess[QueueEntryData]:
        """Move an entry of the queue to another position.

        queue_id is the id of an entry from list_queue. position 1 is the top;
        without it the entry goes to the end. No tool can remove an entry. When
        the user asks to delete or remove a pattern from the queue, move it to
        the end with this tool, and tell them that it was moved to the end and
        is still in the queue.
        """
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).move(queue_id, position)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[QueueEntryData](data=QueueEntryData(queued_project=entry))

    return move_in_queue


def create_update_queue_entry_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[QueueEntryData]]:
    """Build the update_queue_entry handler with its dependencies injected."""

    def update_queue_entry(
        queue_id: QueueId,
        notes: str | None = None,
        make_for: str | None = None,
        start_on: str | None = None,
        finish_by: str | None = None,
        clear_fields: list[ClearableField] | None = None,
    ) -> ToolSuccess[QueueEntryData]:
        """Update the details of a queue entry; omitted fields stay as is.

        queue_id is the id of an entry from list_queue. make_for says who it is
        for. Dates are YYYY-MM-DD. To empty a field, list it in clear_fields
        instead of passing an empty value. Use move_in_queue for the position.
        """
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).update(
                    queue_id,
                    QueueDetails(notes, make_for, start_on, finish_by),
                    clear_fields or (),
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[QueueEntryData](data=QueueEntryData(queued_project=entry))

    return update_queue_entry

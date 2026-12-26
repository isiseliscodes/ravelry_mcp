"""MCP tools that create and update fiber stash entries."""

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import FiberDetailData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.errors import RavelryError
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.fiber_writes import FiberChanges, RavelryFiberWriteService
from app.ravelry.protocols import RavelryClient

ClearableFiberField = Literal["fiber_company_name", "colorway", "location", "notes"]


def _build_service(
    settings: Settings, client: RavelryClient
) -> RavelryFiberWriteService:
    username = settings.ravelry_username
    return RavelryFiberWriteService(
        client, RavelryFiberService(client, username), username
    )


def create_create_fiber_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[FiberDetailData]]:
    """Build the create_fiber handler with its dependencies injected."""

    def create_fiber(
        name: str,
        fiber_company_name: str | None = None,
        colorway: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        status: int | str | None = None,
    ) -> ToolSuccess[FiberDetailData]:
        """Add fiber to the configured account's stash.

        status accepts a name or ID: In stash (1), All used up (2), Will trade
        or sell (3), Traded/sold/gifted (4) or In progress (5). Ravelry's API
        cannot save the fiber's weight; put it in notes or add it on the
        website. Calling this twice creates two entries.
        """
        changes = FiberChanges(
            name=name,
            fiber_company_name=fiber_company_name,
            colorway=colorway,
            location=location,
            notes=notes,
            status=status,
        )
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).create_fiber(changes)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[FiberDetailData](data=FiberDetailData(fiber_stash=entry))

    return create_fiber


def create_update_fiber_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[FiberDetailData]]:
    """Build the update_fiber handler with its dependencies injected."""

    def update_fiber(
        fiber_id: Annotated[int, Field(gt=0)],
        name: str | None = None,
        fiber_company_name: str | None = None,
        colorway: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        status: int | str | None = None,
        clear_fields: list[ClearableFiberField] | None = None,
    ) -> ToolSuccess[FiberDetailData]:
        """Update a fiber stash entry; omitted fields stay as they are.

        status accepts the same names and IDs as create_fiber. notes replaces
        the existing notes. Changing the name or company also changes the
        entry's web address. To empty fiber_company_name, colorway, location or
        notes, list them in clear_fields.
        """
        changes = FiberChanges(
            name=name,
            fiber_company_name=fiber_company_name,
            colorway=colorway,
            location=location,
            notes=notes,
            status=status,
        )
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).update_fiber(
                    fiber_id, changes, clear_fields or ()
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[FiberDetailData](data=FiberDetailData(fiber_stash=entry))

    return update_fiber

"""MCP tools that create and update yarn stash entries."""

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import StashDetailData, ToolSuccess
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.errors import RavelryError
from app.ravelry.protocols import RavelryClient
from app.ravelry.stash import RavelryStashService
from app.ravelry.stash_input import StashChanges
from app.ravelry.stash_writes import RavelryStashWriteService

RavelryId = Annotated[int, Field(gt=0)]
Quantity = Annotated[float | None, Field(gt=0)]
ClearableStashField = Literal["colorway", "dye_lot", "location", "notes", "tags"]


def _build_service(
    settings: Settings, client: RavelryClient
) -> RavelryStashWriteService:
    username = settings.ravelry_username
    return RavelryStashWriteService(
        client, RavelryStashService(client, username), username
    )


def create_create_stash_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[StashDetailData]]:
    """Build the create_stash handler with its dependencies injected."""

    def create_stash(
        name: str | None = None,
        yarn_id: RavelryId | None = None,
        handspun: bool = False,
        status: int | str | None = None,
        colorway: str | None = None,
        dye_lot: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        skeins: Quantity = None,
        yards_per_skein: Quantity = None,
        meters_per_skein: Quantity = None,
        grams_per_skein: Quantity = None,
        ounces_per_skein: Quantity = None,
    ) -> ToolSuccess[StashDetailData]:
        """Add yarn to the configured account's stash.

        Give a name (for handspun or unlisted yarn) or the yarn_id of a yarn in
        Ravelry's database, not both. status accepts a name or ID: In stash (1),
        All used up (2), Will trade or sell (3), Traded/sold/gifted (4) or,
        only for handspun, In progress (5). Tags cannot contain spaces. Calling
        this twice creates two entries.
        """
        changes = StashChanges(
            name=name,
            yarn_id=yarn_id,
            handspun=handspun,
            status=status,
            colorway=colorway,
            dye_lot=dye_lot,
            location=location,
            notes=notes,
            tags=tags,
            skeins=skeins,
            yards_per_skein=yards_per_skein,
            meters_per_skein=meters_per_skein,
            grams_per_skein=grams_per_skein,
            ounces_per_skein=ounces_per_skein,
        )
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).create_stash(changes)
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[StashDetailData](data=StashDetailData(stash=entry))

    return create_stash


def create_update_stash_handler(
    settings: Settings,
    client_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[StashDetailData]]:
    """Build the update_stash handler with its dependencies injected."""

    def update_stash(
        stash_id: RavelryId,
        name: str | None = None,
        yarn_id: RavelryId | None = None,
        handspun: bool | None = None,
        status: int | str | None = None,
        colorway: str | None = None,
        dye_lot: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        skeins: Quantity = None,
        yards_per_skein: Quantity = None,
        meters_per_skein: Quantity = None,
        grams_per_skein: Quantity = None,
        ounces_per_skein: Quantity = None,
        clear_fields: list[ClearableStashField] | None = None,
    ) -> ToolSuccess[StashDetailData]:
        """Update a yarn stash entry; omitted fields stay as they are.

        status accepts the same names and IDs as create_stash. tags replaces the
        whole list. Renaming also changes the entry's web address. To empty
        colorway, dye_lot, location, notes or tags, list them in clear_fields.
        """
        changes = StashChanges(
            name=name,
            yarn_id=yarn_id,
            handspun=handspun,
            status=status,
            colorway=colorway,
            dye_lot=dye_lot,
            location=location,
            notes=notes,
            tags=tags,
            skeins=skeins,
            yards_per_skein=yards_per_skein,
            meters_per_skein=meters_per_skein,
            grams_per_skein=grams_per_skein,
            ounces_per_skein=ounces_per_skein,
        )
        try:
            with client_factory(settings) as client:
                entry = _build_service(settings, client).update_stash(
                    stash_id, changes, clear_fields or ()
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[StashDetailData](data=StashDetailData(stash=entry))

    return update_stash

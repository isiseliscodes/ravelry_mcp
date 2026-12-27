"""MCP tools for handspun projects, on top of the local handspun API."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Annotated, Any, Literal

from pydantic import Field

from app.config import Settings
from app.handspun.client import HandspunClient, HttpHandspunClient
from app.handspun.constants import (
    MAX_PAGE,
    MAX_PAGE_SIZE,
    MAX_PROGRESS,
    MIN_PROGRESS,
    STATUS_ENTRIES,
)
from app.handspun.errors import HandspunError
from app.handspun.workflow import HandspunWorkflow
from app.mcp.errors import to_tool_error
from app.mcp.schemas import (
    FinishedHandspunData,
    HandspunDetailData,
    HandspunPageData,
    ToolSuccess,
)
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.ravelry.errors import RavelryError, RavelryValidationError
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.project_input import resolve_reference_id
from app.ravelry.stash import RavelryStashService
from app.ravelry.stash_input import StashChanges
from app.ravelry.stash_writes import RavelryStashWriteService

HandspunClientFactory = Callable[[Settings], AbstractContextManager[HandspunClient]]
PositiveInteger = Annotated[int, Field(gt=0)]
Quantity = Annotated[float | None, Field(gt=0)]
Progress = Annotated[int | None, Field(ge=MIN_PROGRESS, le=MAX_PROGRESS)]
Grist = Annotated[float | None, Field(gt=0, description="Yards per pound")]
Wpi = Annotated[PositiveInteger | None, Field(description="Wraps per inch")]
Twist = Literal["S", "Z"] | None
ClearableHandspunField = Literal[
    "started",
    "completed",
    "notes",
    "grist",
    "wpi",
    "twist_direction",
    "plies",
    "tools",
    "skein_names",
    "fiber_stash_id",
    "stash_id",
    "ravelry_id",
]
DEFAULT_TOOL_PAGE_SIZE = 20


def create_handspun_client(settings: Settings) -> AbstractContextManager[Any]:
    """Create the client for the configured handspun API."""
    return HttpHandspunClient(settings.handspun_api_url, settings.ravelry_username)


@contextmanager
def _tool_errors() -> Iterator[None]:
    try:
        yield
    except (RavelryError, HandspunError) as exc:
        raise to_tool_error(exc) from exc


def _given(**fields: Any) -> dict[str, Any]:
    """Keep the arguments that were given and resolve the status to its ID.

    Blank text is rejected: the API would read it as "clear this field".
    """
    given = {name: value for name, value in fields.items() if value is not None}
    blank = [k for k, v in given.items() if isinstance(v, str) and not v.strip()]
    if blank:
        raise RavelryValidationError(
            f"Blank text is not allowed for {', '.join(blank)}. Leave out the "
            "fields that should not change."
        )
    if "status" in given:
        given["project_status_id"] = resolve_reference_id(
            given.pop("status"), STATUS_ENTRIES, "status"
        )
    return given


@contextmanager
def _open_workflow(
    settings: Settings,
    handspun_factory: HandspunClientFactory,
    ravelry_factory: RavelryClientFactory,
) -> Iterator[HandspunWorkflow]:
    username = settings.ravelry_username
    with handspun_factory(settings) as handspun, ravelry_factory(settings) as ravelry:
        stash = RavelryStashService(ravelry, username)
        yield HandspunWorkflow(
            handspun,
            RavelryFiberService(ravelry, username),
            stash,
            RavelryStashWriteService(ravelry, stash, username),
            settings.handspun_lock_file,
        )


def create_list_handspun_handler(
    settings: Settings,
    handspun_factory: HandspunClientFactory = create_handspun_client,
) -> Callable[..., ToolSuccess[HandspunPageData]]:
    """Build the list_handspun handler with its dependencies injected."""

    def list_handspun(
        page: Annotated[int, Field(ge=1, le=MAX_PAGE)] = 1,
        page_size: Annotated[
            int, Field(ge=1, le=MAX_PAGE_SIZE)
        ] = DEFAULT_TOOL_PAGE_SIZE,
    ) -> ToolSuccess[HandspunPageData]:
        """List one page of handspun projects, newest first.

        They are stored on this computer, because Ravelry's API does not expose
        handspun projects.
        """
        with _tool_errors(), handspun_factory(settings) as handspun:
            result = handspun.list_projects(page=page, page_size=page_size)
        paginator = result["paginator"]
        return ToolSuccess[HandspunPageData](
            data=HandspunPageData(
                page=page,
                page_size=page_size,
                total=paginator["results"],
                page_count=paginator["page_count"],
                handspun_projects=result["handspun_projects"],
            )
        )

    return list_handspun


def create_get_handspun_handler(
    settings: Settings,
    handspun_factory: HandspunClientFactory = create_handspun_client,
) -> Callable[..., ToolSuccess[HandspunDetailData]]:
    """Build the get_handspun handler with its dependencies injected."""

    def get_handspun(project_id: PositiveInteger) -> ToolSuccess[HandspunDetailData]:
        """Return one handspun project by its local ID."""
        with _tool_errors(), handspun_factory(settings) as handspun:
            project = handspun.get_project(project_id)
        return ToolSuccess[HandspunDetailData](
            data=HandspunDetailData(handspun_project=project)
        )

    return get_handspun


def create_create_handspun_handler(
    settings: Settings,
    handspun_factory: HandspunClientFactory = create_handspun_client,
    ravelry_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[HandspunDetailData]]:
    """Build the create_handspun handler with its dependencies injected."""

    def create_handspun(
        name: str,
        fiber_stash_id: PositiveInteger | None = None,
        progress: Progress = None,
        started: str | None = None,
        notes: str | None = None,
        grist: Grist = None,
        wpi: Wpi = None,
        twist_direction: Twist = None,
        plies: PositiveInteger | None = None,
        tools: list[str] | None = None,
        skein_names: list[str] | None = None,
    ) -> ToolSuccess[HandspunDetailData]:
        """Start a handspun project, stored on this computer.

        fiber_stash_id is the ID of the source fiber in the fiber stash (see
        list_fiber) and must exist. started is a date, YYYY-MM-DD. Calling this
        twice creates two projects.
        """
        with (
            _tool_errors(),
            _open_workflow(settings, handspun_factory, ravelry_factory) as workflow,
        ):
            project = workflow.create_project(
                _given(
                    name=name,
                    fiber_stash_id=fiber_stash_id,
                    progress=progress,
                    started=started,
                    notes=notes,
                    grist=grist,
                    wpi=wpi,
                    twist_direction=twist_direction,
                    plies=plies,
                    tools=tools,
                    skein_names=skein_names,
                )
            )
        return ToolSuccess[HandspunDetailData](
            data=HandspunDetailData(handspun_project=project)
        )

    return create_handspun


def create_update_handspun_handler(
    settings: Settings,
    handspun_factory: HandspunClientFactory = create_handspun_client,
    ravelry_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[HandspunDetailData]]:
    """Build the update_handspun_progress handler with its dependencies injected."""

    def update_handspun_progress(
        project_id: PositiveInteger,
        progress: Progress = None,
        status: int | str | None = None,
        name: str | None = None,
        fiber_stash_id: PositiveInteger | None = None,
        stash_id: PositiveInteger | None = None,
        started: str | None = None,
        completed: str | None = None,
        notes: str | None = None,
        grist: Grist = None,
        wpi: Wpi = None,
        twist_direction: Twist = None,
        plies: PositiveInteger | None = None,
        tools: list[str] | None = None,
        skein_names: list[str] | None = None,
        clear_fields: list[ClearableHandspunField] | None = None,
        ravelry_id: PositiveInteger | None = None,
        synchronized: bool | None = None,
    ) -> ToolSuccess[HandspunDetailData]:
        """Update a handspun project; omitted fields stay as they are.

        status is In progress (1), Hibernating (3) or Frogged (4). To finish a
        project use finish_handspun. tools and skein_names replace the whole
        list. stash_id links yarn that is already in the yarn stash. To empty a
        field, list it in clear_fields.

        ravelry_id is the ID of this handspun project on Ravelry. Its page,
        ravelry.com/people/{username}/handspun/{ravelry_id}, keeps working after
        a rename there. Once the project on Ravelry uses its source fiber,
        get_fiber shows the ID as spinning_project_id in fiber_packs. Several
        projects can use one fiber: open the page to check that it is the right
        one, and ask the user if in doubt.

        Set synchronized to true only after checking on ravelry.com that the
        project there has the same data. It can be sent with ravelry_id but not
        with other changes; any later change to the data sets it back to false.
        """
        with _tool_errors():
            fields = _given(
                progress=progress,
                status=status,
                name=name,
                fiber_stash_id=fiber_stash_id,
                stash_id=stash_id,
                started=started,
                completed=completed,
                notes=notes,
                grist=grist,
                wpi=wpi,
                twist_direction=twist_direction,
                plies=plies,
                tools=tools,
                skein_names=skein_names,
                ravelry_id=ravelry_id,
                synchronized=synchronized,
            )
            conflicts = sorted(set(clear_fields or ()) & set(fields))
            if conflicts:
                raise RavelryValidationError(
                    f"Cannot both set and clear {', '.join(conflicts)}."
                )
            fields.update(dict.fromkeys(clear_fields or ()))
            with _open_workflow(
                settings, handspun_factory, ravelry_factory
            ) as workflow:
                project = workflow.update_project(project_id, fields)
        return ToolSuccess[HandspunDetailData](
            data=HandspunDetailData(handspun_project=project)
        )

    return update_handspun_progress


def create_finish_handspun_handler(
    settings: Settings,
    handspun_factory: HandspunClientFactory = create_handspun_client,
    ravelry_factory: RavelryClientFactory = create_ravelry_client,
) -> Callable[..., ToolSuccess[FinishedHandspunData]]:
    """Build the finish_handspun handler with its dependencies injected."""

    def finish_handspun(
        project_id: PositiveInteger,
        completed: str | None = None,
        yarn_name: str | None = None,
        colorway: str | None = None,
        location: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        skeins: Quantity = None,
        yards_per_skein: Quantity = None,
        meters_per_skein: Quantity = None,
        grams_per_skein: Quantity = None,
        ounces_per_skein: Quantity = None,
    ) -> ToolSuccess[FinishedHandspunData]:
        """Finish a handspun project and add its yarn to the Ravelry stash.

        completed is a date, YYYY-MM-DD; without it today is used. The other
        fields describe the yarn stash entry, which is named after the project
        unless yarn_name is given. It gets a tag starting with "handspun-" that
        identifies the project, so repeating the call never creates a second
        entry. If the entry already exists it is returned unchanged; use
        update_stash to edit it.
        """
        skein = StashChanges(
            name=yarn_name,
            colorway=colorway,
            location=location,
            notes=notes,
            tags=tags,
            skeins=skeins,
            yards_per_skein=yards_per_skein,
            meters_per_skein=meters_per_skein,
            grams_per_skein=grams_per_skein,
            ounces_per_skein=ounces_per_skein,
        )
        with (
            _tool_errors(),
            _open_workflow(settings, handspun_factory, ravelry_factory) as workflow,
        ):
            finished = workflow.finish_project(
                project_id, skein, **_given(completed=completed)
            )
        return ToolSuccess[FinishedHandspunData](
            data=FinishedHandspunData(
                handspun_project=finished.project,
                stash=finished.stash,
                stash_created=finished.stash_created,
            )
        )

    return finish_handspun

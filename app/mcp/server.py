"""MCP server construction and tool registration."""

from collections.abc import Callable
from datetime import datetime

from mcp.types import ToolAnnotations

from app.config import Settings
from app.mcp.tools.clients import RavelryClientFactory, create_ravelry_client
from app.mcp.tools.fiber import create_get_fiber_handler, create_list_fiber_handler
from app.mcp.tools.fiber_writes import (
    create_create_fiber_handler,
    create_update_fiber_handler,
)
from app.mcp.tools.handspun import (
    HandspunClientFactory,
    create_create_handspun_handler,
    create_finish_handspun_handler,
    create_get_handspun_handler,
    create_handspun_client,
    create_list_handspun_handler,
    create_update_handspun_handler,
)
from app.mcp.tools.patterns import create_search_patterns_handler
from app.mcp.tools.photos import create_add_project_photo_handler
from app.mcp.tools.project_writes import (
    create_create_project_handler,
    create_update_project_handler,
)
from app.mcp.tools.projects import (
    create_get_project_handler,
    create_list_projects_handler,
)
from app.mcp.tools.queue import create_list_queue_handler
from app.mcp.tools.queue_writes import (
    create_add_to_queue_handler,
    create_move_in_queue_handler,
    create_update_queue_entry_handler,
)
from app.mcp.tools.stash import create_get_stash_handler, create_list_stash_handler
from app.mcp.tools.stash_writes import (
    create_create_stash_handler,
    create_update_stash_handler,
)
from app.mcp.tools.whoami import ClientFactory, create_whoami_handler
from app.ravelry.cache import TTLCache
from app.ravelry.constants import REFERENCE_DATA_TTL_SECONDS
from app.ravelry.project_writes import utc_now
from mcp.server import MCPServer


def create_mcp_server(
    settings: Settings,
    *,
    client_factory: ClientFactory | None = None,
    ravelry_client_factory: RavelryClientFactory | None = None,
    handspun_client_factory: HandspunClientFactory = create_handspun_client,
    clock: Callable[[], datetime] = utc_now,
) -> MCPServer:
    """Create the MCP server and register its supported tools."""
    server = MCPServer("Ravelry MCP connector")
    if client_factory is None:
        handler = create_whoami_handler(settings)
    else:
        handler = create_whoami_handler(settings, client_factory)
    server.tool(
        title="Verify Ravelry account",
        annotations=ToolAnnotations(read_only_hint=True),
    )(handler)
    ravelry_factory = ravelry_client_factory or create_ravelry_client
    reference_cache = TTLCache(REFERENCE_DATA_TTL_SECONDS)
    server.tool(
        title="List knitting projects",
        annotations=ToolAnnotations(read_only_hint=True),
    )(
        create_list_projects_handler(
            settings,
            ravelry_factory,
            reference_cache,
        )
    )
    server.tool(
        title="Get knitting project",
        annotations=ToolAnnotations(read_only_hint=True),
    )(
        create_get_project_handler(
            settings,
            ravelry_factory,
            reference_cache,
        )
    )
    server.tool(
        title="Create knitting project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_create_project_handler(settings, ravelry_factory, reference_cache, clock))
    server.tool(
        title="Update knitting project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_project_handler(settings, ravelry_factory, reference_cache, clock))
    server.tool(
        title="Add photo to knitting project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_add_project_photo_handler(settings, ravelry_factory))
    server.tool(
        title="Search patterns",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_search_patterns_handler(settings, ravelry_factory))
    _register_stash_tools(server, settings, ravelry_factory)
    _register_fiber_tools(server, settings, ravelry_factory)
    _register_queue_tools(server, settings, ravelry_factory)
    _register_handspun_tools(server, settings, handspun_client_factory, ravelry_factory)
    return server


def _register_stash_tools(
    server: MCPServer, settings: Settings, client_factory: RavelryClientFactory
) -> None:
    server.tool(
        title="List yarn stash",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_list_stash_handler(settings, client_factory))
    server.tool(
        title="Get yarn stash entry",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_get_stash_handler(settings, client_factory))
    server.tool(
        title="Create yarn stash entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_create_stash_handler(settings, client_factory))
    server.tool(
        title="Update yarn stash entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_stash_handler(settings, client_factory))


def _register_fiber_tools(
    server: MCPServer, settings: Settings, client_factory: RavelryClientFactory
) -> None:
    server.tool(
        title="List fiber stash",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_list_fiber_handler(settings, client_factory))
    server.tool(
        title="Get fiber stash entry",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_get_fiber_handler(settings, client_factory))
    server.tool(
        title="Create fiber stash entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_create_fiber_handler(settings, client_factory))
    server.tool(
        title="Update fiber stash entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_fiber_handler(settings, client_factory))


def _register_queue_tools(
    server: MCPServer, settings: Settings, client_factory: RavelryClientFactory
) -> None:
    server.tool(
        title="List pattern queue",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_list_queue_handler(settings, client_factory))
    server.tool(
        title="Add pattern to queue",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_add_to_queue_handler(settings, client_factory))
    server.tool(
        title="Move queue entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_move_in_queue_handler(settings, client_factory))
    server.tool(
        title="Update queue entry",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_queue_entry_handler(settings, client_factory))


def _register_handspun_tools(
    server: MCPServer,
    settings: Settings,
    handspun_factory: HandspunClientFactory,
    ravelry_factory: RavelryClientFactory,
) -> None:
    server.tool(
        title="List handspun projects",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_list_handspun_handler(settings, handspun_factory))
    server.tool(
        title="Get handspun project",
        annotations=ToolAnnotations(read_only_hint=True),
    )(create_get_handspun_handler(settings, handspun_factory))
    server.tool(
        title="Create handspun project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_create_handspun_handler(settings, handspun_factory, ravelry_factory))
    server.tool(
        title="Update handspun project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_handspun_handler(settings, handspun_factory, ravelry_factory))
    server.tool(
        title="Finish handspun project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_finish_handspun_handler(settings, handspun_factory, ravelry_factory))

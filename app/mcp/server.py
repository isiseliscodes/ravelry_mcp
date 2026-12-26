"""MCP server construction and tool registration."""

from collections.abc import Callable
from datetime import datetime

from mcp.types import ToolAnnotations

from app.config import Settings
from app.mcp.tools.project_writes import (
    create_create_project_handler,
    create_update_project_handler,
)
from app.mcp.tools.projects import (
    ProjectClientFactory,
    create_get_project_handler,
    create_list_projects_handler,
    create_project_client,
)
from app.mcp.tools.whoami import ClientFactory, create_whoami_handler
from app.ravelry.constants import PROJECT_REFERENCE_DATA_TTL_SECONDS
from app.ravelry.project_writes import utc_now
from app.ravelry.projects import TTLCache
from mcp.server import MCPServer


def create_mcp_server(
    settings: Settings,
    *,
    client_factory: ClientFactory | None = None,
    project_client_factory: ProjectClientFactory | None = None,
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
    project_factory = project_client_factory or create_project_client
    reference_cache = TTLCache(PROJECT_REFERENCE_DATA_TTL_SECONDS)
    server.tool(
        title="List knitting projects",
        annotations=ToolAnnotations(read_only_hint=True),
    )(
        create_list_projects_handler(
            settings,
            project_factory,
            reference_cache,
        )
    )
    server.tool(
        title="Get knitting project",
        annotations=ToolAnnotations(read_only_hint=True),
    )(
        create_get_project_handler(
            settings,
            project_factory,
            reference_cache,
        )
    )
    server.tool(
        title="Create knitting project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False
        ),
    )(create_create_project_handler(settings, project_factory, reference_cache, clock))
    server.tool(
        title="Update knitting project",
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=True
        ),
    )(create_update_project_handler(settings, project_factory, reference_cache, clock))
    return server

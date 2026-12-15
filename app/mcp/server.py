"""MCP server construction and tool registration."""

from mcp.types import ToolAnnotations

from app.config import Settings
from app.mcp.tools.projects import (
    ProjectClientFactory,
    create_get_project_handler,
    create_list_projects_handler,
    create_project_client,
)
from app.mcp.tools.whoami import ClientFactory, create_whoami_handler
from app.ravelry.constants import PROJECT_REFERENCE_DATA_TTL_SECONDS
from app.ravelry.projects import TTLCache
from mcp.server import MCPServer


def create_mcp_server(
    settings: Settings,
    *,
    client_factory: ClientFactory | None = None,
    project_client_factory: ProjectClientFactory | None = None,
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
    return server

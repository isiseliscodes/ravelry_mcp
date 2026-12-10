"""MCP server construction and tool registration."""

from mcp.types import ToolAnnotations

from app.config import Settings
from app.mcp.tools.whoami import ClientFactory, create_whoami_handler
from mcp.server import MCPServer


def create_mcp_server(
    settings: Settings,
    *,
    client_factory: ClientFactory | None = None,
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
    return server

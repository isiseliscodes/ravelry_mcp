"""The whoami MCP tool."""

from collections.abc import Callable
from contextlib import AbstractContextManager

from app.config import Settings
from app.mcp.errors import to_tool_error
from app.mcp.schemas import ToolSuccess, WhoamiData
from app.ravelry.account import RavelryAccountService
from app.ravelry.client import HttpRavelryClient
from app.ravelry.errors import RavelryError
from app.ravelry.protocols import CurrentUserClient

ClientFactory = Callable[[Settings], AbstractContextManager[CurrentUserClient]]


def _create_client(settings: Settings) -> AbstractContextManager[CurrentUserClient]:
    return HttpRavelryClient(
        settings.ravelry_access_key,
        settings.ravelry_personal_key,
    )


def create_whoami_handler(
    settings: Settings,
    client_factory: ClientFactory = _create_client,
) -> Callable[[], ToolSuccess[WhoamiData]]:
    """Build a tool handler with its dependencies provided by the composition root."""

    def whoami() -> ToolSuccess[WhoamiData]:
        """Return the username of the configured Ravelry account."""
        try:
            with client_factory(settings) as client:
                username = RavelryAccountService(client).verify_configured_username(
                    settings.ravelry_username
                )
        except RavelryError as exc:
            raise to_tool_error(exc) from exc
        return ToolSuccess[WhoamiData](data=WhoamiData(username=username))

    return whoami

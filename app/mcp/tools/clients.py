"""How MCP tools obtain a Ravelry client."""

from collections.abc import Callable
from contextlib import AbstractContextManager

from app.config import Settings
from app.ravelry.client import HttpRavelryClient
from app.ravelry.protocols import RavelryClient

RavelryClientFactory = Callable[[Settings], AbstractContextManager[RavelryClient]]


def create_ravelry_client(settings: Settings) -> AbstractContextManager[RavelryClient]:
    """Create the HTTP client with the configured credentials."""
    return HttpRavelryClient(
        settings.ravelry_access_key,
        settings.ravelry_personal_key,
    )

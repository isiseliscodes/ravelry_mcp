"""Account-level operations built on the Ravelry client interface."""

from collections.abc import Mapping

from app.ravelry.errors import RavelryAccountMismatch, RavelryResponseError
from app.ravelry.protocols import CurrentUserClient


class RavelryAccountService:
    """Resolve and validate the identity authenticated by the API credentials."""

    def __init__(self, client: CurrentUserClient) -> None:
        self._client = client

    def verify_configured_username(self, configured_username: str) -> str:
        """Return the API username, raising if it differs from configuration."""
        response = self._client.get_current_user()
        user = response.get("user")
        if not isinstance(user, Mapping):
            raise RavelryResponseError(
                "Ravelry current-user response did not contain a user object"
            )

        username = user.get("username")
        if not isinstance(username, str) or not username.strip():
            raise RavelryResponseError(
                "Ravelry current-user response did not contain a valid username"
            )
        if username != configured_username:
            raise RavelryAccountMismatch(
                "Ravelry authenticated a different account than RAVELRY_USERNAME: "
                f"API returned {username!r}, configured value is "
                f"{configured_username!r}. Check the credentials in .env."
            )
        return username

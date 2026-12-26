"""HTTP client for the handspun API, the only way the MCP tools reach it."""

from collections.abc import Mapping
from typing import Any, Protocol, Self
from urllib.parse import quote

import httpx

from app.handspun.constants import DEFAULT_PAGE_SIZE
from app.handspun.errors import (
    HandspunNotFound,
    HandspunUnavailable,
    HandspunValidationError,
)
from app.ravelry.client import normalize_nulls
from app.ravelry.writes import encode_data


class HandspunClient(Protocol):
    """Operations of the handspun API for one account."""

    def list_projects(
        self, *, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> dict[str, Any]: ...

    def get_project(self, project_id: int) -> dict[str, Any]: ...

    def create_project(self, fields: Mapping[str, Any]) -> dict[str, Any]: ...

    def update_project(
        self, project_id: int, fields: Mapping[str, Any]
    ) -> dict[str, Any]: ...


class HttpHandspunClient:
    """Call the API with httpx. Ravelry credentials are never sent to it."""

    def __init__(
        self,
        base_url: str,
        username: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/people/{quote(username, safe='')}"
            "/handspun",
            timeout=httpx.Timeout(10.0, connect=5.0),
            transport=transport,
            trust_env=False,  # a proxy could not reach the local API
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def list_projects(
        self, *, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> dict[str, Any]:
        """Return one page: handspun_projects and a paginator."""
        return self._send(
            "GET", "/list.json", params={"page": page, "page_size": page_size}
        )

    def get_project(self, project_id: int) -> dict[str, Any]:
        """Return one project."""
        return self._project(self._send("GET", f"/{project_id}.json"))

    def create_project(self, fields: Mapping[str, Any]) -> dict[str, Any]:
        """Create a project and return it."""
        return self._project(
            self._send("POST", "/create.json", data=encode_data(fields))
        )

    def update_project(
        self, project_id: int, fields: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Change the given fields of a project and return it."""
        return self._project(
            self._send("POST", f"/{project_id}.json", data=encode_data(fields))
        )

    def _send(self, method: str, path: str, **arguments: Any) -> dict[str, Any]:
        try:
            response = self._http.request(method, path, **arguments)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise HandspunUnavailable(
                "The local handspun API is not running. Start it with "
                "'docker compose up -d handspun-api' in the project folder."
            ) from exc
        except httpx.RequestError as exc:
            raise HandspunUnavailable(
                "The local handspun API did not answer. A change may have been "
                "saved: check the project before trying again."
            ) from exc
        try:
            body = normalize_nulls(response.json())
        except ValueError:
            body = None
        messages = _messages(body)
        if response.status_code == 400 and messages:
            raise HandspunValidationError(*messages)
        if response.status_code == 404:
            raise HandspunNotFound(*(messages or ["Not found."]))
        if not response.is_success or not isinstance(body, dict):
            raise HandspunUnavailable(
                f"The local handspun API failed with HTTP {response.status_code}.",
                *messages,
            )
        return body

    @staticmethod
    def _project(body: dict[str, Any]) -> dict[str, Any]:
        project = body.get("handspun_project")
        if not isinstance(project, dict):
            raise HandspunUnavailable(
                "The local handspun API answered in an unexpected format."
            )
        return project


def _messages(body: Any) -> list[str]:
    errors = body.get("errors") if isinstance(body, dict) else None
    return [str(error) for error in errors] if isinstance(errors, list) else []

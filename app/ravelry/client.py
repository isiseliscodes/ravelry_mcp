"""Small, testable HTTP client for the Ravelry API."""

from collections.abc import Iterator, Mapping
from typing import Any, Protocol

import httpx

BASE_URL = "https://api.ravelry.com"
DEFAULT_PAGE_SIZE = 100
MAX_READ_ATTEMPTS = 3


class RavelryError(Exception):
    """Base class for errors returned by Ravelry."""


class RavelryBadRequest(RavelryError):
    """Ravelry rejected the request (400)."""


class RavelryForbidden(RavelryError):
    """Credentials do not allow this request (403)."""


class RavelryNotFound(RavelryError):
    """The requested resource does not exist (404)."""


class RavelryMethodNotAllowed(RavelryError):
    """The endpoint does not allow this HTTP method (405)."""


class RavelryUnavailable(RavelryError):
    """Ravelry remained unavailable after read retries (503)."""


class RavelryUnexpectedStatus(RavelryError):
    """An unexpected non-success status was returned."""


class RavelryClientInterface(Protocol):
    """Operations required by application code, independent of httpx."""

    def get_current_user(self) -> dict[str, Any]: ...

    def get(self, path: str, *, params: Mapping[str, Any] | None = None) -> Any: ...

    def post(self, path: str, *, data: Mapping[str, Any] | None = None) -> Any: ...


def normalize_nulls(value: Any) -> Any:
    """Recursively turn JSON nulls into empty strings for downstream fallbacks."""
    if value is None:
        return ""
    if isinstance(value, dict):
        return {key: normalize_nulls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_nulls(item) for item in value]
    return value


def get_value_or_empty(values: Mapping[str, Any], key: str) -> Any:
    """Read an optional field, treating a missing key and JSON null alike."""
    return normalize_nulls(values.get(key))


class RavelryClient:
    """Synchronous Ravelry client using personal-key Basic Authentication."""

    def __init__(
        self,
        access_key: str,
        personal_key: str,
        *,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            auth=(access_key, personal_key),
            headers={"Accept": "application/json"},
            timeout=20.0,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "RavelryClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get(self, path: str, *, params: Mapping[str, Any] | None = None) -> Any:
        """Fetch a resource, retrying only transient 503 read responses."""
        for attempt in range(MAX_READ_ATTEMPTS):
            response = self._http.get(path, params=params)
            if response.status_code != 503 or attempt == MAX_READ_ATTEMPTS - 1:
                return self._decode(response)
        raise AssertionError("unreachable")

    def post(self, path: str, *, data: Mapping[str, Any] | None = None) -> Any:
        """Submit a request once; writes are never automatically retried."""
        return self._decode(self._http.post(path, data=data))

    def get_current_user(self) -> dict[str, Any]:
        """Return the authenticated user's profile."""
        return self.get("/current_user.json")

    def iter_pages(
        self,
        path: str,
        *,
        collection_key: str,
        params: Mapping[str, Any] | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]:
        """Yield collection items until a page contains fewer than page_size."""
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        page = 1
        while True:
            page_params = dict(params or {})
            page_params.update(page=page, page_size=page_size)
            payload = self.get(path, params=page_params)
            items = payload.get(collection_key, [])
            if not isinstance(items, list):
                raise RavelryError(
                    f"Expected a list in response field {collection_key!r}"
                )
            yield from items
            if len(items) < page_size:
                break
            page += 1

    @staticmethod
    def _decode(response: httpx.Response) -> Any:
        errors: dict[int, type[RavelryError]] = {
            400: RavelryBadRequest,
            403: RavelryForbidden,
            404: RavelryNotFound,
            405: RavelryMethodNotAllowed,
            503: RavelryUnavailable,
        }
        error_type = errors.get(response.status_code)
        if error_type:
            raise error_type(f"Ravelry returned HTTP {response.status_code}")
        if response.is_error:
            raise RavelryUnexpectedStatus(
                f"Ravelry returned HTTP {response.status_code}"
            )
        if not response.content:
            return {}
        try:
            return normalize_nulls(response.json())
        except ValueError as exc:
            raise RavelryError("Ravelry returned invalid JSON") from exc

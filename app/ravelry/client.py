"""HTTP implementation of the Ravelry API client interface."""

from collections.abc import Callable, Iterator, Mapping
from time import sleep
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.ravelry.constants import (
    BASE_URL,
    DEFAULT_PAGE_SIZE,
    INITIAL_RETRY_DELAY_SECONDS,
    MAX_READ_ATTEMPTS,
    UPLOAD_TIMEOUT_SECONDS,
)
from app.ravelry.errors import (
    RavelryBadRequest,
    RavelryConnectionError,
    RavelryError,
    RavelryForbidden,
    RavelryMethodNotAllowed,
    RavelryNotFound,
    RavelryRequestError,
    RavelryResponseError,
    RavelryUnauthorized,
    RavelryUnavailable,
    RavelryUnconfirmedRequest,
    RavelryUnexpectedStatus,
)
from app.ravelry.protocols import UploadFile
from app.ravelry.responses import paginator_count

ERROR_TYPES: dict[int, type[RavelryRequestError]] = {
    400: RavelryBadRequest,
    401: RavelryUnauthorized,
    403: RavelryForbidden,
    404: RavelryNotFound,
    405: RavelryMethodNotAllowed,
    503: RavelryUnavailable,
}


def normalize_nulls(value: Any) -> Any:
    """Recursively convert JSON nulls to empty strings for downstream fallbacks."""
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


class HttpRavelryClient:
    """Synchronous Ravelry client using personal-key Basic Authentication."""

    def __init__(
        self,
        access_key: str,
        personal_key: str,
        *,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep_function: Callable[[float], None] = sleep,
    ) -> None:
        if not access_key or not personal_key:
            raise ValueError("Ravelry access and personal keys must not be empty")
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            auth=(access_key, personal_key),
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(20.0, connect=5.0),
            transport=transport,
        )
        self._sleep = sleep_function

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._http.close()

    def __enter__(self) -> "HttpRavelryClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get(self, path: str, *, params: Mapping[str, Any] | None = None) -> Any:
        """Fetch a resource, retrying only 503 responses with bounded backoff."""
        for attempt in range(MAX_READ_ATTEMPTS):
            response = self._send_get(path, params)
            if response.status_code != 503 or attempt == MAX_READ_ATTEMPTS - 1:
                return self._decode(response)
            self._sleep(INITIAL_RETRY_DELAY_SECONDS * (2**attempt))
        raise AssertionError("unreachable")

    def post(self, path: str, *, data: Mapping[str, Any] | None = None) -> Any:
        """Submit a request once; writes are never automatically retried."""
        return self._send_post(path, data=data)

    def upload(
        self, path: str, *, data: Mapping[str, Any], files: Mapping[str, UploadFile]
    ) -> Any:
        """Submit files once, without credentials.

        Ravelry's upload endpoint takes a one-use token instead of a login.
        """
        return self._send_post(
            path,
            data=data,
            files=files,
            auth=None,
            timeout=httpx.Timeout(UPLOAD_TIMEOUT_SECONDS, connect=5.0),
        )

    def get_current_user(self) -> dict[str, Any]:
        """Return the authenticated user's profile."""
        response = self.get("/current_user.json")
        if not isinstance(response, dict):
            raise RavelryResponseError(
                "Ravelry current-user response was not a JSON object"
            )
        return response

    def iter_pages(
        self,
        path: str,
        *,
        collection_key: str,
        params: Mapping[str, Any] | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]:
        """Yield the items of every page.

        Follows the paginator when there is one, so a page size that Ravelry
        caps does not end the listing early; otherwise stops at a partial page.
        """
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        page = 1
        while True:
            page_params = dict(params or {})
            page_params.update(page=page, page_size=page_size)
            payload = self.get(path, params=page_params)
            if not isinstance(payload, dict):
                raise RavelryError("Ravelry paginated response was not a JSON object")
            if collection_key not in payload:
                raise RavelryError(
                    f"Ravelry response did not contain {collection_key!r}"
                )
            items = payload[collection_key]
            if not isinstance(items, list) or any(
                not isinstance(item, dict) for item in items
            ):
                raise RavelryError(
                    f"Expected a list of objects in response field {collection_key!r}"
                )
            yield from items
            page_count = paginator_count(payload, "page_count")
            is_last_page = (
                len(items) < page_size if page_count is None else page >= page_count
            )
            if is_last_page or not items:
                break
            page += 1

    def _send_get(self, path: str, params: Mapping[str, Any] | None) -> httpx.Response:
        self._validate_path(path)
        try:
            return self._http.get(path, params=params)
        except httpx.RequestError as exc:
            raise RavelryConnectionError(
                f"Ravelry request failed ({type(exc).__name__})"
            ) from exc

    def _send_post(self, path: str, **options: Any) -> Any:
        self._validate_path(path)
        try:
            response = self._http.post(path, **options)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RavelryConnectionError(
                f"Ravelry request failed ({type(exc).__name__})"
            ) from exc
        except httpx.RequestError as exc:
            raise RavelryUnconfirmedRequest(
                f"Ravelry request failed ({type(exc).__name__})"
            ) from exc
        return self._decode(response)

    @staticmethod
    def _validate_path(path: str) -> None:
        """Prevent callers from sending Basic Auth to a different host."""
        parsed_path = urlsplit(path)
        if (
            parsed_path.scheme
            or parsed_path.netloc
            or not parsed_path.path.startswith("/")
            or parsed_path.path.startswith("//")
        ):
            raise ValueError("Ravelry API paths must be relative to the API host")

    @staticmethod
    def _decode(response: httpx.Response) -> Any:
        if response.status_code in ERROR_TYPES:
            error_type = ERROR_TYPES[response.status_code]
            raise error_type(
                f"Ravelry returned HTTP {response.status_code}",
                status_code=response.status_code,
            )
        if not response.is_success:
            raise RavelryUnexpectedStatus(
                f"Ravelry returned unexpected HTTP {response.status_code}",
                status_code=response.status_code,
            )
        if not response.content:
            return {}
        try:
            return normalize_nulls(response.json())
        except ValueError as exc:
            raise RavelryError("Ravelry returned invalid JSON") from exc

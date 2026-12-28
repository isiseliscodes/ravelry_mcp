"""Interfaces for code that consumes the Ravelry API."""

from collections.abc import Iterator, Mapping
from typing import Any, Protocol

from app.ravelry.constants import DEFAULT_PAGE_SIZE

UploadFile = tuple[str, bytes, str]  # name, content and content type


class CurrentUserClient(Protocol):
    """Small interface for operations that need only the current user."""

    def get_current_user(self) -> dict[str, Any]: ...


class RavelryClient(CurrentUserClient, Protocol):
    """Full base API surface implemented by the HTTP client."""

    def get(self, path: str, *, params: Mapping[str, Any] | None = None) -> Any: ...

    def post(self, path: str, *, data: Mapping[str, Any] | None = None) -> Any: ...

    def upload(
        self, path: str, *, data: Mapping[str, Any], files: Mapping[str, UploadFile]
    ) -> Any: ...

    def iter_pages(
        self,
        path: str,
        *,
        collection_key: str,
        params: Mapping[str, Any] | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]: ...

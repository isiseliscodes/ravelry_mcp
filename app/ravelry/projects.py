"""Project read operations and short-lived project reference data cache."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import (
    DEFAULT_PROJECT_PAGE_SIZE,
    MAX_PROJECT_PAGE_SIZE,
    PROJECT_REFERENCE_DATA_TTL_SECONDS,
)
from app.ravelry.errors import RavelryResponseError
from app.ravelry.protocols import RavelryClient
from app.ravelry.responses import (
    paginator_count,
    require_items,
    require_owned_item,
)


class TTLCache:
    """Small thread-safe in-memory cache for process-wide reference data."""

    def __init__(
        self,
        ttl_seconds: int,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Cache TTL must be greater than zero")
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: dict[str, tuple[float, Any]] = {}
        self._lock = Lock()

    def get_or_load(self, key: str, loader: Callable[[], Any]) -> Any:
        """Return an unexpired cached value, otherwise load and cache a copy."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and entry[0] > self._clock():
                return deepcopy(entry[1])

        value = loader()
        with self._lock:
            self._entries[key] = (self._clock() + self._ttl_seconds, deepcopy(value))
        return deepcopy(value)


@dataclass(frozen=True)
class ProjectsPage:
    """One page of projects plus Ravelry's totals, when it reports them."""

    projects: list[dict[str, Any]]
    total: int | None
    page_count: int | None


class RavelryProjectsService:
    """Read projects and cache project reference endpoints for one account."""

    def __init__(
        self,
        client: RavelryClient,
        username: str,
        reference_cache: TTLCache | None = None,
    ) -> None:
        self._client = client
        self._configured_username = username
        self._username = quote(username, safe="")
        self._reference_cache = reference_cache or TTLCache(
            PROJECT_REFERENCE_DATA_TTL_SECONDS
        )

    def list_projects(
        self,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PROJECT_PAGE_SIZE,
    ) -> ProjectsPage:
        """Return one validated page of the configured user's projects."""
        if page < 1:
            raise ValueError("page must be at least 1")
        if not 1 <= page_size <= MAX_PROJECT_PAGE_SIZE:
            raise ValueError(f"page_size must be between 1 and {MAX_PROJECT_PAGE_SIZE}")

        payload = self._client.get(
            f"/projects/{self._username}/list.json",
            params={"page": page, "page_size": page_size},
        )
        return ProjectsPage(
            projects=require_items(payload, "projects", "project"),
            total=paginator_count(payload, "results"),
            page_count=paginator_count(payload, "page_count"),
        )

    def get_project(self, project_id: int) -> dict[str, Any]:
        """Return one validated project detail owned by the configured account."""
        if project_id < 1:
            raise ValueError("project_id must be greater than zero")

        payload = self._client.get(f"/projects/{self._username}/{project_id}.json")
        return require_owned_item(
            payload,
            "project",
            "project",
            item_id=project_id,
            username=self._configured_username,
        )

    def get_crafts(self) -> dict[str, Any]:
        """Return the project crafts reference response, cached for one hour."""
        return self._get_reference_data("crafts", "/projects/crafts.json")

    def get_project_statuses(self) -> dict[str, Any]:
        """Return project statuses, cached for one hour."""
        return self._get_reference_data(
            "project_statuses", "/projects/project_statuses.json"
        )

    def _get_reference_data(self, key: str, path: str) -> dict[str, Any]:
        def load() -> dict[str, Any]:
            payload = self._client.post(path)
            if not isinstance(payload, dict):
                raise RavelryResponseError(
                    f"Ravelry {key} response was not a JSON object"
                )
            entries = payload.get(key)
            if not isinstance(entries, list) or any(
                not isinstance(entry, dict) or not isinstance(entry.get("id"), int)
                for entry in entries
            ):
                raise RavelryResponseError(
                    f"Ravelry {key} response did not contain a list of entries"
                )
            return payload

        return self._reference_cache.get_or_load(key, load)

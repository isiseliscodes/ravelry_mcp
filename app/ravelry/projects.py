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
from app.ravelry.errors import RavelryNotFound, RavelryResponseError
from app.ravelry.protocols import RavelryClient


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


def _paginator_count(paginator: Any, key: str) -> int | None:
    value = paginator.get(key) if isinstance(paginator, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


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
        if not isinstance(payload, dict):
            raise RavelryResponseError("Ravelry project list was not a JSON object")
        projects = payload.get("projects")
        if not isinstance(projects, list) or any(
            not isinstance(project, dict) for project in projects
        ):
            raise RavelryResponseError(
                "Ravelry project list did not contain a list of project objects"
            )
        paginator = payload.get("paginator")
        return ProjectsPage(
            projects=projects,
            total=_paginator_count(paginator, "results"),
            page_count=_paginator_count(paginator, "page_count"),
        )

    def get_project(self, project_id: int) -> dict[str, Any]:
        """Return one validated project detail owned by the configured account.

        Ravelry ignores the username in this URL and serves any public project
        by ID, so ownership is checked on the response.
        """
        if project_id < 1:
            raise ValueError("project_id must be greater than zero")

        payload = self._client.get(f"/projects/{self._username}/{project_id}.json")
        if not isinstance(payload, dict) or not isinstance(
            payload.get("project"), dict
        ):
            raise RavelryResponseError(
                "Ravelry project detail did not contain a project object"
            )
        project = payload["project"]
        owner = project.get("user")
        owner_name = owner.get("username") if isinstance(owner, dict) else None
        if not isinstance(owner_name, str):
            raise RavelryResponseError("Ravelry project detail did not name its owner")
        if owner_name.casefold() != self._configured_username.casefold():
            raise RavelryNotFound(
                "Project belongs to a different Ravelry account", status_code=404
            )
        if project.get("id") != project_id:
            raise RavelryResponseError(
                "Ravelry project detail did not match the requested ID"
            )
        return project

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

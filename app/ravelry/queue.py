"""Pattern queue read operations."""

from typing import Any
from urllib.parse import quote

from app.ravelry.constants import DEFAULT_STASH_PAGE_SIZE, MAX_STASH_PAGE_SIZE
from app.ravelry.errors import RavelryResponseError
from app.ravelry.protocols import RavelryClient
from app.ravelry.responses import paginator_count, require_items
from app.ravelry.stash import StashPage, validate_paging


class RavelryQueueService:
    """Read the pattern queue of one account."""

    def __init__(self, client: RavelryClient, username: str) -> None:
        self._client = client
        self._base_path = f"/people/{quote(username, safe='')}/queue"
        self._list_path = f"{self._base_path}/list.json"

    def list_queue(
        self, *, page: int = 1, page_size: int = DEFAULT_STASH_PAGE_SIZE
    ) -> StashPage:
        """Return one page of the queue, ordered by position."""
        validate_paging(page, page_size)
        payload = self._client.get(
            self._list_path, params={"page": page, "page_size": page_size}
        )
        return StashPage(
            entries=require_items(payload, "queued_projects", "queue"),
            total=paginator_count(payload, "results"),
            page_count=paginator_count(payload, "page_count"),
        )

    def list_all(self) -> list[dict[str, Any]]:
        """Return the whole queue (one request per 100 entries)."""
        return list(
            self._client.iter_pages(
                self._list_path,
                collection_key="queued_projects",
                page_size=MAX_STASH_PAGE_SIZE,
            )
        )

    def get_entry(self, queue_id: int) -> dict[str, Any]:
        """Return one entry with its details.

        The response does not name its owner, so callers must take the ID from
        the account's own list.
        """
        payload = self._client.get(f"{self._base_path}/{queue_id}.json")
        entry = payload.get("queued_project") if isinstance(payload, dict) else None
        if not isinstance(entry, dict) or entry.get("id") != queue_id:
            raise RavelryResponseError(
                "Ravelry queue detail did not match the requested ID"
            )
        return entry

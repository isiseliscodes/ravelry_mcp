"""Yarn stash read operations."""

from collections.abc import Iterator
from dataclasses import dataclass
from math import ceil
from typing import Any
from urllib.parse import quote

from app.ravelry.constants import DEFAULT_STASH_PAGE_SIZE, MAX_STASH_PAGE_SIZE
from app.ravelry.errors import RavelryResponseError
from app.ravelry.protocols import RavelryClient
from app.ravelry.responses import (
    paginator_count,
    require_items,
    require_owned_item,
)


@dataclass(frozen=True)
class StashPage:
    """One page of stash entries plus the totals, when they are known."""

    entries: list[dict[str, Any]]
    total: int | None
    page_count: int | None

    @classmethod
    def from_matches(
        cls, matches: list[dict[str, Any]], page: int, page_size: int
    ) -> "StashPage":
        """Cut one page out of a complete list of entries."""
        start = (page - 1) * page_size
        return cls(
            entries=matches[start : start + page_size],
            total=len(matches),
            page_count=ceil(len(matches) / page_size),
        )


def validate_paging(page: int, page_size: int) -> None:
    """Reject page numbers and sizes outside the supported range."""
    if page < 1:
        raise ValueError("page must be at least 1")
    if not 1 <= page_size <= MAX_STASH_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_STASH_PAGE_SIZE}")


def status_id_of(entry: dict[str, Any]) -> int | None:
    """Return the status ID of a yarn or fiber entry, if it has one."""
    status = entry.get("stash_status")
    return status.get("id") if isinstance(status, dict) else None


class RavelryStashService:
    """Read the yarn stash of one account."""

    def __init__(self, client: RavelryClient, username: str) -> None:
        self._client = client
        self._configured_username = username
        self._base_path = f"/people/{quote(username, safe='')}/stash"
        self._list_path = f"{self._base_path}/list.json"

    def list_stash(
        self,
        *,
        page: int = 1,
        page_size: int = DEFAULT_STASH_PAGE_SIZE,
        handspun: bool | None = None,
    ) -> StashPage:
        """Return one page of the stash, optionally only (non-)handspun entries.

        Ravelry cannot filter by handspun, so a filtered listing reads the whole
        stash (one request per 100 entries) and pages through the matches here.
        """
        validate_paging(page, page_size)
        if handspun is not None:
            return self._list_filtered(page, page_size, handspun)

        payload = self._client.get(
            self._list_path, params={"page": page, "page_size": page_size}
        )
        return StashPage(
            entries=require_items(payload, "stash", "stash"),
            total=paginator_count(payload, "results"),
            page_count=paginator_count(payload, "page_count"),
        )

    def get_stash(self, stash_id: int) -> dict[str, Any]:
        """Return one stash entry owned by the configured account."""
        if stash_id < 1:
            raise ValueError("stash_id must be greater than zero")
        return require_owned_item(
            self._client.get(f"{self._base_path}/{stash_id}.json"),
            "stash",
            "stash",
            item_id=stash_id,
            username=self._configured_username,
        )

    def find_by_tag(self, tag: str) -> dict[str, Any] | None:
        """Return the summary of the first entry with that tag, or None."""
        for entry in self._iter_entries():
            if "tag_names" not in entry:  # "not found" would be a guess
                raise RavelryResponseError("Ravelry listed a stash entry without tags")
            if tag in (entry["tag_names"] or ()):
                return entry
        return None

    def _iter_entries(self) -> Iterator[dict[str, Any]]:
        return self._client.iter_pages(
            self._list_path, collection_key="stash", page_size=MAX_STASH_PAGE_SIZE
        )

    def _list_filtered(self, page: int, page_size: int, handspun: bool) -> StashPage:
        matches = [
            entry
            for entry in self._iter_entries()
            if bool(entry.get("handspun")) is handspun
        ]
        return StashPage.from_matches(matches, page, page_size)

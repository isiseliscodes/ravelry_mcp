"""Fiber stash read operations and fiber reference data."""

from typing import Any
from urllib.parse import quote

from app.ravelry.cache import TTLCache
from app.ravelry.constants import (
    DEFAULT_STASH_PAGE_SIZE,
    MAX_STASH_PAGE_SIZE,
    REFERENCE_DATA_TTL_SECONDS,
)
from app.ravelry.protocols import RavelryClient
from app.ravelry.responses import require_owned_item, require_reference_data
from app.ravelry.stash import StashPage, validate_paging


class RavelryFiberService:
    """Read the fiber stash of one account."""

    def __init__(
        self,
        client: RavelryClient,
        username: str,
        reference_cache: TTLCache | None = None,
    ) -> None:
        self._client = client
        self._configured_username = username
        self._people_path = f"/people/{quote(username, safe='')}"
        self._reference_cache = reference_cache or TTLCache(REFERENCE_DATA_TTL_SECONDS)

    def list_fiber(
        self, *, page: int = 1, page_size: int = DEFAULT_STASH_PAGE_SIZE
    ) -> StashPage:
        """Return one page of fiber entries.

        Ravelry only lists fiber mixed with yarn, so this reads the combined
        list (one request per 100 entries) and pages through the fiber here.
        """
        validate_paging(page, page_size)
        fiber = [
            item["fiber_stash"]
            for item in self._client.iter_pages(
                f"{self._people_path}/stash/unified/list.json",
                collection_key="unified_stash",
                page_size=MAX_STASH_PAGE_SIZE,
            )
            if isinstance(item.get("fiber_stash"), dict)
        ]
        return StashPage.from_matches(fiber, page, page_size)

    def get_fiber(self, fiber_id: int) -> dict[str, Any]:
        """Return one fiber entry owned by the configured account."""
        if fiber_id < 1:
            raise ValueError("fiber_id must be greater than zero")
        return require_owned_item(
            self._client.get(f"{self._people_path}/fiber/{fiber_id}.json"),
            "fiber_stash",
            "fiber",
            item_id=fiber_id,
            username=self._configured_username,
        )

    def get_fiber_attributes(self) -> dict[str, Any]:
        """Return the fiber attributes, cached for one hour."""
        return self._get_reference_data("fiber_attributes")

    def get_fiber_categories(self) -> dict[str, Any]:
        """Return the tree of fiber categories, cached for one hour."""
        return self._get_reference_data("fiber_categories")

    def get_fiber_attribute_groups(self) -> dict[str, Any]:
        """Return the fiber attribute groups, cached for one hour.

        The documented /fiber_attribute_groups/list.json redirects; the path in
        the documentation's example, used here, works.
        """
        return self._get_reference_data("fiber_attribute_groups")

    def _get_reference_data(self, key: str) -> dict[str, Any]:
        return self._reference_cache.get_or_load(
            key, lambda: require_reference_data(self._client.get(f"/{key}.json"), key)
        )

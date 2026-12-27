"""Pattern search in Ravelry's public pattern database."""

from dataclasses import dataclass
from typing import Any

from app.ravelry.constants import DEFAULT_PATTERN_PAGE_SIZE, MAX_PATTERN_PAGE_SIZE
from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelryValidationError,
)
from app.ravelry.protocols import RavelryClient
from app.ravelry.responses import paginator_count, require_items


@dataclass(frozen=True)
class PatternsPage:
    """One page of search results plus Ravelry's totals, when it reports them."""

    patterns: list[dict[str, Any]]
    total: int | None
    page_count: int | None


class RavelryPatternsService:
    """Find patterns and check that a pattern ID exists."""

    def __init__(self, client: RavelryClient) -> None:
        self._client = client

    def search(
        self,
        query: str,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PATTERN_PAGE_SIZE,
    ) -> PatternsPage:
        """Return one page of the patterns that match a text."""
        text = query.strip()
        if not text:
            raise RavelryValidationError("query must not be empty.")
        if page < 1:
            raise ValueError("page must be at least 1")
        if not 1 <= page_size <= MAX_PATTERN_PAGE_SIZE:
            raise ValueError(f"page_size must be between 1 and {MAX_PATTERN_PAGE_SIZE}")

        payload = self._client.get(
            "/patterns/search.json",
            params={"query": text, "page": page, "page_size": page_size},
        )
        return PatternsPage(
            patterns=require_items(payload, "patterns", "pattern"),
            total=paginator_count(payload, "results"),
            page_count=paginator_count(payload, "page_count"),
        )

    def require_pattern_id(self, pattern_id: int) -> int:
        """Return the ID after checking that Ravelry has a pattern with it."""
        if (
            isinstance(pattern_id, bool)
            or not isinstance(pattern_id, int)
            or pattern_id < 1
        ):
            raise RavelryValidationError("pattern_id must be a positive whole number.")
        try:
            payload = self._client.get(f"/patterns/{pattern_id}.json")
        except RavelryNotFound as exc:
            raise RavelryValidationError(
                f"Ravelry has no pattern with ID {pattern_id}. "
                f"Find the ID with search_patterns."
            ) from exc
        pattern = payload.get("pattern") if isinstance(payload, dict) else None
        if not isinstance(pattern, dict) or pattern.get("id") != pattern_id:
            raise RavelryResponseError(
                "Ravelry pattern detail did not match the requested ID"
            )
        return pattern_id

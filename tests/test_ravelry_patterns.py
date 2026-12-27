"""Pattern service tests; all API responses are invented fixtures."""

import pytest

from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelryValidationError,
)
from app.ravelry.patterns import PatternsPage, RavelryPatternsService

PATTERN = {"id": 55, "name": "Sample cowl", "permalink": "sample-cowl"}


class FakeRavelryClient:
    def __init__(self, response: object) -> None:
        self.response = response
        self.requests: list[tuple[str, dict | None]] = []

    def get(self, path, *, params=None):
        self.requests.append((path, params))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_search_sends_the_trimmed_text_and_returns_a_page() -> None:
    client = FakeRavelryClient(
        {"patterns": [PATTERN], "paginator": {"results": 11, "page_count": 3}}
    )

    result = RavelryPatternsService(client).search(" Sample cowl ", page=2, page_size=5)

    assert result == PatternsPage(patterns=[PATTERN], total=11, page_count=3)
    assert client.requests == [
        ("/patterns/search.json", {"query": "Sample cowl", "page": 2, "page_size": 5})
    ]


def test_search_rejects_an_empty_text_without_a_request() -> None:
    client = FakeRavelryClient({"patterns": []})

    with pytest.raises(RavelryValidationError, match="query"):
        RavelryPatternsService(client).search("  ")

    assert client.requests == []


@pytest.mark.parametrize("paging", [{"page": 0}, {"page_size": 0}, {"page_size": 101}])
def test_search_rejects_unsupported_paging(paging: dict) -> None:
    with pytest.raises(ValueError, match="page"):
        RavelryPatternsService(FakeRavelryClient({})).search("cowl", **paging)


@pytest.mark.parametrize("response", [[], {}, {"patterns": ""}, {"patterns": ["x"]}])
def test_search_rejects_an_unexpected_response(response) -> None:
    with pytest.raises(RavelryResponseError):
        RavelryPatternsService(FakeRavelryClient(response)).search("cowl")


def test_an_existing_pattern_id_is_accepted() -> None:
    client = FakeRavelryClient({"pattern": PATTERN})

    assert RavelryPatternsService(client).require_pattern_id(55) == 55
    assert client.requests == [("/patterns/55.json", None)]


def test_an_unknown_pattern_id_is_a_validation_error() -> None:
    client = FakeRavelryClient(RavelryNotFound("missing", status_code=404))

    with pytest.raises(RavelryValidationError, match="no pattern with ID 99"):
        RavelryPatternsService(client).require_pattern_id(99)


@pytest.mark.parametrize("response", [[], {}, {"pattern": ""}, {"pattern": {"id": 1}}])
def test_a_different_pattern_in_the_response_is_rejected(response) -> None:
    with pytest.raises(RavelryResponseError):
        RavelryPatternsService(FakeRavelryClient(response)).require_pattern_id(55)

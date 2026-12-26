"""Yarn stash read service tests; all API responses are invented fixtures."""

import pytest

from app.ravelry.errors import RavelryNotFound, RavelryResponseError
from app.ravelry.stash import RavelryStashService

LIST_PATH = "/people/Sample-Account/stash/list.json"


class FakeRavelryClient:
    def __init__(self, responses: dict | None = None, entries=()) -> None:
        self.responses = responses or {}
        self.entries = list(entries)
        self.get_calls: list[tuple[str, dict | None]] = []
        self.iter_calls: list[tuple[str, str, int]] = []

    def get(self, path, *, params=None):
        self.get_calls.append((path, params))
        return self.responses[path]

    def post(self, path, *, data=None):
        raise NotImplementedError

    def get_current_user(self):
        raise NotImplementedError

    def iter_pages(self, path, *, collection_key, params=None, page_size=100):
        self.iter_calls.append((path, collection_key, page_size))
        yield from self.entries


def make_service(client: FakeRavelryClient) -> RavelryStashService:
    return RavelryStashService(client, "Sample-Account")


def test_list_requests_one_page_and_reports_totals() -> None:
    client = FakeRavelryClient(
        {
            LIST_PATH: {
                "stash": [{"id": 1, "handspun": True}],
                "paginator": {"results": 41, "page_count": 5},
            }
        }
    )

    page = make_service(client).list_stash(page=2, page_size=10)

    assert page.entries == [{"id": 1, "handspun": True}]
    assert (page.total, page.page_count) == (41, 5)
    assert client.get_calls == [(LIST_PATH, {"page": 2, "page_size": 10})]
    assert client.iter_calls == []


@pytest.mark.parametrize(
    ("handspun", "page", "expected_ids", "total", "page_count"),
    [
        (True, 1, [1, 3], 3, 2),
        (True, 2, [5], 3, 2),
        (True, 3, [], 3, 2),
        (False, 1, [2, 4], 3, 2),
        (False, 2, [6], 3, 2),
    ],
)
def test_list_filters_by_handspun_across_the_whole_stash(
    handspun, page, expected_ids, total, page_count
) -> None:
    client = FakeRavelryClient(
        entries=[
            {"id": 1, "handspun": True},
            {"id": 2, "handspun": False},
            {"id": 3, "handspun": True},
            {"id": 4, "handspun": ""},  # null in Ravelry's response
            {"id": 5, "handspun": True},
            {"id": 6},
        ]
    )

    result = make_service(client).list_stash(page=page, page_size=2, handspun=handspun)

    assert [entry["id"] for entry in result.entries] == expected_ids
    assert (result.total, result.page_count) == (total, page_count)
    assert client.iter_calls == [(LIST_PATH, "stash", 100)]


def test_list_with_no_matches_is_empty() -> None:
    page = make_service(FakeRavelryClient()).list_stash(handspun=True)

    assert (page.entries, page.total, page.page_count) == ([], 0, 0)


@pytest.mark.parametrize("arguments", [{"page": 0}, {"page_size": 0}])
def test_list_rejects_invalid_paging(arguments: dict) -> None:
    with pytest.raises(ValueError):
        make_service(FakeRavelryClient()).list_stash(**arguments)


def test_list_rejects_page_size_over_limit() -> None:
    with pytest.raises(ValueError, match="between 1 and 100"):
        make_service(FakeRavelryClient()).list_stash(page_size=101, handspun=True)


def test_list_rejects_a_malformed_response() -> None:
    client = FakeRavelryClient({LIST_PATH: {"stash": ""}})

    with pytest.raises(RavelryResponseError, match="stash objects"):
        make_service(client).list_stash()


def test_get_returns_an_entry_owned_by_the_account() -> None:
    entry = {"id": 7, "user": {"username": "sample-account"}}
    client = FakeRavelryClient(
        {"/people/Sample-Account/stash/7.json": {"stash": entry}}
    )

    assert make_service(client).get_stash(7) == entry


def test_get_hides_entries_of_other_accounts() -> None:
    entry = {"id": 7, "user": {"username": "someone-else"}}
    client = FakeRavelryClient(
        {"/people/Sample-Account/stash/7.json": {"stash": entry}}
    )

    with pytest.raises(RavelryNotFound):
        make_service(client).get_stash(7)


def test_get_rejects_an_invalid_id() -> None:
    with pytest.raises(ValueError):
        make_service(FakeRavelryClient()).get_stash(0)

"""Fiber stash service tests; all API responses are invented fixtures."""

import json

import pytest

from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryValidationError,
)
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.fiber_writes import FiberChanges, RavelryFiberWriteService

ENTRY = {
    "id": 7,
    "name": "Sample roving",
    "stash_status": {"id": 1, "name": "In stash"},
    "user": {"username": "sample-account"},
}


class FakeRavelryClient:
    def __init__(self, responses: dict | None = None, items=()) -> None:
        self.responses = responses or {
            "/people/Sample-Account/fiber/7.json": {"fiber_stash": ENTRY}
        }
        self.items = list(items)
        self.get_paths: list[str] = []
        self.iter_calls: list[tuple[str, str, int]] = []
        self.writes: list[tuple[str, dict]] = []
        self.override: dict = {}

    def get(self, path, *, params=None):
        self.get_paths.append(path)
        return self.responses[path]

    def post(self, path, *, data=None):
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        saved = {**ENTRY, "name": payload.get("name", ENTRY["name"])}
        if "stash_status_id" in payload:
            saved["stash_status"] = {"id": payload["stash_status_id"]}
        return {"fiber_stash": {**saved, **self.override}}

    def get_current_user(self):
        raise NotImplementedError

    def iter_pages(self, path, *, collection_key, params=None, page_size=100):
        self.iter_calls.append((path, collection_key, page_size))
        yield from self.items


def make_service(client: FakeRavelryClient) -> RavelryFiberService:
    return RavelryFiberService(client, "Sample-Account")


def make_writer(client: FakeRavelryClient) -> RavelryFiberWriteService:
    return RavelryFiberWriteService(client, make_service(client), "Sample-Account")


def test_list_keeps_only_fiber_from_the_combined_stash() -> None:
    client = FakeRavelryClient(
        items=[
            {"stash": {"id": 1}, "fiber_stash": ""},
            {"stash": "", "fiber_stash": {"id": 2}},
            {"stash": {"id": 3}},
            {"stash": "", "fiber_stash": {"id": 4}},
            {"stash": "", "fiber_stash": {"id": 5}},
        ]
    )

    page = make_service(client).list_fiber(page=2, page_size=2)

    assert page.entries == [{"id": 5}]
    assert (page.total, page.page_count) == (3, 2)
    assert client.iter_calls == [
        ("/people/Sample-Account/stash/unified/list.json", "unified_stash", 100)
    ]


@pytest.mark.parametrize("arguments", [{"page": 0}, {"page_size": 101}])
def test_list_rejects_invalid_paging(arguments: dict) -> None:
    with pytest.raises(ValueError):
        make_service(FakeRavelryClient()).list_fiber(**arguments)


def test_get_returns_an_entry_owned_by_the_account() -> None:
    assert make_service(FakeRavelryClient()).get_fiber(7) == ENTRY


def test_get_hides_entries_of_other_accounts() -> None:
    other = {**ENTRY, "user": {"username": "someone-else"}}
    client = FakeRavelryClient(
        {"/people/Sample-Account/fiber/7.json": {"fiber_stash": other}}
    )

    with pytest.raises(RavelryNotFound):
        make_service(client).get_fiber(7)


def test_get_rejects_an_invalid_id() -> None:
    with pytest.raises(ValueError):
        make_service(FakeRavelryClient()).get_fiber(0)


@pytest.mark.parametrize(
    ("method", "key"),
    [
        ("get_fiber_attributes", "fiber_attributes"),
        ("get_fiber_categories", "fiber_categories"),
        ("get_fiber_attribute_groups", "fiber_attribute_groups"),
    ],
)
def test_reference_data_is_fetched_once_and_cached(method: str, key: str) -> None:
    client = FakeRavelryClient({f"/{key}.json": {key: [{"id": 1, "name": "Sample"}]}})
    service = make_service(client)

    first = getattr(service, method)()
    second = getattr(service, method)()

    assert first == second == {key: [{"id": 1, "name": "Sample"}]}
    assert client.get_paths == [f"/{key}.json"]


def test_malformed_reference_data_is_rejected() -> None:
    client = FakeRavelryClient({"/fiber_attributes.json": {}})

    with pytest.raises(RavelryResponseError, match="fiber_attributes"):
        make_service(client).get_fiber_attributes()


def test_create_sends_company_and_colorway_through_the_pack() -> None:
    client = FakeRavelryClient()

    make_writer(client).create_fiber(
        FiberChanges(
            name=" Sample braid ",
            fiber_company_name="Sample Farm",
            colorway="Sample blue",
            location="Box 1",
            notes="Sample note",
            status="in stash",
        )
    )

    assert client.writes == [
        (
            "/people/Sample-Account/fiber/create.json",
            {
                "name": "Sample braid",
                "location": "Box 1",
                "notes": "Sample note",
                "fiber_pack": {
                    "personal_brand": "Sample Farm",
                    "colorway": "Sample blue",
                },
                "stash_status_id": 1,
            },
        )
    ]


def test_update_sends_only_the_given_fields() -> None:
    client = FakeRavelryClient()

    make_writer(client).update_fiber(7, FiberChanges(status=5))

    assert client.writes == [
        ("/people/Sample-Account/fiber/7.json", {"stash_status_id": 5})
    ]


def test_update_clears_fields_with_empty_strings() -> None:
    client = FakeRavelryClient()

    make_writer(client).update_fiber(
        7,
        FiberChanges(),
        ["fiber_company_name", "colorway", "location", "notes"],
    )

    assert client.writes[0][1] == {
        "location": "",
        "notes": "",
        "fiber_pack": {"personal_brand": "", "colorway": ""},
    }


@pytest.mark.parametrize(
    ("changes", "clear_fields", "message"),
    [
        ({}, [], "at least one field"),
        ({"name": " "}, [], "name must not be blank"),
        ({"notes": ""}, [], "notes must not be blank"),
        ({"status": 99}, [], "Unknown stash status"),
        ({}, ["name"], "Cannot clear name"),
        ({"location": "Box"}, ["location"], "both set and clear location"),
    ],
)
def test_update_rejects_invalid_input(changes, clear_fields, message) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match=message):
        make_writer(client).update_fiber(7, FiberChanges(**changes), clear_fields)

    assert client.writes == []


def test_create_requires_a_name() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="name"):
        make_writer(client).create_fiber(FiberChanges(colorway="Blue"))

    assert client.writes == []


def test_update_checks_ownership_before_writing() -> None:
    other = {**ENTRY, "user": {"username": "someone-else"}}
    client = FakeRavelryClient(
        {"/people/Sample-Account/fiber/7.json": {"fiber_stash": other}}
    )

    with pytest.raises(RavelryNotFound):
        make_writer(client).update_fiber(7, FiberChanges(notes="x"))

    assert client.writes == []


@pytest.mark.parametrize(
    ("changes", "override", "field"),
    [
        ({"status": 2}, {"stash_status": ""}, "status"),
        ({"name": "New"}, {"name": "Old"}, "name"),
    ],
)
def test_values_ravelry_stores_differently_are_reported(
    changes, override, field
) -> None:
    client = FakeRavelryClient()
    client.override = override

    with pytest.raises(RavelrySavedDifferently, match=f"fiber entry 7 .*{field}"):
        make_writer(client).update_fiber(7, FiberChanges(**changes))

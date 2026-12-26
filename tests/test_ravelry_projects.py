"""Project service tests; all API responses are invented fixtures."""

import pytest

from app.ravelry.cache import TTLCache
from app.ravelry.errors import RavelryNotFound, RavelryResponseError
from app.ravelry.projects import RavelryProjectsService

OWN_PROJECT = {
    "id": 123,
    "name": "Sample project",
    "user": {"username": "Sample-Account"},
}


class FakeRavelryClient:
    def __init__(self) -> None:
        self.get_calls: list[tuple[str, dict[str, int] | None]] = []
        self.post_calls: list[str] = []
        self.responses: dict[str, object] = {}

    def get(self, path: str, *, params=None):
        self.get_calls.append((path, params))
        return self.responses[path]

    def post(self, path: str, *, data=None):
        self.post_calls.append(path)
        return self.responses[path]

    def get_current_user(self) -> dict[str, object]:
        return {"user": {"username": "sample-account"}}

    def iter_pages(self, *args, **kwargs):
        raise NotImplementedError


def test_list_projects_requests_one_page_for_configured_username() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/list.json"] = {
        "projects": [{"id": 123, "name": "Sample project"}],
        "paginator": {"results": 88, "page_count": 9, "page": 2},
    }

    page = RavelryProjectsService(client, "sample-account").list_projects(
        page=2, page_size=10
    )

    assert page.projects == [{"id": 123, "name": "Sample project"}]
    assert (page.total, page.page_count) == (88, 9)
    assert client.get_calls == [
        ("/projects/sample-account/list.json", {"page": 2, "page_size": 10})
    ]


def test_get_project_returns_detail_for_configured_username() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/123.json"] = {"project": OWN_PROJECT}

    project = RavelryProjectsService(client, "sample-account").get_project(123)

    assert project == OWN_PROJECT
    assert client.get_calls == [("/projects/sample-account/123.json", None)]


@pytest.mark.parametrize("page", [0, -1])
def test_list_projects_rejects_invalid_page(page: int) -> None:
    with pytest.raises(ValueError, match="page must be at least 1"):
        RavelryProjectsService(FakeRavelryClient(), "sample-account").list_projects(
            page=page
        )


def test_list_projects_rejects_page_size_over_limit() -> None:
    with pytest.raises(ValueError, match="page_size must be between"):
        RavelryProjectsService(FakeRavelryClient(), "sample-account").list_projects(
            page_size=101
        )


def test_list_projects_rejects_invalid_response_shape() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/list.json"] = {"projects": None}

    with pytest.raises(RavelryResponseError, match="list of project objects"):
        RavelryProjectsService(client, "sample-account").list_projects()


def test_get_project_rejects_invalid_response_shape() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/123.json"] = {"project": []}

    with pytest.raises(RavelryResponseError, match="did not contain a project object"):
        RavelryProjectsService(client, "sample-account").get_project(123)


def test_crafts_and_statuses_are_cached_until_ttl_expires() -> None:
    now = 0.0
    client = FakeRavelryClient()
    client.responses["/projects/crafts.json"] = {"crafts": [{"id": 1}]}
    client.responses["/projects/project_statuses.json"] = {
        "project_statuses": [{"id": 2}]
    }
    cache = TTLCache(60, clock=lambda: now)
    first_service = RavelryProjectsService(client, "sample-account", cache)
    second_service = RavelryProjectsService(client, "sample-account", cache)

    assert first_service.get_crafts() == {"crafts": [{"id": 1}]}
    assert second_service.get_crafts() == {"crafts": [{"id": 1}]}
    assert first_service.get_project_statuses() == {"project_statuses": [{"id": 2}]}
    assert second_service.get_project_statuses() == {"project_statuses": [{"id": 2}]}
    assert client.post_calls == [
        "/projects/crafts.json",
        "/projects/project_statuses.json",
    ]

    now = 61.0
    first_service.get_crafts()
    assert client.post_calls == [
        "/projects/crafts.json",
        "/projects/project_statuses.json",
        "/projects/crafts.json",
    ]


def test_get_project_rejects_project_owned_by_another_account() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/1.json"] = {
        "project": {"id": 1, "user": {"username": "someone-else"}}
    }

    with pytest.raises(RavelryNotFound) as excinfo:
        RavelryProjectsService(client, "sample-account").get_project(1)

    assert excinfo.value.status_code == 404


@pytest.mark.parametrize("user", [None, "text", {}, {"username": None}])
def test_get_project_rejects_missing_owner(user: object) -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/123.json"] = {
        "project": {"id": 123, "user": user}
    }

    with pytest.raises(RavelryResponseError, match="owner"):
        RavelryProjectsService(client, "sample-account").get_project(123)


def test_get_project_rejects_mismatched_id() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/123.json"] = {
        "project": {**OWN_PROJECT, "id": 456}
    }

    with pytest.raises(RavelryResponseError, match="requested ID"):
        RavelryProjectsService(client, "sample-account").get_project(123)


def test_list_projects_returns_empty_page_past_the_end() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/list.json"] = {"projects": []}

    page = RavelryProjectsService(client, "sample-account").list_projects(page=99)

    assert page.projects == []


def test_username_is_url_encoded_but_owner_check_uses_the_original() -> None:
    client = FakeRavelryClient()
    client.responses["/projects/a%2Fb/5.json"] = {
        "project": {"id": 5, "user": {"username": "a/b"}}
    }

    assert RavelryProjectsService(client, "a/b").get_project(5)["id"] == 5


@pytest.mark.parametrize(
    "paginator", [None, "text", {}, {"results": None, "page_count": True}]
)
def test_list_projects_tolerates_missing_or_invalid_paginator(
    paginator: object,
) -> None:
    client = FakeRavelryClient()
    client.responses["/projects/sample-account/list.json"] = {
        "projects": [],
        "paginator": paginator,
    }

    page = RavelryProjectsService(client, "sample-account").list_projects()

    assert (page.total, page.page_count) == (None, None)


@pytest.mark.parametrize(
    "response", [{}, {"crafts": ""}, {"crafts": ["Knitting"]}, {"crafts": [{}]}]
)
def test_malformed_reference_data_is_rejected_and_not_cached(response) -> None:
    client = FakeRavelryClient()
    service = RavelryProjectsService(client, "sample-account")
    client.responses["/projects/crafts.json"] = response

    with pytest.raises(RavelryResponseError, match="crafts"):
        service.get_crafts()

    client.responses["/projects/crafts.json"] = {"crafts": [{"id": 1}]}
    assert service.get_crafts() == {"crafts": [{"id": 1}]}

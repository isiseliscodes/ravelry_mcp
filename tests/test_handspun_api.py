"""Handspun API tests for every route, on a migrated database; invented data."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.handspun.api import create_app
from app.handspun.config import HandspunSettings

NOW = datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
BASE = "/people/sample-account/handspun"


@pytest.fixture
def api(handspun_engine) -> Iterator[TestClient]:
    settings = HandspunSettings(
        _env_file=None,
        ravelry_username="Sample-Account",
        ravelry_timezone="Pacific/Auckland",
        handspun_database_url=str(handspun_engine.url),
    )
    app = create_app(settings, clock=lambda: NOW)
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def send(api: TestClient, path: str, **fields):
    """Post the way the Ravelry client does: JSON in a "data" form field."""
    return api.post(f"{BASE}/{path}", data={"data": json.dumps(fields)})


def create(api: TestClient, **fields) -> dict:
    response = send(api, "create.json", **fields)
    assert response.status_code == 200, response.text
    return response.json()["handspun_project"]


def test_create_returns_the_project_in_ravelry_style(api) -> None:
    project = create(
        api,
        name="Sample spin",
        progress=40,
        started="2026-12-01",
        notes="Sample note",
        grist=1200,
        wpi=14,
        twist_direction="Z",
        plies=2,
        tools=["Sample wheel"],
        skein_names=["One"],
        fiber_stash_id=11,
    )

    assert project == {
        "id": 1,
        "name": "Sample spin",
        "project_status_id": 1,
        "status_name": "In progress",
        "progress": 40,
        "started": "2026/12/01",
        "completed": None,
        "notes": "Sample note",
        "grist": 1200.0,
        "wpi": 14,
        "twist_direction": "Z",
        "plies": 2,
        "tools": ["Sample wheel"],
        "skein_names": ["One"],
        "fiber_stash_id": 11,
        "stash_id": None,
        "permalink": None,
        "ravelry_id": None,
        "synchronized": False,
        "created_at": "2026/12/15 23:30:00 +0000",
        "updated_at": "2026/12/15 23:30:00 +0000",
        "user": {"username": "Sample-Account"},
    }


def test_the_payload_may_be_the_json_body_itself(api) -> None:
    response = api.post(f"{BASE}/create.json", json={"name": "Raw"})

    assert response.json()["handspun_project"]["name"] == "Raw"


def test_show_returns_one_project(api) -> None:
    project = create(api, name="Sample spin")

    response = api.get(f"{BASE}/{project['id']}.json")

    assert response.status_code == 200
    assert response.json() == {"handspun_project": project}


def test_update_changes_only_the_fields_sent(api) -> None:
    project = create(api, name="Spin", notes="Keep", wpi=12, started="2026/12/01")

    response = send(api, f"{project['id']}.json", progress=60, wpi=None, started="")

    updated = response.json()["handspun_project"]
    assert updated == {**project, "progress": 60, "wpi": None, "started": None}


def test_finishing_uses_the_local_day(api) -> None:
    project = create(api, name="Spin")

    response = send(api, f"{project['id']}.json", project_status_id=2)

    finished = response.json()["handspun_project"]
    assert (finished["status_name"], finished["completed"]) == (
        "Finished",
        "2026/12/16",
    )


def test_list_is_paginated_like_ravelry(api) -> None:
    for number in range(3):
        create(api, name=f"Spin {number}")

    first = api.get(f"{BASE}/list.json", params={"page_size": 2}).json()
    last = api.get(f"{BASE}/list.json", params={"page_size": 2, "page": 2}).json()

    assert [p["name"] for p in first["handspun_projects"]] == ["Spin 2", "Spin 1"]
    assert [p["name"] for p in last["handspun_projects"]] == ["Spin 0"]
    assert last["paginator"] == {
        "page_count": 2,
        "page": 2,
        "page_size": 2,
        "results": 3,
        "last_page": 2,
    }


def test_an_empty_list_has_one_empty_page(api) -> None:
    body = api.get(f"{BASE}/list.json").json()

    assert body["handspun_projects"] == []
    assert (body["paginator"]["results"], body["paginator"]["page_count"]) == (0, 1)
    assert body["paginator"]["page_size"] == 50


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "name is required"),
        ({"name": " "}, "name"),
        ({"name": "x", "progress": 101}, "progress"),
        ({"name": "x", "progress": "40"}, "progress"),
        ({"name": "x", "started": "2027-02-29"}, "not a real calendar date"),
        ({"name": "x", "started": "tomorrow"}, "YYYY-MM-DD"),
        ({"name": "x", "started": 20261201}, "started"),
        ({"name": "x", "started": "2026-12-02", "completed": "2026-12-01"}, "after"),
        ({"name": "x", "project_status_id": 9}, "Valid options: In progress (1)"),
        ({"name": "x", "tools": "Wheel"}, "tools"),
        ({"name": "x", "tools": ["\ud800"]}, "tools"),
        ({"name": "x", "colour": "blue"}, "colour"),
        ({"name": "x", "id": 5}, "id"),
    ],
)
def test_invalid_input_returns_400_and_saves_nothing(api, fields, message) -> None:
    response = send(api, "create.json", **fields)

    assert response.status_code == 400
    assert message in " ".join(response.json()["errors"])
    assert api.get(f"{BASE}/list.json").json()["handspun_projects"] == []


def test_every_invalid_field_is_reported(api) -> None:
    response = send(api, "create.json", name="x", progress=101, wpi="many")

    assert len(response.json()["errors"]) == 2


@pytest.mark.parametrize(
    "request_body",
    [
        {"data": {"data": "{not json"}},
        {"data": {"name": "x"}},
        {"json": ["name"]},
        {"json": "text"},
        {"content": b"\xff\xfe"},
        {},
    ],
)
def test_malformed_payloads_return_400(api, request_body) -> None:
    response = api.post(f"{BASE}/create.json", **request_body)

    assert response.status_code == 400
    assert response.json()["errors"]


@pytest.mark.parametrize(
    "path",
    ["99.json", f"{2**70}.json"],
)
def test_unknown_projects_return_404(api, path) -> None:
    assert api.get(f"{BASE}/{path}").status_code == 404
    response = send(api, path, progress=1)

    assert response.status_code == 404
    assert response.json()["errors"]


@pytest.mark.parametrize("query", ["page=0", "page_size=101", "page=x"])
def test_invalid_paging_returns_400(api, query) -> None:
    response = api.get(f"{BASE}/list.json?{query}")

    assert response.status_code == 400
    assert query.partition("=")[0] in response.json()["errors"][0]


def test_other_accounts_are_forbidden(api) -> None:
    other = "/people/someone-else/handspun"

    assert api.get(f"{other}/list.json").status_code == 403
    assert api.get(f"{other}/1.json").status_code == 403
    for path in ("create.json", "1.json"):
        response = api.post(f"{other}/{path}", json={"name": "x"})
        assert response.status_code == 403
        assert response.json() == {
            "errors": ["This API only serves the configured account."]
        }


def test_nothing_can_be_deleted(api) -> None:
    project = create(api, name="Spin")

    response = api.delete(f"{BASE}/{project['id']}.json")

    assert response.status_code == 405
    assert response.json()["errors"]


def test_requests_from_other_websites_are_rejected(api) -> None:
    body = {"data": {"data": '{"name": "x"}'}}

    foreign = api.post(
        f"{BASE}/create.json", headers={"Origin": "https://example.com"}, **body
    )
    opaque = api.post(f"{BASE}/create.json", headers={"Origin": "null"}, **body)
    rebound = api.get(f"{BASE}/list.json", headers={"Host": "example.com"})
    own = api.post(
        f"{BASE}/create.json", headers={"Origin": "http://localhost"}, **body
    )

    assert (foreign.status_code, opaque.status_code) == (403, 403)
    assert rebound.status_code == 400
    assert own.status_code == 200
    assert api.get(f"{BASE}/list.json").json()["paginator"]["results"] == 1


def test_the_synchronized_mark_is_reset_by_a_change(api) -> None:
    path = f"{create(api, name='Spin')['id']}.json"

    marked = send(api, path, synchronized=True).json()["handspun_project"]
    changed = send(api, path, progress=10).json()["handspun_project"]
    invalid = send(api, path, synchronized="yes")

    assert (marked["synchronized"], changed["synchronized"]) == (True, False)
    assert invalid.status_code == 400


def test_the_page_shows_every_project_and_its_mark(api) -> None:
    for number in range(101):
        create(api, name=f"Spin {number}.")
    send(api, "1.json", synchronized=True)

    page = api.get("/")

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert all(f"Spin {number}." in page.text for number in range(101))
    assert page.text.count("Not synchronized") == 100
    assert page.text.count("Synchronized with Ravelry") == 1


def test_the_page_shows_the_filled_fields_as_plain_text(api) -> None:
    create(
        api,
        name="<b>Spin</b>",
        notes="<script>alert(1)</script>",
        started="2026/12/01",
        grist=1200,
        tools=["Wheel", "Niddy noddy"],
    )

    page = api.get("/").text

    assert "&lt;b&gt;Spin&lt;/b&gt;" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script" not in page
    assert "2026-12-01" in page
    assert "1200 yards per pound" in page
    assert "Wheel, Niddy noddy" in page
    assert "Completed" not in page


def test_the_page_links_to_the_project_on_ravelry(api) -> None:
    create(api, name="Local only")
    create(api, name="Linked", ravelry_id=77)

    page = api.get("/").text

    url = "https://www.ravelry.com/people/Sample-Account/handspun/77"
    assert f'<a href="{url}">Linked</a>' in page
    assert page.count("<a ") == 1


def test_two_projects_cannot_have_the_same_ravelry_id(api) -> None:
    create(api, name="One", ravelry_id=77)
    other = create(api, name="Two")

    for path in ("create.json", f"{other['id']}.json"):
        response = send(api, path, name="Three", ravelry_id=77)
        assert response.status_code == 400
        assert response.json()["errors"] == [
            "Another project already has that ravelry_id."
        ]

    projects = api.get(f"{BASE}/list.json").json()["handspun_projects"]
    assert [p["name"] for p in projects] == ["Two", "One"]


def test_the_page_without_projects_says_so(api) -> None:
    assert "No handspun projects yet" in api.get("/").text


def test_openapi_documents_the_routes_and_payload(api) -> None:
    document = api.get("/openapi.json").json()

    prefix = "/people/{username}/handspun"
    assert {
        (path, method) for path, item in document["paths"].items() for method in item
    } == {
        (f"{prefix}/list.json", "get"),
        (f"{prefix}/create.json", "post"),
        (f"{prefix}/{{id}}.json", "get"),
        (f"{prefix}/{{id}}.json", "post"),
    }
    create_route = document["paths"][f"{prefix}/create.json"]["post"]
    schema = create_route["requestBody"]["content"]["application/json"]["schema"]
    assert "twist_direction" in schema["properties"]
    assert "422" not in create_route["responses"]
    assert "$defs" not in json.dumps(document)


def test_the_api_requires_a_username() -> None:
    with pytest.raises(RuntimeError, match="RAVELRY_USERNAME"):
        create_app(HandspunSettings(_env_file=None, ravelry_username=""))

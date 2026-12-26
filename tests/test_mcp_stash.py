"""In-memory MCP tests for the yarn stash tools with a fake Ravelry client."""

import json
from contextlib import nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryNotFound, RavelryUnconfirmedRequest
from mcp import Client

ENTRY = {
    "id": 7,
    "name": "Sample skein",
    "handspun": True,
    "stash_status": {"id": 1, "name": "In stash"},
    "user": {"username": "sample-account"},
}


class FakeRavelryClient:
    def __init__(self) -> None:
        self.writes: list[tuple[str, dict]] = []

    def get(self, path, *, params=None):
        if path.endswith("/list.json"):
            return {"stash": [ENTRY], "paginator": {"results": 1, "page_count": 1}}
        if path.endswith("/7.json"):
            return {"stash": ENTRY}
        raise RavelryNotFound("missing", status_code=404)

    def post(self, path, *, data=None):
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        name = payload.get("pack", {}).get("personal_name", ENTRY["name"])
        return {"stash": {**ENTRY, "name": name}}

    def iter_pages(self, *args, **kwargs):
        yield ENTRY
        yield {**ENTRY, "id": 8, "handspun": False}


async def call(client: FakeRavelryClient, tool: str, arguments: dict):
    settings = Settings(
        _env_file=None,
        ravelry_access_key="test-access",
        ravelry_personal_key="test-personal",
        ravelry_username="sample-account",
    )
    server = create_mcp_server(
        settings, ravelry_client_factory=lambda _: nullcontext(client)
    )
    async with Client(server) as mcp_client:
        return await mcp_client.call_tool(tool, arguments)


def run(client: FakeRavelryClient, tool: str, arguments: dict):
    return anyio.run(call, client, tool, arguments)


@pytest.mark.parametrize("arguments", [{}, {"handspun": True}])
def test_list_stash_returns_a_page(arguments: dict) -> None:
    result = run(FakeRavelryClient(), "list_stash", arguments)

    assert result.is_error is False
    assert result.structured_content == {
        "status": "success",
        "data": {
            "page": 1,
            "page_size": 20,
            "total": 1,
            "page_count": 1,
            "stash": [ENTRY],
        },
    }


def test_get_stash_returns_the_entry() -> None:
    result = run(FakeRavelryClient(), "get_stash", {"stash_id": 7})

    assert result.structured_content["data"] == {"stash": ENTRY}


def test_create_stash_writes_the_entry() -> None:
    client = FakeRavelryClient()

    result = run(client, "create_stash", {"name": "New skein", "handspun": True})

    assert result.is_error is False
    assert result.structured_content["data"]["stash"]["name"] == "New skein"
    assert client.writes == [
        (
            "/people/sample-account/stash/create.json",
            {"handspun": True, "pack": {"personal_name": "New skein"}},
        )
    ]


def test_update_stash_accepts_changes_and_clear_fields() -> None:
    client = FakeRavelryClient()

    result = run(
        client,
        "update_stash",
        {"stash_id": 7, "location": "Box 2", "clear_fields": ["notes"]},
    )

    assert result.is_error is False
    assert client.writes == [
        ("/people/sample-account/stash/7.json", {"location": "Box 2", "notes": ""})
    ]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("get_stash", {"stash_id": 404}, "not_found"),
        ("update_stash", {"stash_id": 404, "notes": "x"}, "not_found"),
        ("update_stash", {"stash_id": 7}, "validation_failed"),
        ("create_stash", {}, "validation_failed"),
        ("create_stash", {"name": "x", "status": "Eaten"}, "Valid options: In stash"),
        ("list_stash", {"page_size": 101}, "page_size"),
        ("get_stash", {"stash_id": 0}, "stash_id"),
        ("create_stash", {"name": "x", "skeins": 0}, "skeins"),
        ("update_stash", {"stash_id": 7, "clear_fields": ["name"]}, "clear_fields"),
    ],
)
def test_errors_are_reported_and_nothing_is_written(tool, arguments, message) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert message in result.content[0].text
    assert client.writes == []


def test_a_write_without_an_answer_is_reported_as_unconfirmed() -> None:
    class SilentClient(FakeRavelryClient):
        def post(self, path, *, data=None):
            raise RavelryUnconfirmedRequest("ReadTimeout")

    result = run(SilentClient(), "create_stash", {"name": "x"})

    assert result.is_error is True
    assert "may or may not have been saved" in result.content[0].text

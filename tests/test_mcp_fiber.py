"""In-memory MCP tests for the fiber stash tools with a fake Ravelry client."""

import json
from contextlib import nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryNotFound
from mcp import Client

ENTRY = {
    "id": 7,
    "name": "Sample roving",
    "stash_status": {"id": 1, "name": "In stash"},
    "user": {"username": "sample-account"},
}


class FakeRavelryClient:
    def __init__(self) -> None:
        self.writes: list[tuple[str, dict]] = []

    def get(self, path, *, params=None):
        if path.endswith("/fiber/7.json"):
            return {"fiber_stash": ENTRY}
        raise RavelryNotFound("missing", status_code=404)

    def post(self, path, *, data=None):
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        return {"fiber_stash": {**ENTRY, "name": payload.get("name", ENTRY["name"])}}

    def iter_pages(self, *args, **kwargs):
        yield {"stash": "", "fiber_stash": ENTRY}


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


def test_list_and_get_fiber() -> None:
    listed = run(FakeRavelryClient(), "list_fiber", {})
    found = run(FakeRavelryClient(), "get_fiber", {"fiber_id": 7})

    assert listed.structured_content["data"] == {
        "page": 1,
        "page_size": 20,
        "total": 1,
        "page_count": 1,
        "fiber_stash": [ENTRY],
    }
    assert found.structured_content["data"] == {"fiber_stash": ENTRY}


def test_create_and_update_fiber() -> None:
    client = FakeRavelryClient()

    created = run(client, "create_fiber", {"name": "New roving"})
    updated = run(
        client,
        "update_fiber",
        {"fiber_id": 7, "location": "Box 2", "clear_fields": ["notes"]},
    )

    assert created.structured_content["data"]["fiber_stash"]["name"] == "New roving"
    assert updated.is_error is False
    assert client.writes == [
        ("/people/sample-account/fiber/create.json", {"name": "New roving"}),
        ("/people/sample-account/fiber/7.json", {"notes": "", "location": "Box 2"}),
    ]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("get_fiber", {"fiber_id": 404}, "not_found"),
        ("update_fiber", {"fiber_id": 404, "notes": "x"}, "not_found"),
        ("update_fiber", {"fiber_id": 7}, "validation_failed"),
        ("create_fiber", {"name": "x", "status": 99}, "Valid options: In stash"),
        ("create_fiber", {}, "name"),
        ("update_fiber", {"fiber_id": 7, "clear_fields": ["name"]}, "clear_fields"),
    ],
)
def test_errors_are_reported_and_nothing_is_written(tool, arguments, message) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert message in result.content[0].text
    assert client.writes == []

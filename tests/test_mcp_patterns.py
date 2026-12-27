"""In-memory MCP tests for patterns with a fake Ravelry client."""

import json
from contextlib import nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryNotFound
from mcp import Client

PATTERN = {"id": 55, "name": "Sample cowl", "permalink": "sample-cowl"}


class FakeRavelryClient:
    def __init__(self) -> None:
        self.writes: list[tuple[str, dict]] = []

    def get(self, path, *, params=None):
        if path == "/patterns/search.json":
            return {
                "patterns": [PATTERN],
                "paginator": {"results": 1, "page_count": 1},
            }
        if path == "/patterns/55.json":
            return {"pattern": PATTERN}
        if path == "/projects/sample-account/123.json":
            return {"project": {"id": 123, "user": {"username": "sample-account"}}}
        raise RavelryNotFound("missing", status_code=404)

    def post(self, path, *, data=None):
        if path == "/projects/crafts.json":
            return {"crafts": [{"id": 2, "name": "Knitting"}]}
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        return {"project": {"id": 123, **payload}}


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


def test_search_patterns_returns_a_page() -> None:
    result = run(FakeRavelryClient(), "search_patterns", {"query": "sample cowl"})

    assert result.is_error is False
    assert result.structured_content == {
        "status": "success",
        "data": {
            "page": 1,
            "page_size": 10,
            "total": 1,
            "page_count": 1,
            "patterns": [PATTERN],
        },
    }


@pytest.mark.parametrize(
    ("tool", "arguments", "path"),
    [
        ("create_project", {"name": "Cowl"}, "/projects/sample-account/create.json"),
        ("update_project", {"project_id": 123}, "/projects/sample-account/123.json"),
    ],
)
def test_project_tools_link_a_pattern(tool: str, arguments: dict, path: str) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, {**arguments, "pattern_id": 55})

    assert result.is_error is False
    assert result.structured_content["data"]["project"]["pattern_id"] == 55
    assert [write[0] for write in client.writes] == [path]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("search_patterns", {"query": " "}, "validation_failed"),
        ("search_patterns", {"query": "x", "page_size": 101}, "page_size"),
        ("update_project", {"project_id": 123, "pattern_id": 99}, "search_patterns"),
        ("update_project", {"project_id": 123, "pattern_id": 0}, "pattern_id"),
    ],
)
def test_invalid_input_is_reported_and_nothing_is_written(
    tool: str, arguments: dict, message: str
) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert message in result.content[0].text
    assert client.writes == []

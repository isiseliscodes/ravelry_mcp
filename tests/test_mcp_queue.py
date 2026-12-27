"""In-memory MCP tests for the queue tools with a fake Ravelry client."""

from contextlib import nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from mcp import Client
from tests.queue_fake import FakeQueueClient


async def call(client: FakeQueueClient, tool: str, arguments: dict):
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


def run(client: FakeQueueClient, tool: str, arguments: dict):
    return anyio.run(call, client, tool, arguments)


def test_list_queue_returns_a_page() -> None:
    result = run(FakeQueueClient(), "list_queue", {})

    assert result.is_error is False
    data = result.structured_content["data"]
    assert (data["page"], data["page_size"]) == (1, 20)
    assert (data["total"], data["page_count"]) == (3, 1)
    assert [entry["id"] for entry in data["queued_projects"]] == [101, 102, 103]


@pytest.mark.parametrize(
    ("tool", "arguments", "order"),
    [
        ("add_to_queue", {"pattern_id": 42, "position": 1}, [900, 101, 102, 103]),
        ("move_in_queue", {"queue_id": 103, "position": 1}, [103, 101, 102]),
        ("move_in_queue", {"queue_id": 101}, [102, 103, 101]),
        (
            "update_queue_entry",
            {"queue_id": 101, "notes": "x", "clear_fields": ["make_for"]},
            [101, 102, 103],
        ),
    ],
)
def test_writes_return_the_saved_entry(tool, arguments, order) -> None:
    client = FakeQueueClient()

    result = run(client, tool, arguments)

    assert result.is_error is False
    assert client.order() == order
    entry = result.structured_content["data"]["queued_project"]
    assert order[entry["position_in_queue"] - 1] == entry["id"]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("list_queue", {"page_size": 101}, "page_size"),
        ("add_to_queue", {"pattern_id": 1}, "already in the queue"),
        ("add_to_queue", {"pattern_id": 404}, "validation_failed"),
        ("move_in_queue", {"queue_id": 555}, "not_found"),
        ("move_in_queue", {"queue_id": 101, "position": 9}, "from 1 to 3"),
        ("update_queue_entry", {"queue_id": 101}, "validation_failed"),
        ("update_queue_entry", {"queue_id": 101, "clear_fields": ["id"]}, "clear"),
    ],
)
def test_errors_are_reported_and_nothing_is_written(tool, arguments, message) -> None:
    client = FakeQueueClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert message in result.content[0].text
    assert client.writes == []

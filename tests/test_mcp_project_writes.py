"""In-memory MCP tests for the project write tools with a fake Ravelry client."""

import json
from contextlib import nullcontext
from datetime import UTC, datetime

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryNotFound, RavelryUnavailable
from mcp import Client

NOW = datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
CRAFTS = {"crafts": [{"id": 2, "name": "Knitting", "permalink": "knitting"}]}
STATUSES = {
    "project_statuses": [
        {"id": 1, "name": "In progress", "permalink": "in-progress"},
        {"id": 2, "name": "Finished", "permalink": "finished"},
    ]
}


class FakeRavelryClient:
    def __init__(self) -> None:
        self.writes: list[tuple[str, dict]] = []
        self.override: dict = {}
        self.post_error: Exception | None = None

    def get_current_user(self):
        return {"user": {"username": "sample-account"}}

    def get(self, path, *, params=None):
        if path.endswith("/404.json"):
            raise RavelryNotFound("missing", status_code=404)
        project_id = int(path.rsplit("/", 1)[1].removesuffix(".json"))
        return {"project": {"id": project_id, "user": {"username": "sample-account"}}}

    def post(self, path, *, data=None):
        if path == "/projects/crafts.json":
            return CRAFTS
        if path == "/projects/project_statuses.json":
            return STATUSES
        if self.post_error:
            raise self.post_error
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        return {"project": {"id": 123, **payload, **self.override}}

    def iter_pages(self, *args, **kwargs):
        raise NotImplementedError


def make_settings(timezone: str = "Pacific/Auckland") -> Settings:
    return Settings(
        _env_file=None,
        ravelry_access_key="test-access",
        ravelry_personal_key="test-personal",
        ravelry_username="sample-account",
        ravelry_timezone=timezone,
    )


def make_server(client: FakeRavelryClient):
    factory = lambda _settings: nullcontext(client)  # noqa: E731
    return create_mcp_server(
        make_settings(),
        client_factory=factory,
        project_client_factory=factory,
        clock=lambda: NOW,
    )


async def call(client: FakeRavelryClient, tool: str, arguments: dict):
    async with Client(make_server(client)) as mcp_client:
        return await mcp_client.call_tool(tool, arguments)


def run(client: FakeRavelryClient, tool: str, arguments: dict):
    return anyio.run(call, client, tool, arguments)


def test_create_project_returns_the_saved_project() -> None:
    client = FakeRavelryClient()

    result = run(client, "create_project", {"name": "Sample hat", "progress": 0})

    assert result.is_error is False
    assert result.structured_content == {
        "status": "success",
        "data": {
            "project": {
                "id": 123,
                "name": "Sample hat",
                "craft_id": 2,
                "progress": 0,
            }
        },
    }
    assert client.writes[0][0] == "/projects/sample-account/create.json"


def test_update_project_accepts_names_and_clear_fields() -> None:
    client = FakeRavelryClient()

    result = run(
        client,
        "update_project",
        {"project_id": 123, "status": "in progress", "clear_fields": ["notes"]},
    )

    assert result.is_error is False
    assert client.writes == [
        ("/projects/sample-account/123.json", {"project_status_id": 1, "notes": ""})
    ]


def test_finishing_uses_the_configured_timezone_for_today() -> None:
    client = FakeRavelryClient()

    run(client, "update_project", {"project_id": 123, "status": "Finished"})

    # 23:30 UTC on 15 December is already 16 December in Auckland.
    assert client.writes[0][1]["completed"] == "2026/12/16"


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("create_project", {"name": "x", "craft": "Spinning"}, "Unknown craft"),
        ("create_project", {"name": "x", "started": "2026-02-30"}, "calendar date"),
        ("update_project", {"project_id": 123}, "at least one field"),
        ("update_project", {"project_id": 123, "status": 99}, "Unknown status"),
    ],
)
def test_validation_failures_are_reported_and_nothing_is_written(
    tool: str, arguments: dict, message: str
) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert "validation_failed" in result.content[0].text
    assert message in result.content[0].text
    assert client.writes == []


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("create_project", {"name": "x", "progress": 101}),
        ("create_project", {"name": "x", "progress": -1}),
        ("create_project", {}),
        ("update_project", {"project_id": 0, "progress": 1}),
        ("update_project", {"project_id": 1, "clear_fields": ["status"]}),
        ("update_project", {"project_id": 1, "clear_fields": ["progress"]}),
    ],
)
def test_invalid_arguments_are_rejected_by_the_tool_schema(
    tool: str, arguments: dict
) -> None:
    client = FakeRavelryClient()

    result = run(client, tool, arguments)

    assert result.is_error is True
    assert client.writes == []


def test_updating_a_missing_project_reports_not_found() -> None:
    client = FakeRavelryClient()

    result = run(client, "update_project", {"project_id": 404, "progress": 5})

    assert result.is_error is True
    assert "not_found" in result.content[0].text
    assert client.writes == []


def test_a_ravelry_outage_is_reported_as_service_unavailable() -> None:
    client = FakeRavelryClient()
    client.post_error = RavelryUnavailable("down", status_code=503)

    result = run(client, "update_project", {"project_id": 123, "progress": 5})

    assert result.is_error is True
    assert "service_unavailable" in result.content[0].text


def test_values_ravelry_stores_differently_are_reported() -> None:
    client = FakeRavelryClient()
    client.override = {"progress": 127}

    result = run(client, "update_project", {"project_id": 123, "progress": 100})

    assert result.is_error is True
    assert "write_mismatch" in result.content[0].text
    assert "progress" in result.content[0].text


async def list_tool_annotations(client: FakeRavelryClient):
    async with Client(make_server(client)) as mcp_client:
        return {t.name: t.annotations for t in (await mcp_client.list_tools()).tools}


def test_write_tools_declare_they_are_not_read_only_or_destructive() -> None:
    annotations = anyio.run(list_tool_annotations, FakeRavelryClient())

    assert set(annotations) == {
        "whoami",
        "list_projects",
        "get_project",
        "create_project",
        "update_project",
    }
    for name in ("create_project", "update_project"):
        assert annotations[name].read_only_hint is False
        assert annotations[name].destructive_hint is False
    assert annotations["create_project"].idempotent_hint is False
    assert annotations["update_project"].idempotent_hint is True
    assert annotations["get_project"].read_only_hint is True

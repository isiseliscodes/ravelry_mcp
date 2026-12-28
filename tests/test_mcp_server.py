"""In-memory MCP tests; all Ravelry calls use a fake client."""

from contextlib import nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryAccountMismatch, RavelryUnavailable
from mcp import Client


class FakeRavelryClient:
    def __init__(self, username: str | None = None, error: Exception | None = None):
        self._username = username
        self._error = error

    def get_current_user(self) -> dict[str, dict[str, str]]:
        if self._error:
            raise self._error
        return {"user": {"username": self._username or ""}}


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        ravelry_access_key="test-access",
        ravelry_personal_key="test-personal",
        ravelry_username="sample-account",
    )


async def list_tools_and_call_whoami(server):
    async with Client(server) as client:
        tools = await client.list_tools()
        result = await client.call_tool("whoami", {})
    return tools, result


def test_whoami_is_registered_and_returns_shared_success_envelope() -> None:
    server = create_mcp_server(
        make_settings(),
        client_factory=lambda _: nullcontext(
            FakeRavelryClient(username="sample-account")
        ),
    )

    tools, result = anyio.run(list_tools_and_call_whoami, server)

    assert {tool.name for tool in tools.tools} == {
        "whoami",
        "list_projects",
        "get_project",
        "create_project",
        "update_project",
        "add_project_photo",
        "search_patterns",
        "list_stash",
        "get_stash",
        "create_stash",
        "update_stash",
        "list_fiber",
        "get_fiber",
        "create_fiber",
        "update_fiber",
        "list_queue",
        "add_to_queue",
        "move_in_queue",
        "update_queue_entry",
        "list_handspun",
        "get_handspun",
        "create_handspun",
        "update_handspun_progress",
        "finish_handspun",
    }
    read_only = {t.name for t in tools.tools if t.annotations.read_only_hint}
    assert read_only == {
        "whoami",
        "list_projects",
        "get_project",
        "search_patterns",
        "list_stash",
        "get_stash",
        "list_fiber",
        "get_fiber",
        "list_queue",
        "list_handspun",
        "get_handspun",
    }
    assert result.is_error is False
    assert result.structured_content == {
        "status": "success",
        "data": {"username": "sample-account"},
    }


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (
            RavelryAccountMismatch("account mismatch"),
            "account_mismatch",
        ),
        (RavelryUnavailable("service unavailable"), "service_unavailable"),
    ],
)
def test_whoami_returns_standard_mcp_error(
    error: Exception, expected_code: str
) -> None:
    server = create_mcp_server(
        make_settings(),
        client_factory=lambda _: nullcontext(FakeRavelryClient(error=error)),
    )

    _, result = anyio.run(list_tools_and_call_whoami, server)

    assert result.is_error is True
    assert result.structured_content is None
    assert expected_code in result.content[0].text

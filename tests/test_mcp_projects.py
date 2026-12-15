"""In-memory MCP tests for project tools with a fake Ravelry client."""

from contextlib import AbstractContextManager, nullcontext

import anyio
import pytest

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryForbidden, RavelryNotFound, RavelryUnavailable
from mcp import Client

SAMPLE_PROJECT = {
    "id": 123,
    "name": "Sample project",
    "user": {"username": "sample-account"},
}


PAGINATOR = {"results": 88, "page_count": 18}


class FakeRavelryClient:
    def get_current_user(self):
        return {"user": {"username": "sample-account"}}

    def get(self, path, *, params=None):
        if path.endswith("/list.json"):
            if params and params.get("page", 1) > 1:
                return {"projects": [], "paginator": PAGINATOR}
            return {
                "projects": [{"id": 123, "name": "Sample project"}],
                "paginator": PAGINATOR,
            }
        if path.endswith("/404.json"):
            raise RavelryNotFound("missing", status_code=404)
        if path.endswith("/403.json"):
            raise RavelryForbidden("denied", status_code=403)
        if path.endswith("/500.json"):
            return {"project": []}
        if path.endswith("/503.json"):
            raise RavelryUnavailable("down", status_code=503)
        return {"project": SAMPLE_PROJECT}

    def post(self, path, *, data=None):
        return {}

    def iter_pages(self, *args, **kwargs):
        raise NotImplementedError


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        ravelry_access_key="test-access",
        ravelry_personal_key="test-personal",
        ravelry_username="sample-account",
    )


def make_client_factory(
    _settings: Settings,
) -> AbstractContextManager[FakeRavelryClient]:
    return nullcontext(FakeRavelryClient())


async def call_project_tools(server):
    async with Client(server) as client:
        listing = await client.call_tool("list_projects", {"page": 2, "page_size": 5})
        detail = await client.call_tool("get_project", {"project_id": 123})
    return listing, detail


def test_project_tools_return_shared_success_envelopes() -> None:
    server = create_mcp_server(
        make_settings(),
        client_factory=make_client_factory,
        project_client_factory=make_client_factory,
    )

    listing, detail = anyio.run(call_project_tools, server)

    assert listing.is_error is False
    assert listing.structured_content == {
        "status": "success",
        "data": {
            "page": 2,
            "page_size": 5,
            "total": 88,
            "page_count": 18,
            "projects": [],
        },
    }
    assert detail.is_error is False
    assert detail.structured_content == {
        "status": "success",
        "data": {"project": SAMPLE_PROJECT},
    }


def make_server():
    return create_mcp_server(
        make_settings(),
        client_factory=make_client_factory,
        project_client_factory=make_client_factory,
    )


async def call_tool(name, arguments):
    async with Client(make_server()) as client:
        return await client.call_tool(name, arguments)


def error_text(result) -> str:
    return result.content[0].text


@pytest.mark.parametrize(
    ("project_id", "expected"),
    [
        (404, "not_found"),
        (403, "access_denied"),
        (500, "invalid_response"),
        (503, "service_unavailable"),
    ],
)
def test_get_project_failures_use_specific_error_codes(project_id, expected) -> None:
    result = anyio.run(call_tool, "get_project", {"project_id": project_id})

    assert result.is_error is True
    assert expected in error_text(result)
    assert ".env" not in error_text(result) or expected == "access_denied"
    assert "verify the configured account" not in error_text(result)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("list_projects", {"page": 0}),
        ("list_projects", {"page_size": 0}),
        ("list_projects", {"page_size": 101}),
        ("get_project", {"project_id": 0}),
    ],
)
def test_invalid_arguments_are_rejected_before_calling_ravelry(tool, arguments) -> None:
    result = anyio.run(call_tool, tool, arguments)

    assert result.is_error is True

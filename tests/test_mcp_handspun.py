"""The handspun MCP tools, end to end: MCP -> HTTP client -> API -> database.

Only Ravelry is faked. All data is invented.
"""

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace

import anyio
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.handspun.api import create_app
from app.handspun.client import HttpHandspunClient
from app.handspun.config import HandspunSettings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import RavelryNotFound, RavelryUnconfirmedRequest
from mcp import Client

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
USER = {"username": "sample-account"}
TAG = "handspun-1-20261215120000"


class FakeRavelryClient:
    """A stash that remembers what is created, and one fiber entry (ID 7)."""

    def __init__(self) -> None:
        self.stash: dict[int, dict] = {}
        self.payloads: list[dict] = []
        self.lose_next_answer = False
        self.fail_next_write = False
        self.round_weights = False
        self.list_tags = True

    def get(self, path, *, params=None):
        if path.endswith("/fiber/7.json"):
            return {"fiber_stash": {"id": 7, "user": USER}}
        stash_id = int(path.rsplit("/", 1)[1].removesuffix(".json"))
        if "/stash/" in path and stash_id in self.stash:
            return {"stash": self.stash[stash_id]}
        raise RavelryNotFound("missing", status_code=404)

    def post(self, path, *, data=None):
        assert path == "/people/sample-account/stash/create.json"
        if self.fail_next_write:
            self.fail_next_write = False
            raise RavelryUnconfirmedRequest("sample: never arrived")
        payload = json.loads(data["data"])
        self.payloads.append(payload)
        pack = payload["pack"]
        entry = {
            "id": 500 + len(self.payloads),
            "name": pack["personal_name"],
            "handspun": payload["handspun"],
            "tag_names": payload["tag_list"].split(),
            "stash_status": {"id": 1},
            "packs": [
                {
                    "primary_pack_id": "",
                    "skeins": pack.get("skeins"),
                    "grams_per_skein": pack.get("skein_weight"),
                }
            ],
            "user": USER,
        }
        if self.round_weights:
            entry["packs"][0]["grams_per_skein"] = 1
        self.stash[entry["id"]] = entry
        if self.lose_next_answer:
            self.lose_next_answer = False
            raise RavelryUnconfirmedRequest("sample: answer lost")
        return {"stash": entry}

    def iter_pages(self, path, **kwargs):
        assert path == "/people/sample-account/stash/list.json"
        for entry in list(self.stash.values()):
            hidden = () if self.list_tags else ("tag_names",)
            yield {k: v for k, v in entry.items() if k not in hidden}


@pytest.fixture
def tools(handspun_engine, tmp_path) -> Iterator[SimpleNamespace]:
    """The Ravelry fake, a way to call tools, and a switch to break the API."""
    api = create_app(
        HandspunSettings(
            _env_file=None,
            ravelry_username="sample-account",
            handspun_database_url=str(handspun_engine.url),
        ),
        clock=lambda: NOW,
    )
    ravelry = FakeRavelryClient()
    state = SimpleNamespace(ravelry=ravelry, fail_stash_link=False)

    with TestClient(api, base_url="http://handspun-api:8000") as api_client:

        def forward(request: httpx.Request) -> httpx.Response:
            if state.fail_stash_link and b"stash_id%22" in request.content:
                raise httpx.ConnectError("sample: API stopped")
            answer = api_client.request(
                request.method,
                str(request.url),
                content=request.content,
                headers=dict(request.headers),
            )
            return httpx.Response(answer.status_code, content=answer.content)

        server = create_mcp_server(
            Settings(
                _env_file=None,
                ravelry_access_key="test-access",
                ravelry_personal_key="test-personal",
                ravelry_username="sample-account",
                handspun_lock_file=tmp_path / "finish.lock",
            ),
            ravelry_client_factory=lambda _: nullcontext(ravelry),
            handspun_client_factory=lambda settings: HttpHandspunClient(
                settings.handspun_api_url,
                settings.ravelry_username,
                transport=httpx.MockTransport(forward),
            ),
        )

        async def call(tool: str, arguments: dict):
            async with Client(server) as mcp_client:
                return await mcp_client.call_tool(tool, arguments)

        def run(tool: str, **arguments) -> dict:
            result = anyio.run(call, tool, arguments)
            assert result.is_error is False, result.content[0].text
            return result.structured_content["data"]

        def fail(tool: str, **arguments) -> str:
            result = anyio.run(call, tool, arguments)
            assert result.is_error is True
            return result.content[0].text

        state.run, state.fail = run, fail
        yield state


def test_the_whole_flow_from_fiber_to_skein(tools) -> None:
    created = tools.run(
        "create_handspun", name="Sample spin", fiber_stash_id=7, tools=["Wheel"]
    )["handspun_project"]
    updated = tools.run(
        "update_handspun_progress", project_id=created["id"], progress=60, wpi=14
    )["handspun_project"]
    finished = tools.run(
        "finish_handspun",
        project_id=created["id"],
        completed="2026-12-14",
        colorway="Sample blue",
        tags=["merino"],
        skeins=2,
        grams_per_skein=50,
    )

    assert (created["fiber_stash_id"], created["status_name"]) == (7, "In progress")
    assert (updated["progress"], updated["wpi"], updated["tools"]) == (
        60,
        14,
        ["Wheel"],
    )
    project = finished["handspun_project"]
    assert (project["status_name"], project["progress"]) == ("Finished", 100)
    assert project["completed"] == "2026/12/14"
    assert project["stash_id"] == finished["stash"]["id"] == 501
    assert finished["stash_created"] is True
    assert tools.ravelry.payloads == [
        {
            "handspun": True,
            "tag_list": f"merino {TAG}",
            "pack": {
                "personal_name": "Sample spin",
                "colorway": "Sample blue",
                "skeins": "2.0",
                "skein_weight": "50.0",
                "weight_units": "grams",
            },
        }
    ]


def test_list_and_get(tools) -> None:
    tools.run("create_handspun", name="One")
    project = tools.run("create_handspun", name="Two")["handspun_project"]

    listed = tools.run("list_handspun", page_size=1)

    assert (listed["total"], listed["page_count"]) == (2, 2)
    assert listed["handspun_projects"] == [project]
    assert tools.run("get_handspun", project_id=2)["handspun_project"] == project


def test_finishing_twice_creates_one_skein(tools) -> None:
    tools.run("create_handspun", name="Spin")

    first = tools.run("finish_handspun", project_id=1)
    second = tools.run("finish_handspun", project_id=1)

    assert (first["stash_created"], second["stash_created"]) == (True, False)
    assert first["stash"] == second["stash"]
    assert len(tools.ravelry.stash) == 1


def test_retry_after_ravelry_saved_the_skein_but_its_answer_was_lost(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.ravelry.lose_next_answer = True

    assert "may or may not have been saved" in tools.fail(
        "finish_handspun", project_id=1
    )
    retried = tools.run("finish_handspun", project_id=1)

    assert retried["stash_created"] is False
    assert retried["handspun_project"]["stash_id"] == 501
    assert len(tools.ravelry.stash) == 1


def test_retry_after_the_skein_was_never_saved(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.ravelry.fail_next_write = True

    tools.fail("finish_handspun", project_id=1)
    retried = tools.run("finish_handspun", project_id=1)

    assert retried["stash_created"] is True
    assert len(tools.ravelry.stash) == 1


def test_retry_after_the_skein_id_could_not_be_recorded(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.fail_stash_link = True

    assert "docker compose up -d handspun-api" in tools.fail(
        "finish_handspun", project_id=1
    )
    tools.fail_stash_link = False
    retried = tools.run("finish_handspun", project_id=1)

    assert retried["handspun_project"]["stash_id"] == 501
    assert len(tools.ravelry.stash) == 1


def test_a_skein_saved_with_other_values_is_still_linked(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.ravelry.round_weights = True

    assert "write_mismatch" in tools.fail(
        "finish_handspun", project_id=1, grams_per_skein=50
    )

    project = tools.run("get_handspun", project_id=1)["handspun_project"]
    assert project["stash_id"] == 501
    assert tools.run("finish_handspun", project_id=1)["stash_created"] is False


def test_nothing_is_created_when_the_list_does_not_show_tags(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.ravelry.lose_next_answer = True
    tools.fail("finish_handspun", project_id=1)
    tools.ravelry.list_tags = False

    assert "invalid_response" in tools.fail("finish_handspun", project_id=1)

    assert len(tools.ravelry.stash) == 1


def test_simultaneous_finishes_create_one_skein(tools) -> None:
    tools.run("create_handspun", name="Spin")

    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: tools.run("finish_handspun", project_id=1), range(2))
        )

    assert sorted(result["stash_created"] for result in results) == [False, True]
    assert len(tools.ravelry.stash) == 1


@pytest.mark.parametrize(
    "arguments",
    [
        {"tags": ["two words"]},
        {"yards_per_skein": 1, "meters_per_skein": 1},
        {"completed": "2026-02-30"},
        {"completed": "2026-11-30"},  # before the project started
    ],
)
def test_invalid_finish_input_changes_nothing_anywhere(tools, arguments) -> None:
    before = tools.run("create_handspun", name="Spin", started="2026-12-01")

    assert "validation_failed" in tools.fail(
        "finish_handspun", project_id=1, **arguments
    )

    assert tools.run("get_handspun", project_id=1) == before
    assert tools.ravelry.stash == {}


def test_a_deleted_skein_is_reported_and_can_be_replaced(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.run("finish_handspun", project_id=1)
    tools.ravelry.stash.clear()

    assert "no longer exists" in tools.fail("finish_handspun", project_id=1)
    tools.run("update_handspun_progress", project_id=1, clear_fields=["stash_id"])
    replaced = tools.run("finish_handspun", project_id=1)

    assert replaced["stash_created"] is True
    assert replaced["handspun_project"]["stash_id"] == replaced["stash"]["id"]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        (
            "create_handspun",
            {"name": "x", "fiber_stash_id": 8},
            "fiber_stash_id 8 is not",
        ),
        ("create_handspun", {"name": " "}, "Blank text"),
        ("create_handspun", {"name": "x", "started": "soon"}, "YYYY-MM-DD"),
        ("create_handspun", {"name": "x", "wpi": 0}, "wpi"),
        ("create_handspun", {"name": "x", "twist_direction": "left"}, "twist"),
        ("update_handspun_progress", {"project_id": 1}, "at least one field"),
        (
            "update_handspun_progress",
            {"project_id": 1, "fiber_stash_id": 8},
            "fiber_stash_id 8 is not",
        ),
        (
            "update_handspun_progress",
            {"project_id": 1, "status": "Finished"},
            "Use finish_handspun",
        ),
        (
            "update_handspun_progress",
            {"project_id": 1, "status": "Eaten"},
            "Valid options: In progress (1)",
        ),
        (
            "update_handspun_progress",
            {"project_id": 1, "notes": "x", "clear_fields": ["notes"]},
            "both set and clear notes",
        ),
        (
            "update_handspun_progress",
            {"project_id": 1, "progress": 5, "status": "", "started": "", "notes": ""},
            "Blank text is not allowed for status, started, notes",
        ),
        ("finish_handspun", {"project_id": 1, "completed": ""}, "for completed"),
        ("get_handspun", {"project_id": 99}, "not_found"),
        ("update_handspun_progress", {"project_id": 99, "progress": 1}, "not_found"),
        ("finish_handspun", {"project_id": 99}, "not_found"),
    ],
)
def test_errors_are_explained_and_nothing_is_saved(
    tools, tool, arguments, message
) -> None:
    before = tools.run("create_handspun", name="Existing")

    assert message in tools.fail(tool, **arguments)

    assert tools.run("list_handspun")["handspun_projects"] == [
        before["handspun_project"]
    ]
    assert tools.ravelry.stash == {}


def test_yarn_that_already_exists_can_be_linked(tools) -> None:
    tools.run("create_handspun", name="Imported spin")
    tools.ravelry.stash[42] = {"id": 42, "tag_names": [], "user": USER}

    assert "stash_id 43 is not in the yarn stash" in tools.fail(
        "update_handspun_progress", project_id=1, stash_id=43
    )
    tools.run("update_handspun_progress", project_id=1, stash_id=42)
    finished = tools.run("finish_handspun", project_id=1)

    assert (finished["stash"]["id"], finished["stash_created"]) == (42, False)
    assert list(tools.ravelry.stash) == [42]


def test_the_synchronized_mark(tools) -> None:
    tools.run("create_handspun", name="Spin")
    tools.run("finish_handspun", project_id=1)

    def is_synchronized(tool: str, **arguments) -> bool:
        result = tools.run(tool, project_id=1, **arguments)
        return result["handspun_project"]["synchronized"]

    assert is_synchronized("update_handspun_progress", synchronized=True) is True
    assert is_synchronized("finish_handspun") is True  # repeating changes nothing
    assert is_synchronized("update_handspun_progress", wpi=14) is False


def test_the_ravelry_id_can_be_saved_and_cleared(tools) -> None:
    tools.run("create_handspun", name="Spin")

    def update(**arguments) -> dict:
        result = tools.run("update_handspun_progress", project_id=1, **arguments)
        return result["handspun_project"]

    assert update(ravelry_id=77, synchronized=True)["ravelry_id"] == 77
    assert not update(clear_fields=["ravelry_id"])["ravelry_id"]


def test_status_changes_and_clearing(tools) -> None:
    tools.run("create_handspun", name="Spin", notes="x", tools=["Wheel"])

    project = tools.run(
        "update_handspun_progress",
        project_id=1,
        status="hibernating",
        clear_fields=["notes", "tools"],
    )["handspun_project"]

    assert (project["status_name"], project["notes"], project["tools"]) == (
        "Hibernating",
        "",
        [],
    )

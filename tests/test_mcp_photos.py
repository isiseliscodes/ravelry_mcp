"""In-memory tests of add_project_photo with a fake Ravelry client."""

from contextlib import nullcontext
from pathlib import Path

import anyio
import pytest
from PIL import Image

from app.config import Settings
from app.mcp.server import create_mcp_server
from app.ravelry.errors import (
    RavelryBadRequest,
    RavelryConnectionError,
    RavelryError,
    RavelryNotFound,
    RavelryResponseError,
    RavelryUnconfirmedRequest,
    RavelryUnexpectedStatus,
)
from mcp import Client

PROJECT_PATH = "/projects/sample-account/123.json"
CREATE_PATH = "/projects/sample-account/123/create_photo.json"


class FakeRavelryClient:
    """Shows an added photo in the project after a number of reads."""

    def __init__(
        self,
        *,
        owner: str = "sample-account",
        status_reads: int = 0,
        project_reads: int = 1,
        fail_at: str | None = None,
        saves_photo: bool = True,
        error: Exception | None = None,
    ) -> None:
        self.owner = owner
        self.status_reads = status_reads
        self.project_reads = project_reads
        self.fail_at = fail_at
        self.saves_photo = saves_photo
        self.error = error or RavelryUnconfirmedRequest("timed out")
        self.sent: list[str] = []
        self.uploaded: dict | None = None
        self.added: dict | None = None

    def _send(self, path: str) -> None:
        self.sent.append(path)
        if path == self.fail_at:
            raise self.error

    def get(self, path, *, params=None):
        if path == "/upload/image/status.json":
            assert params == {"upload_token": "one-use"}
            self.status_reads -= 1
            if self.status_reads > 0:
                return {"uploads": {}}
            # Unlike the answer of the upload, this one counts from 1.
            return {"uploads": {"file1": {"image_id": 16}}}
        if path != PROJECT_PATH:
            raise RavelryNotFound("missing", status_code=404)
        photos = [{"id": 1}]
        if self.added and self.saves_photo:
            self.project_reads -= 1
            if self.project_reads <= 0:
                photos.append({"id": 2, "sort_order": 2})
        return {
            "project": {"id": 123, "user": {"username": self.owner}, "photos": photos}
        }

    def post(self, path, *, data=None):
        if path == CREATE_PATH:
            self.added = data
        self._send(path)
        if path == "/upload/request_token.json":
            return {"upload_token": "one-use"}
        return {"status_token": "status"}

    def upload(self, path, *, data, files):
        self.uploaded = {"data": data, "files": files}
        self._send(path)
        if self.status_reads:
            return {"uploads": {}}
        return {"uploads": {"file0": {"image_id": 16}}}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ravelry.photos.PHOTO_POLL_DELAYS_SECONDS", (0, 0, 0))


@pytest.fixture
def photos_dir(tmp_path: Path) -> Path:
    Image.new("RGB", (8, 8), "red").save(tmp_path / "scarf.jpg")
    return tmp_path


def run(client: FakeRavelryClient, photos_dir: Path, **arguments):
    settings = Settings(
        _env_file=None,
        ravelry_access_key="test-access",
        ravelry_personal_key="test-personal",
        ravelry_username="sample-account",
        ravelry_photos_dir=photos_dir,
    )
    server = create_mcp_server(
        settings, ravelry_client_factory=lambda _: nullcontext(client)
    )

    async def call():
        async with Client(server) as mcp_client:
            return await mcp_client.call_tool(
                "add_project_photo",
                {"project_id": 123, "filename": "scarf.jpg", **arguments},
            )

    return anyio.run(call)


@pytest.mark.parametrize("status_reads", [0, 1, 3])
def test_photo_is_uploaded_and_added(photos_dir: Path, status_reads: int) -> None:
    client = FakeRavelryClient(status_reads=status_reads, project_reads=2)

    result = run(client, photos_dir)

    assert result.is_error is False
    assert result.structured_content["data"] == {
        "project_id": 123,
        "confirmed": True,
        "photo": {"id": 2, "sort_order": 2},
    }
    assert client.sent == [
        "/upload/request_token.json",
        "/upload/image.json",
        CREATE_PATH,
    ]
    assert client.uploaded["data"] == {"upload_token": "one-use"}
    name, content, content_type = client.uploaded["files"]["file0"]
    assert (name, content_type) == ("photo.jpg", "image/jpeg")
    assert content.startswith(b"\xff\xd8")
    assert client.added == {"image_id": 16}


def test_photo_still_processing_is_not_confirmed(photos_dir: Path) -> None:
    result = run(FakeRavelryClient(project_reads=99), photos_dir)

    assert result.is_error is False
    assert result.structured_content["data"]["confirmed"] is False
    assert result.structured_content["data"]["photo"] is None


@pytest.mark.parametrize("saves_photo", [True, False])
@pytest.mark.parametrize(
    "error",
    [
        RavelryUnconfirmedRequest("timed out"),
        RavelryUnexpectedStatus("gateway timeout", status_code=504),
        RavelryError("invalid JSON"),
    ],
)
def test_unclear_answer_is_checked_and_never_repeated(
    photos_dir: Path, saves_photo: bool, error: Exception
) -> None:
    client = FakeRavelryClient(
        fail_at=CREATE_PATH, saves_photo=saves_photo, error=error
    )

    result = run(client, photos_dir)

    assert client.sent.count(CREATE_PATH) == 1
    assert result.is_error is not saves_photo
    if not saves_photo:
        assert "may or may not have been saved" in result.content[0].text


def test_rejected_photo_is_reported_as_such(photos_dir: Path) -> None:
    error = RavelryBadRequest("bad request", status_code=400)
    client = FakeRavelryClient(fail_at=CREATE_PATH, saves_photo=False, error=error)

    result = run(client, photos_dir)

    assert "HTTP 400" in result.content[0].text


@pytest.mark.parametrize("path", ["/upload/request_token.json", "/upload/image.json"])
def test_failed_upload_leaves_the_project_alone(photos_dir: Path, path: str) -> None:
    client = FakeRavelryClient(fail_at=path)

    result = run(client, photos_dir)

    assert "service_unavailable" in result.content[0].text
    assert "may or may not" not in result.content[0].text
    assert client.added is None


def test_image_without_id_is_not_added(photos_dir: Path) -> None:
    client = FakeRavelryClient(status_reads=99)

    result = run(client, photos_dir)

    assert "invalid_response" in result.content[0].text
    assert client.added is None


@pytest.mark.parametrize(
    "error", [RavelryConnectionError("offline"), RavelryResponseError("no project")]
)
def test_failed_check_after_adding_is_not_an_error(
    photos_dir: Path, error: Exception
) -> None:
    class Unreachable(FakeRavelryClient):
        def get(self, path, *, params=None):
            if self.added:
                raise error
            return super().get(path, params=params)

    result = run(Unreachable(), photos_dir)

    assert result.is_error is False
    assert result.structured_content["data"]["confirmed"] is False


@pytest.mark.parametrize(
    ("owner", "arguments", "message"),
    [
        ("other-account", {}, "not_found"),
        ("sample-account", {"project_id": 9}, "not_found"),
        ("sample-account", {"filename": "hat.jpg"}, "Available: scarf.jpg"),
        ("sample-account", {"project_id": 0}, "project_id"),
    ],
)
def test_invalid_requests_send_nothing(
    photos_dir: Path, owner: str, arguments: dict, message: str
) -> None:
    client = FakeRavelryClient(owner=owner)

    result = run(client, photos_dir, **arguments)

    assert result.is_error is True
    assert message in result.content[0].text
    assert client.sent == []

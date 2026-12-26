"""How the handspun HTTP client treats failures of the API."""

import httpx
import pytest

from app.handspun.client import HttpHandspunClient
from app.handspun.errors import (
    HandspunNotFound,
    HandspunUnavailable,
    HandspunValidationError,
)


def make_client(handler) -> HttpHandspunClient:
    return HttpHandspunClient(
        "http://handspun-api:8000/",
        "a/b",
        transport=httpx.MockTransport(handler),
    )


def test_requests_carry_no_credentials_and_encode_the_username() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"handspun_project": {"id": 1, "wpi": None}})

    with make_client(handler) as client:
        project = client.get_project(1)

    assert project == {"id": 1, "wpi": ""}
    assert requests[0].url.raw_path == b"/people/a%2Fb/handspun/1.json"
    assert "authorization" not in requests[0].headers


@pytest.mark.parametrize(
    ("response", "error", "message"),
    [
        (
            httpx.Response(400, json={"errors": ["bad wpi"]}),
            HandspunValidationError,
            "bad wpi",
        ),
        (httpx.Response(404, json={"errors": ["none"]}), HandspunNotFound, "none"),
        (httpx.Response(403, json={"errors": ["other"]}), HandspunUnavailable, "403"),
        (
            httpx.Response(400, text="Invalid host header"),
            HandspunUnavailable,
            "HTTP 400",
        ),
        (httpx.Response(500, text="oops"), HandspunUnavailable, "HTTP 500"),
        (httpx.Response(200, text="oops"), HandspunUnavailable, "HTTP 200"),
        (httpx.Response(200, json={}), HandspunUnavailable, "unexpected format"),
    ],
)
def test_error_answers(response, error, message) -> None:
    with make_client(lambda _: response) as client, pytest.raises(error, match=message):
        client.get_project(1)


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx.ConnectError, "docker compose up -d handspun-api"),
        (httpx.ReadTimeout, "may have been saved"),
    ],
)
def test_connection_problems(failure, message) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise failure("sample")

    with (
        make_client(handler) as client,
        pytest.raises(HandspunUnavailable, match=message),
    ):
        client.create_project({"name": "x"})

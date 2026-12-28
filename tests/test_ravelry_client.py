"""Unit tests for the Ravelry HTTP client; no live API requests."""

import httpx
import pytest
import respx

from app.ravelry.client import (
    HttpRavelryClient,
    get_value_or_empty,
    normalize_nulls,
)
from app.ravelry.errors import (
    RavelryBadRequest,
    RavelryConnectionError,
    RavelryError,
    RavelryForbidden,
    RavelryMethodNotAllowed,
    RavelryNotFound,
    RavelryUnauthorized,
    RavelryUnavailable,
    RavelryUnconfirmedRequest,
)

BASE = "https://api.ravelry.com"


def make_client() -> HttpRavelryClient:
    return HttpRavelryClient(
        "test-access", "test-personal", sleep_function=lambda _: None
    )


def test_current_user_uses_basic_auth_and_normalizes_nulls() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.get("/current_user.json").mock(
            return_value=httpx.Response(
                200, json={"user": {"username": "sample-user", "name": None}}
            )
        )
        with make_client() as client:
            response = client.get_current_user()
    assert response == {"user": {"username": "sample-user", "name": ""}}
    assert (
        route.calls[0].request.headers["Authorization"]
        == "Basic dGVzdC1hY2Nlc3M6dGVzdC1wZXJzb25hbA=="
    )


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (400, RavelryBadRequest),
        (401, RavelryUnauthorized),
        (403, RavelryForbidden),
        (404, RavelryNotFound),
        (405, RavelryMethodNotAllowed),
        (503, RavelryUnavailable),
    ],
)
def test_api_errors_are_mapped(status: int, error: type[Exception]) -> None:
    with respx.mock(base_url=BASE) as router:
        router.get("/current_user.json").mock(return_value=httpx.Response(status))
        with make_client() as client, pytest.raises(error):
            client.get_current_user()


def test_get_retries_503_then_succeeds() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.get("/current_user.json").mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(200, json={"user": {"username": "sample"}}),
            ]
        )
        with make_client() as client:
            response = client.get_current_user()
    assert response["user"]["username"] == "sample"
    assert route.call_count == 2


def test_get_uses_bounded_backoff_between_503_responses() -> None:
    delays: list[float] = []
    with respx.mock(base_url=BASE) as router:
        route = router.get("/current_user.json").mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(503),
                httpx.Response(200, json={"user": {"username": "sample"}}),
            ]
        )
        with HttpRavelryClient(
            "test-access", "test-personal", sleep_function=delays.append
        ) as client:
            response = client.get_current_user()
    assert response["user"]["username"] == "sample"
    assert route.call_count == 3
    assert delays == [0.25, 0.5]


def test_get_stops_after_maximum_read_attempts() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.get("/current_user.json").mock(return_value=httpx.Response(503))
        with make_client() as client, pytest.raises(RavelryUnavailable):
            client.get_current_user()
    assert route.call_count == 3


def test_post_is_not_retried_on_503() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.post("/write.json").mock(return_value=httpx.Response(503))
        with make_client() as client, pytest.raises(RavelryUnavailable):
            client.post("/write.json", data={"name": "sample"})
    assert route.call_count == 1


def test_connection_errors_are_wrapped_without_exposing_request_details() -> None:
    with respx.mock(base_url=BASE) as router:
        router.get("/current_user.json").mock(
            side_effect=httpx.ConnectError("connection failed")
        )
        with (
            make_client() as client,
            pytest.raises(RavelryConnectionError, match="ConnectError"),
        ):
            client.get_current_user()


@pytest.mark.parametrize("path", ["https://example.com/steal", "//example.com/steal"])
def test_client_rejects_paths_that_could_send_credentials_to_another_host(
    path: str,
) -> None:
    with (
        make_client() as client,
        pytest.raises(ValueError, match="relative to the API host"),
    ):
        client.get(path)


def test_pagination_yields_items_and_sends_page_parameters() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.get("/items.json").mock(
            side_effect=[
                httpx.Response(200, json={"items": [{"id": 1}, {"id": 2}]}),
                httpx.Response(200, json={"items": [{"id": 3}]}),
            ]
        )
        with make_client() as client:
            items = list(
                client.iter_pages("/items.json", collection_key="items", page_size=2)
            )
    assert items == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert [call.request.url.params["page"] for call in route.calls] == ["1", "2"]
    assert all(call.request.url.params["page_size"] == "2" for call in route.calls)


def test_pagination_continues_when_ravelry_caps_the_page_size() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(
            200,
            json={"items": [{"id": page}], "paginator": {"page_count": 3}},
        )

    with respx.mock(base_url=BASE) as router:
        route = router.get("/items.json").mock(side_effect=respond)
        with make_client() as client:
            items = list(client.iter_pages("/items.json", collection_key="items"))

    assert items == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert route.call_count == 3


def test_pagination_stops_at_an_empty_page() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.get("/items.json").mock(
            return_value=httpx.Response(
                200, json={"items": [], "paginator": {"page_count": 9}}
            )
        )
        with make_client() as client:
            assert not list(client.iter_pages("/items.json", collection_key="items"))

    assert route.call_count == 1


def test_pagination_rejects_missing_collection_field() -> None:
    with respx.mock(base_url=BASE) as router:
        router.get("/items.json").mock(return_value=httpx.Response(200, json={}))
        with (
            make_client() as client,
            pytest.raises(RavelryError, match="did not contain 'items'"),
        ):
            list(client.iter_pages("/items.json", collection_key="items"))


def test_normalize_nulls_handles_nested_values() -> None:
    assert normalize_nulls({"missing": None, "nested": [None, {"name": None}]}) == {
        "missing": "",
        "nested": ["", {"name": ""}],
    }
    assert get_value_or_empty({}, "name") == ""
    assert get_value_or_empty({"name": None}, "name") == ""


@pytest.mark.parametrize(
    ("failure", "unconfirmed"),
    [
        (httpx.ReadTimeout, True),
        (httpx.RemoteProtocolError, True),
        (httpx.ConnectError, False),
        (httpx.ConnectTimeout, False),
    ],
)
def test_post_tells_whether_the_write_may_have_been_processed(
    failure: type[httpx.RequestError], unconfirmed: bool
) -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.post("/items.json").mock(side_effect=failure("sample"))
        with make_client() as client, pytest.raises(RavelryConnectionError) as excinfo:
            client.post("/items.json", data={})

    assert isinstance(excinfo.value, RavelryUnconfirmedRequest) is unconfirmed
    assert route.call_count == 1


def test_upload_sends_the_file_without_credentials() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.post("/upload/image.json").mock(
            return_value=httpx.Response(200, json={})
        )
        with make_client() as client:
            client.upload(
                "/upload/image.json",
                data={"upload_token": "one-use"},
                files={"file0": ("photo.jpg", b"image bytes", "image/jpeg")},
            )
    request = route.calls[0].request
    assert "Authorization" not in request.headers
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    assert b"one-use" in request.content
    assert b"image bytes" in request.content


def test_upload_is_sent_once_when_unanswered() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.post("/upload/image.json").mock(side_effect=httpx.ReadTimeout)
        with make_client() as client, pytest.raises(RavelryUnconfirmedRequest):
            client.upload("/upload/image.json", data={}, files={})
    assert route.call_count == 1

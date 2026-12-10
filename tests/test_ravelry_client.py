"""Unit tests for the Ravelry HTTP client; no live API requests."""

import httpx
import pytest
import respx

from app.ravelry.client import (
    RavelryBadRequest,
    RavelryClient,
    RavelryForbidden,
    RavelryMethodNotAllowed,
    RavelryNotFound,
    RavelryUnavailable,
    get_value_or_empty,
    normalize_nulls,
)

BASE = "https://api.ravelry.com"


def make_client() -> RavelryClient:
    return RavelryClient("test-access", "test-personal")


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


def test_post_is_not_retried_on_503() -> None:
    with respx.mock(base_url=BASE) as router:
        route = router.post("/write.json").mock(return_value=httpx.Response(503))
        with make_client() as client, pytest.raises(RavelryUnavailable):
            client.post("/write.json", data={"name": "sample"})
    assert route.call_count == 1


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


def test_normalize_nulls_handles_nested_values() -> None:
    assert normalize_nulls({"missing": None, "nested": [None, {"name": None}]}) == {
        "missing": "",
        "nested": ["", {"name": ""}],
    }
    assert get_value_or_empty({}, "name") == ""
    assert get_value_or_empty({"name": None}, "name") == ""

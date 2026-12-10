"""Tests for Ravelry account identity validation."""

import pytest

from app.ravelry.account import RavelryAccountService
from app.ravelry.errors import RavelryAccountMismatch, RavelryResponseError


class FakeClient:
    def __init__(self, response: dict) -> None:
        self._response = response

    def get_current_user(self) -> dict:
        return self._response


def test_account_service_returns_configured_username() -> None:
    service = RavelryAccountService(FakeClient({"user": {"username": "sample"}}))

    assert service.verify_configured_username("sample") == "sample"


def test_account_service_rejects_mismatch() -> None:
    service = RavelryAccountService(FakeClient({"user": {"username": "other"}}))

    with pytest.raises(RavelryAccountMismatch, match="different account"):
        service.verify_configured_username("sample")


@pytest.mark.parametrize("response", [{}, {"user": None}, {"user": {"username": None}}])
def test_account_service_rejects_invalid_response(response: dict) -> None:
    service = RavelryAccountService(FakeClient(response))

    with pytest.raises(RavelryResponseError):
        service.verify_configured_username("sample")

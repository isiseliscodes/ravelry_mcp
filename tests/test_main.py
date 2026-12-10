"""Tests for the manual whoami command."""

from types import SimpleNamespace

import pytest

from app import __main__


class FakeClient:
    def __init__(self, *_: str) -> None:
        pass

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def get_current_user(self) -> dict[str, dict[str, str]]:
        return {"user": {"username": "api-account"}}


def test_whoami_rejects_account_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        __main__,
        "get_settings",
        lambda: SimpleNamespace(
            ravelry_access_key="access",
            ravelry_personal_key="personal",
            ravelry_username="configured-account",
        ),
    )
    monkeypatch.setattr(__main__, "RavelryClient", FakeClient)
    monkeypatch.setattr("sys.argv", ["app", "whoami"])

    with pytest.raises(RuntimeError, match="API returned 'api-account'"):
        __main__.main()

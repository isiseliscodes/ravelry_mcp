"""Tests for the manual whoami command."""

from types import SimpleNamespace

from app import __main__


class FakeClient:
    def __init__(self, response: dict[str, dict[str, str]]) -> None:
        self._response = response

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def get_current_user(self) -> dict[str, dict[str, str]]:
        return self._response


def install_fake_client(monkeypatch, api_username: str) -> None:
    settings = SimpleNamespace(
        ravelry_access_key="access",
        ravelry_personal_key="personal",
        ravelry_username="configured-account",
    )
    monkeypatch.setattr(__main__, "get_settings", lambda: settings)
    monkeypatch.setattr(
        __main__,
        "HttpRavelryClient",
        lambda *_args, **_kwargs: FakeClient({"user": {"username": api_username}}),
    )


def test_whoami_reports_account_mismatch(monkeypatch, capsys) -> None:
    install_fake_client(monkeypatch, "api-account")

    exit_code = __main__.main(["whoami"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "API returned 'api-account'" in captured.err
    assert captured.out == ""


def test_whoami_prints_username_when_account_matches(monkeypatch, capsys) -> None:
    install_fake_client(monkeypatch, "configured-account")

    exit_code = __main__.main(["whoami"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == "configured-account\n"
    assert captured.err == ""

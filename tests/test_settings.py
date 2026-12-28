"""Tests for environment-based settings loading."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config.settings import Settings, get_settings, load_settings

REQUIRED_ENV = {
    "RAVELRY_ACCESS_KEY": "test-access-key",
    "RAVELRY_PERSONAL_KEY": "test-personal-key",
    "RAVELRY_USERNAME": "testuser",
}

MISSING_VAR_CASES = (
    "RAVELRY_ACCESS_KEY",
    "RAVELRY_PERSONAL_KEY",
    "RAVELRY_USERNAME",
)


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)


def _clear_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in REQUIRED_ENV:
        monkeypatch.delenv(key, raising=False)


def test_settings_loads_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)

    settings = load_settings(env_file=None)

    assert settings.ravelry_access_key == "test-access-key"
    assert settings.ravelry_personal_key == "test-personal-key"
    assert settings.ravelry_username == "testuser"


def test_settings_loads_from_env_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_required_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(f"{key}={value}" for key, value in REQUIRED_ENV.items()) + "\n",
        encoding="utf-8",
    )

    settings = load_settings(env_file=str(env_file))

    assert settings.ravelry_access_key == "test-access-key"
    assert settings.ravelry_personal_key == "test-personal-key"
    assert settings.ravelry_username == "testuser"


def test_get_settings_caches_result(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.setattr(
        "app.config.settings.load_settings",
        lambda **_kwargs: Settings(
            ravelry_access_key="cached-access-key",
            ravelry_personal_key="cached-personal-key",
            ravelry_username="cached-user",
        ),
    )

    first = get_settings()
    second = get_settings()

    assert first is second
    assert first.ravelry_username == "cached-user"


@pytest.mark.parametrize("missing_var", MISSING_VAR_CASES)
def test_settings_fails_when_required_var_missing(
    monkeypatch: pytest.MonkeyPatch,
    missing_var: str,
) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.delenv(missing_var, raising=False)

    with pytest.raises(RuntimeError, match=missing_var):
        load_settings(env_file=None)


def test_settings_fails_when_all_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_required_env(monkeypatch)

    with pytest.raises(
        RuntimeError,
        match="Missing or empty required environment variable",
    ):
        load_settings(env_file=None)


def test_settings_fails_when_values_are_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in REQUIRED_ENV:
        monkeypatch.setenv(key, "")

    with pytest.raises(
        RuntimeError,
        match="Missing or empty required environment variable",
    ):
        load_settings(env_file=None)


def test_settings_direct_construction_requires_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_required_env(monkeypatch)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_timezone_defaults_to_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.delenv("RAVELRY_TIMEZONE", raising=False)

    assert load_settings(env_file=None).ravelry_timezone == "UTC"


def test_timezone_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.setenv("RAVELRY_TIMEZONE", "America/Argentina/Buenos_Aires")

    settings = load_settings(env_file=None)

    assert settings.ravelry_timezone == "America/Argentina/Buenos_Aires"


@pytest.mark.parametrize("value", ["Mars/Olympus", "", "../etc/passwd"])
def test_invalid_timezone_fails_at_startup(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    _set_required_env(monkeypatch)
    monkeypatch.setenv("RAVELRY_TIMEZONE", value)

    with pytest.raises(ValidationError, match="RAVELRY_TIMEZONE"):
        load_settings(env_file=None)


@pytest.mark.parametrize(
    ("value", "expected"), [("", "data/photos"), ("/pictures", "/pictures")]
)
def test_empty_photos_folder_means_the_default(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: str
) -> None:
    for name in ("ACCESS_KEY", "PERSONAL_KEY", "USERNAME"):
        monkeypatch.setenv(f"RAVELRY_{name}", "sample")
    monkeypatch.setenv("RAVELRY_PHOTOS_DIR", value)

    assert load_settings(env_file=None).ravelry_photos_dir == Path(expected)

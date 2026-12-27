"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BeforeValidator, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(
            f"RAVELRY_TIMEZONE {value!r} is not a valid IANA timezone name"
        ) from exc
    return value


DEFAULT_PHOTOS_DIR = Path("data/photos")
# An empty value would otherwise mean the whole project folder.
PhotosDir = Annotated[Path, BeforeValidator(lambda value: value or DEFAULT_PHOTOS_DIR)]
TimezoneName = Annotated[str, AfterValidator(_validate_timezone)]


class Settings(BaseSettings):
    """Ravelry credentials and account identity.

    Required environment variables:
    - RAVELRY_ACCESS_KEY
    - RAVELRY_PERSONAL_KEY
    - RAVELRY_USERNAME

    Optional environment variables:
    - RAVELRY_TIMEZONE: IANA timezone name used for "today" (default UTC)
    - RAVELRY_PHOTOS_DIR: folder with the photos to upload (default data/photos)
    - HANDSPUN_API_URL: base URL of the handspun API (default: compose service)
    - HANDSPUN_LOCK_FILE: lock shared by all MCP servers (default: Docker volume)
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ravelry_access_key: str = Field(min_length=1)
    ravelry_personal_key: str = Field(min_length=1)
    ravelry_username: str = Field(min_length=1)
    ravelry_timezone: TimezoneName = "UTC"
    ravelry_photos_dir: PhotosDir = DEFAULT_PHOTOS_DIR
    handspun_api_url: str = "http://handspun-api:8000"
    handspun_lock_file: Path = Path("/data/finish.lock")


def load_settings(*, env_file: str | None = ".env") -> Settings:
    """Load settings once. Raises a clear error if required vars are missing."""
    try:
        return Settings(_env_file=env_file)
    except ValidationError as exc:
        bad_fields = sorted(
            {
                str(error["loc"][0]).upper()
                for error in exc.errors()
                if error["type"] in {"missing", "string_too_short"}
            }
        )
        if bad_fields:
            names = ", ".join(bad_fields)
            raise RuntimeError(
                f"Missing or empty required environment variable(s): {names}. "
                "Copy .env.example to .env and fill in the values."
            ) from exc
        raise


@lru_cache
def get_settings() -> Settings:
    """Load and cache settings from the environment and optional `.env` file."""
    return load_settings()

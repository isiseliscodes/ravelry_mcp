"""Settings of the handspun add-on. No Ravelry credentials are needed."""

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.settings import TimezoneName


class HandspunSettings(BaseSettings):
    """Optional environment variables, all with working defaults.

    - HANDSPUN_DATABASE_URL: SQLite URL (default: file in the Docker volume)
    - RAVELRY_TIMEZONE: IANA timezone name used for "today" (default UTC)
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    handspun_database_url: str = "sqlite:////data/handspun.db"
    ravelry_timezone: TimezoneName = "UTC"

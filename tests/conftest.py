"""Shared fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from app.handspun.database import create_database_engine

PROJECT_ROOT = Path(__file__).parent.parent


@pytest.fixture
def alembic_config() -> Config:
    return Config(PROJECT_ROOT / "alembic.ini")


@pytest.fixture
def handspun_engine(tmp_path: Path, alembic_config: Config) -> Iterator[Engine]:
    """An empty handspun database, created by the real migrations."""
    engine = create_database_engine(f"sqlite:///{tmp_path / 'handspun.db'}")
    with engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()

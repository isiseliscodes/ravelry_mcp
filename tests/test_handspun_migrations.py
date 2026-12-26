"""The migrations match the models and can be undone."""

import pytest
from alembic import command
from sqlalchemy import event, inspect, text

from app.handspun.config import HandspunSettings
from app.handspun.database import create_database_engine


def test_downgrade_removes_everything_and_upgrade_restores_it(
    handspun_engine, alembic_config
) -> None:
    with handspun_engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        assert "handspun_projects" in inspect(connection).get_table_names()

        command.downgrade(alembic_config, "base")
        assert inspect(connection).get_table_names() == ["alembic_version"]

        command.upgrade(alembic_config, "head")
        assert "handspun_projects" in inspect(connection).get_table_names()


def test_existing_projects_are_kept_and_start_as_not_synchronized(
    handspun_engine, alembic_config
) -> None:
    with handspun_engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        command.downgrade(alembic_config, "0002")
        connection.execute(
            text(
                "INSERT INTO handspun_projects (username, name, project_status_id, "
                "progress, tools, skein_names, created_at, updated_at) VALUES "
                "('sample', 'Kept', 1, 40, '[]', '[]', '2026-12-01', '2026-12-01')"
            )
        )
        connection.commit()

        command.upgrade(alembic_config, "head")

        row = connection.execute(
            text("SELECT id, name, progress, synchronized FROM handspun_projects")
        ).one()
    assert tuple(row) == (1, "Kept", 40, 0)


def test_models_and_migrations_describe_the_same_schema(
    handspun_engine, alembic_config
) -> None:
    with handspun_engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        command.check(alembic_config)  # raises when they differ


def test_migrations_use_the_configured_database(
    tmp_path, monkeypatch, alembic_config
) -> None:
    database = tmp_path / "configured.db"
    monkeypatch.setenv("HANDSPUN_DATABASE_URL", f"sqlite:///{database}")

    command.upgrade(alembic_config, "head")

    assert database.exists()


def test_settings_reject_an_unknown_timezone(monkeypatch) -> None:
    monkeypatch.setenv("RAVELRY_TIMEZONE", "Mars/Olympus")

    with pytest.raises(ValueError, match="RAVELRY_TIMEZONE"):
        HandspunSettings(_env_file=None)


def test_settings_need_no_ravelry_credentials(monkeypatch) -> None:
    for name in ("HANDSPUN_DATABASE_URL", "RAVELRY_TIMEZONE", "RAVELRY_ACCESS_KEY"):
        monkeypatch.delenv(name, raising=False)

    settings = HandspunSettings(_env_file=None)

    assert settings.handspun_database_url == "sqlite:////data/handspun.db"
    assert settings.ravelry_timezone == "UTC"


def test_a_migration_that_fails_half_way_leaves_nothing_behind(
    tmp_path, alembic_config
) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'interrupted.db'}")

    def fail_after_the_table_exists(*args) -> None:
        if args[2].startswith("CREATE INDEX"):
            raise RuntimeError("sample interruption")

    event.listen(engine, "before_cursor_execute", fail_after_the_table_exists)
    with engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        with pytest.raises(RuntimeError, match="interruption"):
            command.upgrade(alembic_config, "head")
    event.remove(engine, "before_cursor_execute", fail_after_the_table_exists)

    with engine.connect() as connection:
        assert "handspun_projects" not in inspect(connection).get_table_names()
        connection.rollback()
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")
        assert "handspun_projects" in inspect(connection).get_table_names()
    engine.dispose()

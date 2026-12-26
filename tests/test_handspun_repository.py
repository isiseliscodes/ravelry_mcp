"""Repository tests against a migrated SQLite database; data is invented."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, StatementError

from app.handspun.database import create_session_factory
from app.handspun.errors import HandspunNotFound
from app.handspun.repository import SqlAlchemyHandspunRepository

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
VALUES = {
    "username": "Sample-Account",
    "name": "Sample spin",
    "project_status_id": 1,
    "progress": 0,
    "tools": ["Sample wheel"],
    "skein_names": [],
    "created_at": NOW,
    "updated_at": NOW,
}


@pytest.fixture
def repository(handspun_engine) -> SqlAlchemyHandspunRepository:
    return SqlAlchemyHandspunRepository(create_session_factory(handspun_engine))


def test_add_and_get_keep_every_value(repository) -> None:
    values = {
        **VALUES,
        "started": date(2028, 2, 29),
        "completed": date(2028, 3, 1),
        "notes": "Sample note",
        "grist": 1200.5,
        "wpi": 14,
        "twist_direction": "Z",
        "plies": 2,
        "skein_names": ["One", "Two"],
        "fiber_stash_id": 11,
        "stash_id": 22,
    }

    added = repository.add(values)
    found = repository.get("Sample-Account", added.id)

    assert found == added
    assert {name: getattr(found, name) for name in values} == values


def test_usernames_ignore_case_like_on_ravelry(repository) -> None:
    project = repository.add(VALUES)

    assert repository.get("sample-ACCOUNT", project.id).id == project.id
    assert repository.list("sample-account", page=1, page_size=10).total == 1


def test_projects_of_other_users_are_invisible(repository) -> None:
    project = repository.add(VALUES)

    with pytest.raises(HandspunNotFound):
        repository.get("someone-else", project.id)
    with pytest.raises(HandspunNotFound):
        repository.update("someone-else", project.id, lambda _: {"progress": 50})
    assert repository.list("someone-else", page=1, page_size=10).total == 0


def test_list_pages_from_newest_to_oldest(repository) -> None:
    for number in range(5):
        repository.add({**VALUES, "name": f"Spin {number}"})

    pages = [
        repository.list("Sample-Account", page=n, page_size=2) for n in (1, 2, 3, 4)
    ]

    assert [[p.name for p in page.projects] for page in pages] == [
        ["Spin 4", "Spin 3"],
        ["Spin 2", "Spin 1"],
        ["Spin 0"],
        [],
    ]
    assert {page.total for page in pages} == {5}


def test_update_changes_only_the_given_columns(repository) -> None:
    project = repository.add({**VALUES, "notes": "Keep me"})

    updated = repository.update(
        "Sample-Account", project.id, lambda _: {"progress": 40}
    )

    assert (updated.progress, updated.notes) == (40, "Keep me")
    assert repository.get("Sample-Account", project.id) == updated


@pytest.mark.parametrize(
    "broken",
    [
        {"name": "  "},
        {"project_status_id": 5},
        {"progress": 101},
        {"progress": -1},
        {"started": date(2026, 2, 2), "completed": date(2026, 2, 1)},
        {"grist": 0},
        {"wpi": 0},
        {"plies": -2},
        {"twist_direction": "X"},
        {"fiber_stash_id": 0},
        {"stash_id": 0},
        {"name": None},
    ],
)
def test_the_database_rejects_invalid_rows(repository, broken: dict) -> None:
    with pytest.raises(IntegrityError):
        repository.add({**VALUES, **broken})

    assert repository.list("Sample-Account", page=1, page_size=10).total == 0


def test_timestamps_are_stored_in_utc_across_a_dst_change(
    repository, handspun_engine
) -> None:
    # 01:30 happens twice in New York on 2026-11-01; the offsets tell them apart.
    first = datetime(2026, 11, 1, 1, 30, tzinfo=timezone(timedelta(hours=-4)))
    second = datetime(2026, 11, 1, 1, 30, tzinfo=timezone(timedelta(hours=-5)))

    project = repository.add({**VALUES, "created_at": first, "updated_at": second})
    found = repository.get("Sample-Account", project.id)

    assert found.updated_at - found.created_at == timedelta(hours=1)
    assert found.created_at.tzinfo is UTC
    with handspun_engine.connect() as connection:
        stored = connection.scalar(text("SELECT created_at FROM handspun_projects"))
    assert stored.startswith("2026-11-01 05:30:00")


def test_naive_timestamps_are_rejected(repository) -> None:
    with pytest.raises(StatementError, match="timezone-aware"):
        repository.add({**VALUES, "created_at": datetime(2026, 1, 1)})


def test_listing_uses_the_username_index(handspun_engine) -> None:
    with handspun_engine.connect() as connection:
        plan = connection.execute(
            text(
                "EXPLAIN QUERY PLAN SELECT * FROM handspun_projects "
                "WHERE username = 'x' ORDER BY id DESC LIMIT 20"
            )
        ).all()

    details = " ".join(row.detail for row in plan)
    assert "ix_handspun_projects_username_id" in details
    assert "TEMP B-TREE" not in details


def test_simultaneous_updates_wait_for_each_other(repository) -> None:
    project = repository.add(VALUES)

    def add_one(_: int) -> None:
        repository.update(
            "Sample-Account", project.id, lambda p: {"progress": p.progress + 1}
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(add_one, range(20)))

    assert repository.get("Sample-Account", project.id).progress == 20


def test_an_error_while_deciding_leaves_the_project_unchanged(repository) -> None:
    project = repository.add(VALUES)

    def fail(_) -> dict:
        raise RuntimeError("sample")

    with pytest.raises(RuntimeError):
        repository.update("Sample-Account", project.id, fail)

    assert repository.get("Sample-Account", project.id) == project


def test_ids_too_large_for_the_database_are_not_found(repository) -> None:
    with pytest.raises(HandspunNotFound):
        repository.get("Sample-Account", 2**63)

"""Business rules of handspun projects; all data is invented."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.handspun.database import create_session_factory
from app.handspun.errors import HandspunNotFound, HandspunValidationError
from app.handspun.repository import SqlAlchemyHandspunRepository
from app.handspun.service import HandspunService

USER = "sample-account"
NOON_UTC = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime = NOON_UTC) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def repository(handspun_engine) -> SqlAlchemyHandspunRepository:
    return SqlAlchemyHandspunRepository(create_session_factory(handspun_engine))


@pytest.fixture
def service(repository, clock) -> HandspunService:
    return HandspunService(repository, ZoneInfo("UTC"), clock)


def test_create_needs_only_a_name_and_fills_in_defaults(service) -> None:
    project = service.create_project(USER, {"name": "  Sample spin "})

    assert project.name == "Sample spin"
    assert (project.project_status_id, project.progress) == (1, 0)
    assert (project.tools, project.skein_names) == ([], [])
    assert project.started is project.completed is project.stash_id is None
    assert project.created_at == project.updated_at == NOON_UTC
    assert service.get_project(USER, project.id) == project


def test_projects_do_not_share_default_lists(service) -> None:
    first = service.create_project(USER, {"name": "One"})
    first.tools.append("Changed by mistake")

    assert service.create_project(USER, {"name": "Two"}).tools == []


def test_update_changes_the_given_fields_and_the_timestamp(service, clock) -> None:
    project = service.create_project(USER, {"name": "Spin", "notes": "Keep"})
    clock.now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    updated = service.update_project(USER, project.id, {"progress": 30})

    assert (updated.progress, updated.notes) == (30, "Keep")
    assert updated.created_at == NOON_UTC
    assert updated.updated_at == clock.now


def test_none_clears_optional_fields(service) -> None:
    project = service.create_project(
        USER, {"name": "Spin", "wpi": 12, "tools": ["Wheel"], "notes": "x"}
    )

    updated = service.update_project(
        USER, project.id, {"wpi": None, "tools": None, "notes": None}
    )

    assert (updated.wpi, updated.tools, updated.notes) == (None, [], None)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "  "}, "name"),
        ({"name": "x" * 256}, "name"),
        ({"project_status_id": 5}, "In progress \\(1\\)"),
        ({"project_status_id": True}, "project_status_id"),
        ({"progress": 101}, "progress"),
        ({"progress": -1}, "progress"),
        ({"progress": 1.5}, "progress"),
        ({"progress": None}, "cannot be cleared"),
        ({"twist_direction": "left"}, "S or Z"),
        ({"grist": 0}, "grist"),
        ({"grist": float("nan")}, "grist"),
        ({"wpi": 0}, "wpi"),
        ({"plies": -1}, "plies"),
        ({"fiber_stash_id": 0}, "fiber_stash_id"),
        ({"stash_id": -4}, "stash_id"),
        ({"tools": ["Wheel", " "]}, "tools"),
        ({"started": date(2026, 2, 2), "completed": date(2026, 2, 1)}, "started"),
        ({"tools": "Wheel"}, "list of texts"),
        ({"skein_names": [1]}, "list of texts"),
        ({"tools": ["\ud800"]}, "list of texts"),
        ({"name": 5}, "name must be text"),
        ({"notes": "\ud800"}, "notes must be text"),
        ({"notes": 5}, "notes must be text"),
        ({"started": "2026-01-02"}, "started must be a date"),
        ({"completed": NOON_UTC}, "completed must be a date"),
        ({"stash_id": 2**63}, "stash_id"),
        ({"grist": 10**400}, "grist"),
        ({"grist": "1200"}, "grist"),
        ({"ravelry_id": 0}, "ravelry_id"),
        ({"synchronized": None}, "synchronized"),
        ({"synchronized": 1}, "synchronized"),
        ({"id": 5}, "Unknown field"),
        ({"username": "someone-else"}, "Unknown field"),
    ],
)
def test_invalid_values_are_rejected_on_create_and_update(
    service, changes, message
) -> None:
    project = service.create_project(USER, {"name": "Spin"})

    with pytest.raises(HandspunValidationError, match=message):
        service.create_project(USER, {"name": "Other", **changes})
    with pytest.raises(HandspunValidationError, match=message):
        service.update_project(USER, project.id, changes)

    assert service.list_projects(USER).projects == [project]


def test_any_change_to_the_data_removes_the_synchronized_mark(service) -> None:
    project = service.create_project(USER, {"name": "Spin", "notes": "Same"})
    marked = service.update_project(USER, project.id, {"synchronized": True})
    repeated = service.update_project(USER, project.id, {"notes": "Same"})
    changed = service.update_project(USER, project.id, {"notes": "New"})

    assert project.synchronized is False
    assert marked.synchronized is repeated.synchronized is True
    assert changed.synchronized is False


def test_the_mark_survives_the_first_ravelry_id_but_not_another_one(service) -> None:
    project = service.create_project(USER, {"name": "Spin"})

    def update(**changes) -> tuple[int | None, bool]:
        updated = service.update_project(USER, project.id, changes)
        return updated.ravelry_id, updated.synchronized

    update(synchronized=True)
    assert update(ravelry_id=77) == (77, True)
    assert update(ravelry_id=77) == (77, True)
    assert update(ravelry_id=78) == (78, False)
    assert update(ravelry_id=79, synchronized=True) == (79, True)
    assert update(ravelry_id=None) == (None, False)


def test_the_synchronized_mark_can_be_removed_by_hand(service) -> None:
    project = service.create_project(USER, {"name": "Spin"})
    service.update_project(USER, project.id, {"synchronized": True})

    updated = service.update_project(USER, project.id, {"synchronized": False})

    assert updated.synchronized is False


def test_a_project_cannot_be_synchronized_when_created_or_changed(service) -> None:
    project = service.create_project(USER, {"name": "Spin"})

    with pytest.raises(HandspunValidationError, match="new project"):
        service.create_project(USER, {"name": "Other", "synchronized": True})
    with pytest.raises(HandspunValidationError, match="without changing"):
        service.update_project(USER, project.id, {"progress": 5, "synchronized": True})

    assert service.list_projects(USER).projects == [project]


def test_create_requires_a_name(service) -> None:
    with pytest.raises(HandspunValidationError, match="name is required"):
        service.create_project(USER, {"progress": 5})


def test_update_requires_a_change(service) -> None:
    with pytest.raises(HandspunValidationError, match="at least one field"):
        service.update_project(USER, 1, {})


def test_update_checks_dates_against_the_stored_ones(service) -> None:
    project = service.create_project(
        USER, {"name": "Spin", "started": date(2026, 12, 10)}
    )

    with pytest.raises(HandspunValidationError, match="must not be after"):
        service.update_project(USER, project.id, {"completed": date(2026, 12, 1)})


def test_unknown_projects_are_not_found(service) -> None:
    with pytest.raises(HandspunNotFound):
        service.get_project(USER, 99)
    with pytest.raises(HandspunNotFound):
        service.update_project(USER, 99, {"progress": 1})


@pytest.mark.parametrize(
    "paging", [{"page": 0}, {"page_size": 0}, {"page_size": 101}, {"page": 2**63}]
)
def test_invalid_paging_is_rejected(service, paging) -> None:
    with pytest.raises(HandspunValidationError, match="page"):
        service.list_projects(USER, **paging)


def test_finishing_fills_in_today(service) -> None:
    created = service.create_project(USER, {"name": "Done", "project_status_id": 2})
    project = service.create_project(USER, {"name": "Later"})
    updated = service.update_project(USER, project.id, {"project_status_id": 2})

    assert created.completed == updated.completed == date(2026, 12, 15)


def test_finishing_keeps_a_given_stored_or_cleared_date(service) -> None:
    given = service.create_project(
        USER,
        {"name": "A", "project_status_id": 2, "completed": date(2026, 11, 2)},
    )
    stored = service.create_project(USER, {"name": "B", "completed": date(2026, 11, 3)})
    stored = service.update_project(USER, stored.id, {"project_status_id": 2})
    cleared = service.update_project(
        USER, given.id, {"project_status_id": 2, "completed": None}
    )

    assert given.completed == date(2026, 11, 2)
    assert stored.completed == date(2026, 11, 3)
    assert cleared.completed is None


def test_a_finished_project_without_a_date_stays_that_way(service) -> None:
    project = service.create_project(
        USER, {"name": "Old spin", "project_status_id": 2, "completed": None}
    )
    updated = service.update_project(
        USER, project.id, {"project_status_id": 2, "notes": "washed"}
    )

    assert project.completed is updated.completed is None


@pytest.mark.parametrize(
    ("timezone", "utc_instant", "expected"),
    [
        # The same instant falls on different local days.
        (
            "Pacific/Auckland",
            datetime(2026, 12, 15, 23, 30, tzinfo=UTC),
            date(2026, 12, 16),
        ),
        (
            "America/Argentina/Buenos_Aires",
            datetime(2026, 12, 16, 1, 30, tzinfo=UTC),
            date(2026, 12, 15),
        ),
        # Leap day.
        (
            "America/Argentina/Buenos_Aires",
            datetime(2028, 3, 1, 2, 30, tzinfo=UTC),
            date(2028, 2, 29),
        ),
        # New York midnight is 04:00 UTC in summer time and 05:00 UTC in winter.
        (
            "America/New_York",
            datetime(2026, 3, 9, 3, 59, tzinfo=UTC),
            date(2026, 3, 8),
        ),
        (
            "America/New_York",
            datetime(2026, 11, 2, 4, 59, tzinfo=UTC),
            date(2026, 11, 1),
        ),
        (
            "America/New_York",
            datetime(2026, 11, 2, 5, 0, tzinfo=UTC),
            date(2026, 11, 2),
        ),
    ],
)
def test_today_is_the_local_day(repository, timezone, utc_instant, expected) -> None:
    service = HandspunService(repository, ZoneInfo(timezone), lambda: utc_instant)

    project = service.create_project(USER, {"name": "Done", "project_status_id": 2})

    assert project.completed == expected

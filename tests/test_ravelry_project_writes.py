"""Project write service tests; all API responses are invented fixtures."""

import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryValidationError,
)
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.project_writes import RavelryProjectWriteService
from app.ravelry.projects import RavelryProjectsService

CRAFTS = {
    "crafts": [
        {"id": 1, "name": "Crochet", "permalink": "crochet"},
        {"id": 2, "name": "Knitting", "permalink": "knitting"},
    ]
}
STATUSES = {
    "project_statuses": [
        {"id": 1, "name": "In progress", "permalink": "in-progress"},
        {"id": 2, "name": "Finished", "permalink": "finished"},
        {"id": 3, "name": "Hibernating", "permalink": "hibernating"},
    ]
}
NOON_UTC = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


class FakeRavelryClient:
    """Records writes and echoes the saved project like Ravelry does."""

    def __init__(self, existing: dict | None = None) -> None:
        self.projects = {123: {"id": 123, "user": {"username": "Sample-Account"}}}
        if existing:
            self.projects[123].update(existing)
        self.writes: list[tuple[str, dict]] = []
        self.get_paths: list[str] = []
        self.override: dict | None = None
        self.response: object = None

    def get(self, path, *, params=None):
        self.get_paths.append(path)
        if path.startswith("/patterns/"):
            if path != "/patterns/55.json":
                raise RavelryNotFound("missing", status_code=404)
            return {"pattern": {"id": 55, "name": "Sample cowl"}}
        project_id = int(path.rsplit("/", 1)[1].removesuffix(".json"))
        if project_id not in self.projects:
            raise RavelryNotFound("missing", status_code=404)
        return {"project": self.projects[project_id]}

    def post(self, path, *, data=None):
        if path == "/projects/crafts.json":
            return CRAFTS
        if path == "/projects/project_statuses.json":
            return STATUSES
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        if self.response is not None:
            return self.response
        return {"project": {"id": 123, **payload, **(self.override or {})}}

    def get_current_user(self):
        return {"user": {"username": "sample-account"}}

    def iter_pages(self, *args, **kwargs):
        raise NotImplementedError


def make_service(
    client: FakeRavelryClient,
    *,
    timezone: str = "UTC",
    now: datetime = NOON_UTC,
    username: str = "Sample-Account",
) -> RavelryProjectWriteService:
    return RavelryProjectWriteService(
        client,
        RavelryProjectsService(client, username),
        RavelryPatternsService(client),
        username,
        ZoneInfo(timezone),
        lambda: now,
    )


def only_write(client: FakeRavelryClient) -> tuple[str, dict]:
    assert len(client.writes) == 1
    return client.writes[0]


# --- create_project ---------------------------------------------------------


def test_create_defaults_to_knitting_and_posts_a_json_data_field() -> None:
    client = FakeRavelryClient()

    project = make_service(client).create_project(name="  Sample hat ")

    path, payload = only_write(client)
    assert path == "/projects/Sample-Account/create.json"
    assert payload == {"name": "Sample hat", "craft_id": 2}
    assert project["id"] == 123


def test_create_accepts_names_and_ids_for_craft_and_status() -> None:
    client = FakeRavelryClient()
    service = make_service(client)

    service.create_project(name="One", craft="crochet", status="In progress")
    service.create_project(name="Two", craft=2, status=3)

    assert client.writes[0][1] == {"name": "One", "craft_id": 1, "project_status_id": 1}
    assert client.writes[1][1] == {"name": "Two", "craft_id": 2, "project_status_id": 3}


def test_create_sends_progress_zero_instead_of_dropping_it() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(name="Restart", progress=0, notes="")

    assert only_write(client)[1]["progress"] == 0
    assert only_write(client)[1]["notes"] == ""


def test_create_sends_dates_in_ravelry_format() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(
        name="Dated", started="2028-02-29", completed="2028-03-01"
    )

    payload = only_write(client)[1]
    assert (payload["started"], payload["completed"]) == ("2028/02/29", "2028/03/01")


@pytest.mark.parametrize(
    "arguments",
    [
        {"name": " "},
        {"name": "x", "craft": "Spinning"},
        {"name": "x", "craft": 99},
        {"name": "x", "status": "Done"},
        {"name": "x", "status": 99},
        {"name": "x", "progress": 150},
        {"name": "x", "progress": -1},
        {"name": "x", "started": "2026-02-30"},
        {"name": "x", "started": "2026-12-10", "completed": "2026-12-01"},
    ],
)
def test_create_rejects_invalid_input_without_writing(arguments) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError):
        make_service(client).create_project(**arguments)

    assert client.writes == []


def test_create_finished_without_completed_date_uses_today() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(name="Done", status="Finished")

    assert only_write(client)[1]["completed"] == "2026/12/15"


def test_create_finished_keeps_an_explicit_completed_date() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(
        name="Done", status="Finished", completed="2026-11-02"
    )

    assert only_write(client)[1]["completed"] == "2026/11/02"


def test_create_finished_today_before_started_is_rejected() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="must not be after"):
        make_service(client).create_project(
            name="Done", status="Finished", started="2027-01-01"
        )

    assert client.writes == []


def test_create_not_finished_gets_no_completed_date() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(name="Going", status="In progress")

    assert "completed" not in only_write(client)[1]


def test_create_url_encodes_the_username() -> None:
    client = FakeRavelryClient()

    make_service(client, username="a/b").create_project(name="x")

    assert only_write(client)[0] == "/projects/a%2Fb/create.json"


# --- update_project ---------------------------------------------------------


def test_update_sends_only_the_given_fields() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(123, progress=40, status="In progress")

    path, payload = only_write(client)
    assert path == "/projects/Sample-Account/123.json"
    assert payload == {"progress": 40, "project_status_id": 1}


def test_update_checks_ownership_before_writing() -> None:
    client = FakeRavelryClient()
    client.projects[123]["user"] = {"username": "someone-else"}

    with pytest.raises(RavelryNotFound):
        make_service(client).update_project(123, progress=10)

    assert client.writes == []


def test_update_unknown_project_is_not_found_without_writing() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryNotFound):
        make_service(client).update_project(999, progress=10)

    assert client.writes == []


def test_update_with_nothing_to_change_is_rejected() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="at least one field"):
        make_service(client).update_project(123)

    assert client.writes == [] and client.get_paths == []


def test_update_validates_input_before_any_request() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError):
        make_service(client).update_project(123, progress=101)

    assert client.get_paths == []


def test_update_can_restart_progress_at_zero() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(123, progress=0)

    assert only_write(client)[1] == {"progress": 0}


def test_update_clears_dates_and_notes_with_empty_strings() -> None:
    client = FakeRavelryClient({"started": "2026/12/01", "completed": "2026/12/05"})

    make_service(client).update_project(
        123, clear_fields=["started", "completed", "notes"]
    )

    assert only_write(client)[1] == {"started": "", "completed": "", "notes": ""}


@pytest.mark.parametrize("field", ["status", "craft", "name", "progress"])
def test_update_cannot_clear_other_fields(field: str) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="Cannot clear"):
        make_service(client).update_project(123, clear_fields=[field])


def test_update_cannot_set_and_clear_the_same_field() -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="both set and clear started"):
        make_service(client).update_project(
            123, started="2026-12-01", clear_fields=["started"]
        )

    assert client.writes == []


def test_update_checks_date_order_against_the_existing_project() -> None:
    client = FakeRavelryClient({"started": "2026/12/10"})

    with pytest.raises(RavelryValidationError, match="must not be after"):
        make_service(client).update_project(123, completed="2026-12-01")

    assert client.writes == []


def test_update_allows_an_earlier_completion_once_started_is_cleared() -> None:
    client = FakeRavelryClient({"started": "2026/12/10"})

    make_service(client).update_project(
        123, completed="2026-12-01", clear_fields=["started"]
    )

    assert only_write(client)[1] == {"completed": "2026/12/01", "started": ""}


def test_update_unrelated_field_when_stored_dates_are_out_of_order() -> None:
    client = FakeRavelryClient({"started": "2026/12/10", "completed": "2026/12/01"})

    make_service(client).update_project(123, notes="Sample note")

    assert only_write(client)[1] == {"notes": "Sample note"}


def test_update_to_finished_fills_in_today_when_no_completion_date_exists() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(123, status="Finished")

    assert only_write(client)[1] == {
        "project_status_id": 2,
        "completed": "2026/12/15",
    }


def test_update_to_finished_keeps_an_existing_completion_date() -> None:
    client = FakeRavelryClient({"completed": "2026/11/02"})

    make_service(client).update_project(123, status="Finished")

    assert only_write(client)[1] == {"project_status_id": 2}


def test_update_to_finished_does_not_refill_a_cleared_completion_date() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(
        123, status="Finished", clear_fields=["completed"]
    )

    assert only_write(client)[1] == {"project_status_id": 2, "completed": ""}


def test_update_to_another_status_does_not_add_a_completion_date() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(123, status="Hibernating")

    assert only_write(client)[1] == {"project_status_id": 3}


# --- linked pattern -----------------------------------------------------------


def test_create_links_a_pattern() -> None:
    client = FakeRavelryClient()

    make_service(client).create_project(name="Cowl", pattern_id=55)

    assert only_write(client)[1] == {"name": "Cowl", "craft_id": 2, "pattern_id": 55}


def test_update_can_change_only_the_pattern() -> None:
    client = FakeRavelryClient()

    make_service(client).update_project(123, pattern_id=55)

    assert only_write(client)[1] == {"pattern_id": 55}


@pytest.mark.parametrize("pattern_id", [99, 0, -1, True, "55"])
def test_an_invalid_pattern_is_rejected_without_writing(pattern_id) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match="pattern"):
        make_service(client).create_project(name="Cowl", pattern_id=pattern_id)
    with pytest.raises(RavelryValidationError, match="pattern"):
        make_service(client).update_project(123, pattern_id=pattern_id)

    assert client.writes == []


def test_a_pattern_ravelry_did_not_save_is_reported() -> None:
    client = FakeRavelryClient()
    client.override = {"pattern_id": ""}

    with pytest.raises(RavelrySavedDifferently, match="pattern_id"):
        make_service(client).update_project(123, pattern_id=55)


# --- "today" in the configured timezone --------------------------------------


@pytest.mark.parametrize(
    ("timezone", "utc_instant", "expected"),
    [
        # Same instant, different local days.
        ("UTC", datetime(2026, 12, 15, 23, 30, tzinfo=UTC), "2026/12/15"),
        (
            "Pacific/Auckland",
            datetime(2026, 12, 15, 23, 30, tzinfo=UTC),
            "2026/12/16",
        ),
        (
            "America/Argentina/Buenos_Aires",
            datetime(2026, 12, 16, 1, 30, tzinfo=UTC),
            "2026/12/15",
        ),
        # Leap day seen from both sides of the date line.
        (
            "America/Argentina/Buenos_Aires",
            datetime(2028, 3, 1, 2, 30, tzinfo=UTC),
            "2028/02/29",
        ),
        ("Pacific/Auckland", datetime(2028, 2, 29, 12, 0, tzinfo=UTC), "2028/03/01"),
        # Last second of a 365-day year versus the first of the next.
        ("UTC", datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC), "2026/12/31"),
        ("UTC", datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC), "2027/01/01"),
        # US daylight saving: clocks jump forward at 07:00 UTC on 2026-03-08.
        (
            "America/New_York",
            datetime(2026, 3, 8, 6, 59, tzinfo=UTC),
            "2026/03/08",
        ),
        (
            "America/New_York",
            datetime(2026, 3, 8, 7, 0, tzinfo=UTC),
            "2026/03/08",
        ),
        (
            "America/New_York",
            datetime(2026, 3, 9, 3, 59, tzinfo=UTC),
            "2026/03/08",
        ),
        # US daylight saving ends at 06:00 UTC on 2026-11-01 (01:30 happens twice).
        (
            "America/New_York",
            datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
            "2026/11/01",
        ),
        (
            "America/New_York",
            datetime(2026, 11, 1, 6, 30, tzinfo=UTC),
            "2026/11/01",
        ),
        (
            "America/New_York",
            datetime(2026, 11, 2, 4, 59, tzinfo=UTC),
            "2026/11/01",
        ),
        (
            "America/New_York",
            datetime(2026, 11, 2, 5, 0, tzinfo=UTC),
            "2026/11/02",
        ),
    ],
)
def test_finishing_uses_the_local_day_in_the_configured_timezone(
    timezone: str, utc_instant: datetime, expected: str
) -> None:
    client = FakeRavelryClient()

    make_service(client, timezone=timezone, now=utc_instant).create_project(
        name="Done", status="Finished"
    )

    assert only_write(client)[1]["completed"] == expected


# --- what Ravelry returns -----------------------------------------------------


def test_a_write_is_rejected_when_ravelry_stores_different_values() -> None:
    client = FakeRavelryClient()
    client.override = {"progress": 127}

    with pytest.raises(RavelrySavedDifferently, match="project 123 .*progress"):
        make_service(client).update_project(123, progress=100)


def test_a_write_is_rejected_when_ravelry_blanks_the_status() -> None:
    client = FakeRavelryClient()
    client.override = {"project_status_id": ""}

    with pytest.raises(RavelrySavedDifferently, match="project_status_id"):
        make_service(client).update_project(123, status="Finished")


@pytest.mark.parametrize("response", [{}, {"project": []}, [], "text"])
def test_a_write_response_without_a_project_is_rejected(response) -> None:
    client = FakeRavelryClient()
    client.response = response

    with pytest.raises(RavelryResponseError, match="no project object"):
        make_service(client).update_project(123, progress=5)

"""Queue service tests; all responses are invented fixtures."""

import pytest

from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryValidationError,
)
from app.ravelry.patterns import RavelryPatternsService
from app.ravelry.queue import RavelryQueueService
from app.ravelry.queue_writes import QueueDetails, RavelryQueueWriteService
from tests.queue_fake import BASE, FakeQueueClient


def make_writer(client) -> RavelryQueueWriteService:
    return RavelryQueueWriteService(
        client,
        RavelryQueueService(client, "sample-account"),
        RavelryPatternsService(client),
        "sample-account",
    )


class CannedClient:
    def __init__(self, response) -> None:
        self.response = response
        self.get_calls: list[tuple[str, dict | None]] = []

    def get(self, path, *, params=None):
        self.get_calls.append((path, params))
        return self.response


def test_list_requests_one_page_and_reports_totals() -> None:
    client = CannedClient(
        {
            "queued_projects": [{"id": 9, "pattern_id": 42}],
            "paginator": {"results": 41, "page_count": 5},
        }
    )

    page = RavelryQueueService(client, "Sample/Account").list_queue(page=2, page_size=9)

    assert page.entries == [{"id": 9, "pattern_id": 42}]
    assert (page.total, page.page_count) == (41, 5)
    assert client.get_calls == [
        ("/people/Sample%2FAccount/queue/list.json", {"page": 2, "page_size": 9})
    ]


@pytest.mark.parametrize("response", [None, {}, {"queued_project": {"id": 8}}])
def test_an_unexpected_detail_is_rejected(response) -> None:
    with pytest.raises(RavelryResponseError):
        RavelryQueueService(CannedClient(response), "sample").get_entry(9)


@pytest.mark.parametrize(
    ("position", "order", "saved_position"),
    [
        (None, [101, 102, 103, 900], 4),
        (1, [900, 101, 102, 103], 1),
        (4, [101, 102, 103, 900], 4),
    ],
)
def test_add_puts_the_pattern_at_the_position(position, order, saved_position) -> None:
    client = FakeQueueClient()

    entry = make_writer(client).add(42, position=position)

    assert client.order() == order
    assert entry["pattern_id"] == 42
    assert entry["position_in_queue"] == saved_position


def test_add_saves_the_details() -> None:
    client = FakeQueueClient()

    entry = make_writer(client).add(
        42,
        details=QueueDetails("Use blue", "Sample friend", "2028-02-29", "2028/03/01"),
    )

    assert client.writes == [
        (
            f"{BASE}/create.json",
            {
                "notes": "Use blue",
                "make_for": "Sample friend",
                "start_on": "2028-02-29",
                "finish_by": "2028-03-01",
                "pattern_id": 42,
            },
        )
    ]
    assert entry["finish_by"] == "2028/03/01"


def test_add_rejects_a_pattern_already_in_the_queue() -> None:
    client = FakeQueueClient()

    with pytest.raises(RavelryValidationError, match="position 2, as entry 102"):
        make_writer(client).add(2)

    assert client.writes == []


@pytest.mark.parametrize(
    ("position", "order"),
    [
        (1, [103, 101, 102, 104]),
        (2, [101, 103, 102, 104]),
        (4, [101, 102, 104, 103]),
        (None, [101, 102, 104, 103]),
    ],
)
def test_move_changes_only_the_order(position, order) -> None:
    client = FakeQueueClient(size=4)

    entry = make_writer(client).move(103, position)

    assert client.order() == order
    assert entry["position_in_queue"] == order.index(103) + 1
    assert client.writes == [
        (f"{BASE}/103/reposition.json", {"insert_at": order.index(103) + 1})
    ]


def test_move_writes_nothing_when_the_entry_is_already_there() -> None:
    client = FakeQueueClient()

    entry = make_writer(client).move(103)

    assert entry["position_in_queue"] == 3
    assert client.writes == []


def test_move_reports_a_position_that_ravelry_did_not_apply() -> None:
    client = FakeQueueClient()
    client.post = lambda path, *, data=None: {}

    with pytest.raises(RavelrySavedDifferently, match="position"):
        make_writer(client).move(101, 2)


def test_update_changes_and_clears_details() -> None:
    client = FakeQueueClient()
    client.entries[0].update(notes="old", make_for="Sample friend")

    entry = make_writer(client).update(101, QueueDetails(notes="new"), ["make_for"])

    assert (entry["notes"], entry["make_for"]) == ("new", "")
    assert client.writes == [
        (f"{BASE}/101/update.json", {"notes": "new", "make_for": ""})
    ]


def test_update_accepts_harmless_text_changes_by_ravelry() -> None:
    class CrlfClient(FakeQueueClient):
        def get(self, path, *, params=None):
            payload = super().get(path, params=params)
            if "queued_project" in payload:
                payload["queued_project"]["notes"] = "one\r\ntwo"
            return payload

    client = CrlfClient()

    entry = make_writer(client).update(101, QueueDetails(notes="one\ntwo\n"))

    assert entry["notes"] == "one\r\ntwo"


def test_update_checks_new_dates_against_the_saved_ones() -> None:
    client = FakeQueueClient()
    client.entries[0]["finish_by"] = "2026/12/01"
    writer = make_writer(client)

    with pytest.raises(RavelryValidationError, match="must not be after"):
        writer.update(101, QueueDetails(start_on="2026-12-02"))
    assert client.writes == []

    writer.update(101, QueueDetails(start_on="2026-12-02"), ["finish_by"])
    assert client.entries[0]["start_on"] == "2026/12/02 00:00:00 -0500"


@pytest.mark.parametrize(
    ("error", "action"),
    [
        (RavelryValidationError, lambda w: w.add(404)),
        (RavelryValidationError, lambda w: w.add(42, position=0)),
        (RavelryValidationError, lambda w: w.add(42, position=5)),
        (
            RavelryValidationError,
            lambda w: w.add(42, details=QueueDetails(make_for="x" * 129)),
        ),
        (
            RavelryValidationError,
            lambda w: w.add(42, details=QueueDetails(finish_by="2027-02-29")),
        ),
        (RavelryValidationError, lambda w: w.move(101, 4)),
        (RavelryValidationError, lambda w: w.move(101, True)),
        (RavelryNotFound, lambda w: w.move(555)),
        (RavelryNotFound, lambda w: w.update(555, QueueDetails(notes="x"))),
        (RavelryValidationError, lambda w: w.update(101, QueueDetails())),
        (
            RavelryValidationError,
            lambda w: w.update(101, QueueDetails(notes="x"), ["notes"]),
        ),
        (
            RavelryValidationError,
            lambda w: w.update(101, QueueDetails(), ["pattern_id"]),
        ),
    ],
)
def test_bad_input_writes_nothing(error, action) -> None:
    client = FakeQueueClient()

    with pytest.raises(error):
        action(make_writer(client))

    assert client.writes == []

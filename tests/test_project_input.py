"""Tests for project write input validation; all data is invented."""

from datetime import date

import pytest

from app.ravelry.errors import RavelryValidationError
from app.ravelry.project_input import (
    find_reference_id,
    format_project_date,
    parse_project_date,
    parse_stored_date,
    resolve_reference_id,
    validate_clear_fields,
    validate_date_order,
    validate_name,
    validate_progress,
)

CRAFTS = [
    {"id": 1, "name": "Crochet", "permalink": "crochet"},
    {"id": 2, "name": "Knitting", "permalink": "knitting"},
    {"id": 7, "name": "Loom Knitting", "permalink": "loom-knitting"},
]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2, 2),
        ("2", 2),
        (" 7 ", 7),
        ("Knitting", 2),
        ("knitting", 2),
        ("  KNITTING  ", 2),
        ("Loom Knitting", 7),
        ("loom-knitting", 7),
    ],
)
def test_resolve_reference_accepts_ids_names_and_permalinks(value, expected) -> None:
    assert resolve_reference_id(value, CRAFTS, "craft") == expected


@pytest.mark.parametrize("value", [99, "99", "Spinning", "", True, 2.0, None])
def test_resolve_reference_rejects_unknown_values(value) -> None:
    with pytest.raises(RavelryValidationError, match="Unknown craft"):
        resolve_reference_id(value, CRAFTS, "craft")


def test_unknown_reference_error_lists_valid_options() -> None:
    with pytest.raises(RavelryValidationError, match=r"Crochet \(1\).*Knitting \(2\)"):
        resolve_reference_id("Spinning", CRAFTS, "craft")


def test_find_reference_id_returns_none_when_missing() -> None:
    assert find_reference_id("Spinning", CRAFTS) is None
    assert find_reference_id("crochet", CRAFTS) == 1


@pytest.mark.parametrize("value", [0, 1, 50, 100])
def test_progress_accepts_whole_percentages(value: int) -> None:
    assert validate_progress(value) == value


@pytest.mark.parametrize("value", [-1, 101, 150, True, 1.5, "10"])
def test_progress_rejects_everything_else(value) -> None:
    with pytest.raises(RavelryValidationError, match="Progress"):
        validate_progress(value)


@pytest.mark.parametrize("value", ["", "   "])
def test_name_must_not_be_blank(value: str) -> None:
    with pytest.raises(RavelryValidationError, match="name"):
        validate_name(value)


def test_name_is_trimmed() -> None:
    assert validate_name("  Sample hat ") == "Sample hat"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-01", date(2026, 12, 1)),
        ("2026/12/01", date(2026, 12, 1)),
        (" 2026-12-01 ", date(2026, 12, 1)),
        ("2028-02-29", date(2028, 2, 29)),
        ("2000-02-29", date(2000, 2, 29)),
        ("1900-01-01", date(1900, 1, 1)),
        ("2100-12-31", date(2100, 12, 31)),
    ],
)
def test_parse_date_accepts_real_dates_including_leap_days(text, expected) -> None:
    assert parse_project_date(text, "started") == expected


@pytest.mark.parametrize(
    "text",
    [
        "2027-02-29",  # not a leap year
        "2100-02-29",  # divisible by 100, not by 400
        "2026-02-30",  # Ravelry would silently store the 28th
        "2026-04-31",
        "2026-13-01",
        "2026-00-10",
        "1899-12-31",
        "2101-01-01",
        "12/01/2026",
        "2026-1-1",
        "tomorrow",
        "",
    ],
)
def test_parse_date_rejects_impossible_or_unrecognised_dates(text: str) -> None:
    with pytest.raises(RavelryValidationError, match="started"):
        parse_project_date(text, "started")


def test_dates_are_formatted_like_ravelry_returns_them() -> None:
    assert format_project_date(date(2028, 2, 9)) == "2028/02/09"


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("2026/12/01", date(2026, 12, 1)),
        ("", None),
        (None, None),
        ("2026/02/30", None),
        ("garbage", None),
        (20261201, None),
    ],
)
def test_parse_stored_date_never_raises(stored, expected) -> None:
    assert parse_stored_date(stored) == expected


def test_clear_fields_accepts_dates_and_notes() -> None:
    assert validate_clear_fields(["started", "notes", "started"]) == {
        "started",
        "notes",
    }


@pytest.mark.parametrize("field", ["status", "craft", "name", "progress", "bogus"])
def test_clear_fields_rejects_other_fields(field: str) -> None:
    with pytest.raises(RavelryValidationError, match=f"Cannot clear {field}"):
        validate_clear_fields([field])


def test_date_order_allows_same_day_and_missing_dates() -> None:
    validate_date_order(date(2026, 1, 1), date(2026, 1, 1))
    validate_date_order(None, date(2026, 1, 1))
    validate_date_order(date(2026, 1, 1), None)
    validate_date_order(None, None)


def test_date_order_rejects_finishing_before_starting() -> None:
    with pytest.raises(RavelryValidationError, match="must not be after"):
        validate_date_order(date(2026, 12, 10), date(2026, 12, 1))

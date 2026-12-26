"""Import of existing handspun projects from a CSV file filled in by hand."""

import csv
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from itertools import zip_longest
from pathlib import Path
from typing import Any

from app.handspun.constants import (
    FINISHED_STATUS_ID,
    IMPORT_COLUMNS,
    IMPORT_LIST_SEPARATOR,
    MAX_PROGRESS,
    STATUS_ENTRIES,
)
from app.handspun.errors import HandspunValidationError
from app.handspun.service import HandspunService
from app.ravelry.errors import RavelryNotFound, RavelryValidationError
from app.ravelry.project_input import parse_project_date, resolve_reference_id

LinkCheck = Callable[[int], object]
_PROJECT_URL = re.compile(
    r"(?:https?://)?(?:www\.)?ravelry\.com/people/[^/]+/handspun/([^/?#\s]+)\S*", re.I
)
_PERMALINK = re.compile(r"[^/?#:\s]{1,255}")


@dataclass
class ImportRow:
    """One project of the file, with everything that is wrong with it."""

    number: int
    permalink: str = ""
    changes: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ImportResult:
    """What an import did, or would do in a dry run."""

    new: list[ImportRow]
    skipped: list[ImportRow]
    errors: list[str]


class HandspunImporter:
    """Import a whole file or, if any row is invalid, nothing at all.

    Projects are recognized by their permalink on ravelry.com, so importing the
    same file again adds only the missing ones and never changes the others.
    """

    def __init__(
        self, service: HandspunService, link_checks: Mapping[str, LinkCheck]
    ) -> None:
        self._service = service
        self._link_checks = link_checks

    def run(self, username: str, path: Path, *, dry_run: bool = False) -> ImportResult:
        """Check every row, then save the new projects in one transaction."""
        rows = read_rows(path)
        known = self._service.list_permalinks(username)
        new = [row for row in rows if row.permalink not in known]
        skipped = [row for row in rows if row.permalink in known]
        for row in new:
            self._check(row)
        errors = [
            f"Row {row.number}: {message}" for row in rows for message in row.errors
        ]
        if not errors and not dry_run:
            self._service.import_projects(
                username, {row.permalink: row.changes for row in new}
            )
        return ImportResult(new, skipped, errors)

    def _check(self, row: ImportRow) -> None:
        if row.errors:  # the remaining checks need values that could be read
            return
        try:
            self._service.check_new_project(row.changes)
        except HandspunValidationError as exc:
            row.errors.append(str(exc))
            return
        for column, check in self._link_checks.items():
            linked_id = row.changes[column]
            if linked_id is None:
                continue
            try:
                check(linked_id)
            except RavelryNotFound:
                row.errors.append(f"{column} {linked_id} does not exist on Ravelry.")


def read_rows(path: Path) -> list[ImportRow]:
    """Read the projects of a CSV file. Row 1 is the header, as in a spreadsheet."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            # Spreadsheets in some languages separate columns with semicolons.
            delimiter = ";" if ";" in file.readline() else ","
            file.seek(0)
            records = list(csv.reader(file, delimiter=delimiter, strict=True))
    except OSError as exc:
        raise HandspunValidationError(f"Cannot read {path}: {exc.strerror}.") from exc
    except UnicodeDecodeError as exc:
        raise HandspunValidationError(f"Save {path} as CSV in UTF-8.") from exc
    except csv.Error as exc:
        raise HandspunValidationError(f"{path} is not a valid CSV file: {exc}") from exc

    header = [name.strip().casefold() for name in records[0]] if records else []
    _check_header(header)
    rows: list[ImportRow] = []
    first_uses: dict[str, int] = {}
    for number, cells in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in cells):
            continue
        row = _read_row(number, header, cells)
        if row.permalink:
            first = first_uses.setdefault(row.permalink, number)
            if first != number:
                row.errors.append(f"permalink is the same as in row {first}.")
        rows.append(row)
    if not rows:
        raise HandspunValidationError(f"{path} has no projects.")
    return rows


def _check_header(header: list[str]) -> None:
    problems = [
        f"{label}: {', '.join(names)}."
        for label, columns in (
            ("Missing column(s)", set(IMPORT_COLUMNS) - set(header)),
            ("Unknown column(s)", set(header) - set(IMPORT_COLUMNS)),
            ("Repeated column(s)", {c for c in header if header.count(c) > 1}),
        )
        if (names := sorted(name or "(blank)" for name in columns))
    ]
    if problems:
        raise HandspunValidationError(" ".join(problems))


def _read_row(number: int, header: list[str], cells: list[str]) -> ImportRow:
    row = ImportRow(number)
    if any(cell.strip() for cell in cells[len(header) :]):
        row.errors.append(f"has {len(cells)} columns instead of {len(header)}.")
        return row
    # Spreadsheets may leave out blank cells at the end of a row.
    for column, cell in zip_longest(header, cells[: len(header)], fillvalue=""):
        text = cell.strip()
        try:
            value = _PARSERS[column](text, column) if text else None
        except (RavelryValidationError, HandspunValidationError) as exc:
            row.errors.append(str(exc))
            continue
        if column == "permalink":
            row.permalink = value or ""
        elif column == "status":
            if value is not None:
                row.changes["project_status_id"] = value
        else:
            row.changes[column] = value
    if not row.permalink and not any("permalink" in error for error in row.errors):
        row.errors.append("permalink is required.")
    if row.changes.get("progress", 0) is None:
        finished = row.changes.get("project_status_id") == FINISHED_STATUS_ID
        row.changes["progress"] = MAX_PROGRESS if finished else 0
    return row


def _parse_permalink(text: str, column: str) -> str:
    """Accept the project's address on ravelry.com or only its last part."""
    url = _PROJECT_URL.fullmatch(text)
    permalink = url.group(1) if url else text
    if not _PERMALINK.fullmatch(permalink):
        raise HandspunValidationError(
            f"{column} {text!r} is not the address of a handspun project."
        )
    return permalink.casefold()


def _parse_text(text: str, _: str) -> str:
    return text


def _parse_twist(text: str, _: str) -> str:
    return text.upper()


def _parse_status(text: str, column: str) -> int:
    return resolve_reference_id(text, STATUS_ENTRIES, column)


def _parse_integer(text: str, column: str) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", text):
        raise HandspunValidationError(f"{column} {text!r} is not a whole number.")
    return int(text)


def _parse_number(text: str, column: str) -> float:
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", text):
        raise HandspunValidationError(
            f"{column} {text!r} is not a number. Use a point for decimals and no "
            "thousands separator."
        )
    return float(text)


def _parse_list(text: str, _: str) -> list[str]:
    return text.split(IMPORT_LIST_SEPARATOR)


_PARSERS: dict[str, Callable[[str, str], Any]] = {
    "permalink": _parse_permalink,
    "name": _parse_text,
    "status": _parse_status,
    "progress": _parse_integer,
    "started": parse_project_date,
    "completed": parse_project_date,
    "notes": _parse_text,
    "grist": _parse_number,
    "wpi": _parse_integer,
    "twist_direction": _parse_twist,
    "plies": _parse_integer,
    "tools": _parse_list,
    "skein_names": _parse_list,
    "fiber_stash_id": _parse_integer,
    "stash_id": _parse_integer,
}

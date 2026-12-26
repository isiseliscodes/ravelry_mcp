"""Import of handspun projects from CSV; all data is invented."""

from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app import __main__
from app.config import get_settings
from app.handspun.constants import IMPORT_COLUMNS
from app.handspun.database import create_session_factory
from app.handspun.errors import HandspunValidationError
from app.handspun.importer import HandspunImporter
from app.handspun.repository import SqlAlchemyHandspunRepository
from app.handspun.service import HandspunService
from app.ravelry.errors import RavelryNotFound, RavelryUnavailable

TEMPLATE = Path(__file__).parent.parent / "docs" / "handspun-import-template.csv"
USER = "sample-account"


def exists_only(known_id: int):
    def check(linked_id: int) -> dict:
        if linked_id != known_id:
            raise RavelryNotFound("missing", status_code=404)
        return {}

    return check


@pytest.fixture
def service(handspun_engine) -> HandspunService:
    return HandspunService(
        SqlAlchemyHandspunRepository(create_session_factory(handspun_engine)),
        ZoneInfo("UTC"),
    )


@pytest.fixture
def importer(service) -> HandspunImporter:
    return HandspunImporter(
        service, {"fiber_stash_id": exists_only(7), "stash_id": exists_only(8)}
    )


@pytest.fixture
def write_csv(tmp_path):
    """Write a CSV whose rows are given as {column: cell}."""

    def write(*rows: dict[str, str], delimiter=",", encoding="utf-8") -> Path:
        lines = [IMPORT_COLUMNS]
        lines += [[row.get(column, "") for column in IMPORT_COLUMNS] for row in rows]
        path = tmp_path / "handspun.csv"
        text = "\r\n".join(delimiter.join(cells) for cells in lines)
        path.write_bytes(text.encode(encoding))
        return path

    return write


def stored(service) -> list:
    return service.list_projects(USER).projects


def test_the_template_imports(importer, service) -> None:
    result = importer.run(USER, TEMPLATE)

    assert (len(result.new), result.skipped, result.errors) == (2, [], [])
    spindle, merino = stored(service)
    assert merino.permalink == "sample-merino-spin"
    assert merino.name == "Sample merino spin"
    assert (merino.project_status_id, merino.progress) == (2, 100)
    assert (merino.started, merino.completed) == (date(2026, 1, 10), date(2026, 2, 3))
    assert merino.notes == "Sample notes, with a comma"
    assert (merino.grist, merino.wpi, merino.twist_direction) == (1200, 14, "Z")
    assert merino.plies == 2
    assert merino.tools == ["Sample wheel", "Niddy noddy"]
    assert merino.skein_names == ["First skein", "Second skein"]
    assert (spindle.permalink, spindle.progress) == ("sample-spindle-spin", 40)
    assert (spindle.completed, spindle.notes, spindle.skein_names) == (None, None, [])


def test_importing_again_adds_only_new_rows_and_keeps_local_changes(
    importer, service, write_csv
) -> None:
    one = {"permalink": "one", "name": "One"}
    importer.run(USER, write_csv(one))
    service.update_project(USER, 1, {"name": "Renamed here"})

    result = importer.run(USER, write_csv(one, {"permalink": "two", "name": "Two"}))

    assert ([r.number for r in result.new], [r.number for r in result.skipped]) == (
        [3],
        [2],
    )
    assert [project.name for project in stored(service)] == ["Two", "Renamed here"]


def test_a_dry_run_saves_nothing(importer, service, write_csv) -> None:
    result = importer.run(
        USER, write_csv({"permalink": "one", "name": "One"}), dry_run=True
    )

    assert len(result.new) == 1
    assert stored(service) == []


def test_every_bad_row_is_reported_and_nothing_is_saved(
    importer, service, write_csv
) -> None:
    good = {"permalink": "good", "name": "Good"}
    path = write_csv(
        good,
        {"name": "No address"},
        {"permalink": "a", "name": "A", "status": "Eaten", "wpi": "many"},
        {"permalink": "b"},
        {},
        {"permalink": "GOOD", "name": "Repeated"},
        {"permalink": "c", "name": "C", "started": "2026-02-30"},
        {
            "permalink": "d",
            "name": "D",
            "started": "2026-02-02",
            "completed": "2026-02-01",
        },
        {"permalink": "e", "name": "E", "fiber_stash_id": "1", "stash_id": "2"},
        {"permalink": "f", "name": "F", "grist": "1200 yd"},
        {"permalink": "g", "name": "G", "progress": "101"},
        {"permalink": "h", "name": "H", "twist_direction": "left"},
        {"permalink": "https://www.ravelry.com/projects/x/y", "name": "I"},
        {"permalink": "j", "name": "J", "tools": "Wheel | "},
    )

    errors = importer.run(USER, path).errors

    expected = [
        "Row 3: permalink is required.",
        "Row 4: Unknown status 'Eaten'",
        "Row 4: wpi 'many' is not a whole number.",
        "Row 5: name is required.",
        "Row 7: permalink is the same as in row 2.",
        "Row 8: ",
        "Row 9: started",
        "Row 10: fiber_stash_id 1 does not exist on Ravelry.",
        "Row 10: stash_id 2 does not exist on Ravelry.",
        "Row 11: grist",
        "Row 12: progress",
        "Row 13: twist_direction",
        "Row 14: permalink",
        "Row 15: tools",
    ]
    assert len(errors) == len(expected), errors
    for error, start in zip(errors, expected, strict=True):
        assert error.startswith(start)
    assert stored(service) == []


def test_existing_links_are_stored(importer, service, write_csv) -> None:
    importer.run(
        USER,
        write_csv(
            {"permalink": "a", "name": "A", "fiber_stash_id": "7", "stash_id": "8"}
        ),
    )

    project = stored(service)[0]
    assert (project.fiber_stash_id, project.stash_id) == (7, 8)


def test_a_finished_project_does_not_get_todays_date(
    importer, service, write_csv
) -> None:
    importer.run(USER, write_csv({"permalink": "a", "name": "A", "status": "finished"}))

    project = stored(service)[0]
    assert (project.project_status_id, project.progress) == (2, 100)
    assert project.completed is None


@pytest.mark.parametrize(
    "address",
    [
        "my-spin",
        "My-Spin",
        "ravelry.com/people/x/handspun/my-spin",
        "https://www.ravelry.com/people/x/handspun/my-spin/edit?a=1",
    ],
)
def test_the_address_or_its_last_part_identify_a_project(
    importer, service, write_csv, address
) -> None:
    importer.run(USER, write_csv({"permalink": address, "name": "A"}))

    assert stored(service)[0].permalink == "my-spin"


def test_files_saved_by_other_spreadsheets(importer, service, write_csv) -> None:
    path = write_csv(
        {"permalink": "a", "name": "Año"}, delimiter=";", encoding="utf-8-sig"
    )

    importer.run(USER, path)

    assert stored(service)[0].name == "Año"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "Missing column"),
        (b"permalink,name,color\n", "Unknown column.*color"),
        (",".join(IMPORT_COLUMNS).encode(), "has no projects"),
        ("a\xf1o".encode("latin-1"), "UTF-8"),
    ],
)
def test_unusable_files(importer, tmp_path, content, message) -> None:
    path = tmp_path / "bad.csv"
    path.write_bytes(content)

    with pytest.raises(HandspunValidationError, match=message):
        importer.run(USER, path)


def test_a_missing_file(importer, tmp_path) -> None:
    with pytest.raises(HandspunValidationError, match="Cannot read"):
        importer.run(USER, tmp_path / "none.csv")


def test_blank_cells_at_the_end_of_a_row_may_be_missing(
    importer, service, tmp_path
) -> None:
    path = tmp_path / "ragged.csv"
    header = ",".join(IMPORT_COLUMNS)
    path.write_text(f"{header}\na,Short\nb,Long{',' * 20}\n")

    importer.run(USER, path)

    assert [project.name for project in stored(service)] == ["Long", "Short"]


def test_a_row_with_too_many_cells(importer, tmp_path) -> None:
    path = tmp_path / "long.csv"
    path.write_text(f"{','.join(IMPORT_COLUMNS)}\na,A{',' * 14}extra\n")

    assert importer.run(USER, path).errors == ["Row 2: has 16 columns instead of 15."]


def test_nothing_is_saved_when_ravelry_does_not_answer(service, write_csv) -> None:
    def fail(_: int) -> dict:
        raise RavelryUnavailable("sample")

    importer = HandspunImporter(service, {"fiber_stash_id": fail})
    path = write_csv(
        {"permalink": "a", "name": "A"},
        {"permalink": "b", "name": "B", "fiber_stash_id": "7"},
    )

    with pytest.raises(RavelryUnavailable):
        importer.run(USER, path)
    assert stored(service) == []


def test_the_command(tmp_path, monkeypatch, capsys, write_csv) -> None:
    """The real command, on a new database that it has to create itself."""
    for name, value in {
        "RAVELRY_ACCESS_KEY": "test-access",
        "RAVELRY_PERSONAL_KEY": "test-personal",
        "RAVELRY_USERNAME": USER,
        "HANDSPUN_DATABASE_URL": f"sqlite:///{tmp_path / 'new.db'}",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    template = str(TEMPLATE)

    codes = [
        __main__.main(["import-handspun", template, "--dry-run"]),
        __main__.main(["import-handspun", template]),
        __main__.main(["import-handspun", template]),
    ]
    output = capsys.readouterr().out

    bad = write_csv({"permalink": "a"})
    codes.append(__main__.main(["import-handspun", str(bad)]))
    errors = capsys.readouterr().err
    get_settings.cache_clear()

    assert codes == [0, 0, 0, 1]
    assert output.splitlines() == [
        "Would import 2 project(s).",
        "Imported 2 project(s).",
        "Imported 0 project(s).",
        "Skipped 2 already imported.",
    ]
    assert "Row 2: name is required." in errors

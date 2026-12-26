"""Yarn stash write service tests; all API responses are invented fixtures."""

import json
from copy import deepcopy

import pytest

from app.ravelry.errors import (
    RavelryNotFound,
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryValidationError,
)
from app.ravelry.stash import RavelryStashService
from app.ravelry.stash_input import StashChanges
from app.ravelry.stash_writes import RavelryStashWriteService

METERS_PER_YARD = 0.9144
GRAMS_PER_OUNCE = 28.3495


class FakeRavelryClient:
    """Applies writes the way Ravelry was observed to: only the fields sent."""

    def __init__(self, **existing) -> None:
        self.entry = {
            "id": 123,
            "user": {"username": "sample-account"},
            "name": "Sample skein",
            "handspun": True,
            "stash_status": {"id": 1, "name": "In stash"},
            "packs": [
                {"id": 51, "primary_pack_id": 50, "skeins": 9.0},
                {"id": 50, "primary_pack_id": ""},
            ],
            **existing,
        }
        self.writes: list[tuple[str, dict]] = []
        self.override: dict = {}
        self.response: object = None

    def get(self, path, *, params=None):
        return {"stash": deepcopy(self.entry)}

    def post(self, path, *, data=None):
        payload = json.loads(data["data"])
        self.writes.append((path, payload))
        if self.response is not None:
            return self.response
        self._apply(payload)
        return {"stash": {**deepcopy(self.entry), **self.override}}

    def get_current_user(self):
        raise NotImplementedError

    def iter_pages(self, *args, **kwargs):
        raise NotImplementedError

    def _apply(self, payload: dict) -> None:
        if "handspun" in payload:
            self.entry["handspun"] = payload["handspun"]
        if "stash_status_id" in payload:
            self.entry["stash_status"] = {"id": payload["stash_status_id"]}
        if "yarn_id" in payload:
            self.entry["yarn"] = {"id": payload["yarn_id"]}
        sent = payload.get("pack", {})
        pack = self.entry["packs"][1]
        if "personal_name" in sent:
            self.entry["name"] = sent["personal_name"]
        if "skeins" in sent:
            pack["skeins"] = float(sent["skeins"])
        if "skein_length" in sent:
            yards = float(sent["skein_length"])
            if sent["length_units"] == "meters":
                yards /= METERS_PER_YARD
            pack["yards_per_skein"] = round(yards, 1)
            pack["meters_per_skein"] = round(yards * METERS_PER_YARD, 1)
        if "skein_weight" in sent:
            grams = float(sent["skein_weight"])
            if sent["weight_units"] == "ounces":
                grams *= GRAMS_PER_OUNCE
            pack["grams_per_skein"] = round(grams)
            pack["ounces_per_skein"] = round(grams / GRAMS_PER_OUNCE, 2)


def make_service(client: FakeRavelryClient) -> RavelryStashWriteService:
    username = "sample-account"
    return RavelryStashWriteService(
        client, RavelryStashService(client, username), username
    )


def only_write(client: FakeRavelryClient) -> tuple[str, dict]:
    assert len(client.writes) == 1
    return client.writes[0]


def test_create_sends_every_field_in_ravelry_shape() -> None:
    client = FakeRavelryClient()

    make_service(client).create_stash(
        StashChanges(
            name=" Sample handspun ",
            handspun=True,
            status="In progress",
            colorway="Sample blue",
            dye_lot="42",
            location="Box 1",
            notes="Sample note",
            tags=["merino", "two-ply"],
            skeins=2,
            yards_per_skein=200.5,
            grams_per_skein=100,
        )
    )

    assert only_write(client) == (
        "/people/sample-account/stash/create.json",
        {
            "handspun": True,
            "stash_status_id": 5,
            "dye_lot": "42",
            "location": "Box 1",
            "notes": "Sample note",
            "tag_list": "merino two-ply",
            "pack": {
                "personal_name": "Sample handspun",
                "colorway": "Sample blue",
                "skeins": "2",
                "skein_length": "200.5",
                "length_units": "yards",
                "skein_weight": "100",
                "weight_units": "grams",
            },
        },
    )


def test_create_can_link_a_ravelry_yarn_instead_of_a_name() -> None:
    client = FakeRavelryClient()

    make_service(client).create_stash(StashChanges(yarn_id=77, handspun=False))

    assert only_write(client)[1] == {"yarn_id": 77, "handspun": False}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({}, "name or a yarn_id"),
        ({"name": "x", "yarn_id": 7}, "either name or yarn_id"),
        ({"name": "  "}, "name must not be blank"),
        ({"yarn_id": 0}, "yarn_id"),
        ({"name": "x", "status": "Eaten"}, "Unknown stash status"),
        ({"name": "x", "status": 99}, "Unknown stash status"),
        ({"name": "x", "status": 5}, "only for handspun"),
        ({"name": "x", "status": 5, "handspun": False}, "only for handspun"),
        ({"name": "x", "tags": ["two words"]}, "Tags"),
        ({"name": "x", "tags": ["a,b"]}, "Tags"),
        ({"name": "x", "tags": [" "]}, "Tags"),
        ({"name": "x", "tags": []}, "clear_fields"),
        ({"name": "x", "skeins": 0}, "skeins"),
        ({"name": "x", "grams_per_skein": -5}, "grams_per_skein"),
        ({"name": "x", "grams_per_skein": float("nan")}, "grams_per_skein"),
        ({"name": "x", "grams_per_skein": float("inf")}, "grams_per_skein"),
        ({"name": "x", "yards_per_skein": 1, "meters_per_skein": 1}, "not both"),
        ({"name": "x", "grams_per_skein": 1, "ounces_per_skein": 1}, "not both"),
        ({"name": "x", "location": " "}, "location must not be blank"),
        ({"name": "x", "notes": " "}, "notes must not be blank"),
    ],
)
def test_create_rejects_invalid_input_without_writing(changes, message) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match=message):
        make_service(client).create_stash(StashChanges(**changes))

    assert client.writes == []


@pytest.mark.parametrize(
    ("status", "status_id"),
    [
        ("In stash", 1),
        ("active", 1),
        ("All used up", 2),
        ("used up", 2),
        ("Will trade or sell", 3),
        ("Traded/sold/gifted", 4),
        ("gone/sold", 4),
        ("4", 4),
    ],
)
def test_status_accepts_names_documented_meanings_and_ids(status, status_id) -> None:
    client = FakeRavelryClient()

    make_service(client).update_stash(123, StashChanges(status=status))

    assert only_write(client)[1] == {"stash_status_id": status_id}


def test_update_sends_only_the_given_fields() -> None:
    client = FakeRavelryClient()

    make_service(client).update_stash(
        123, StashChanges(meters_per_skein=180, ounces_per_skein=3.5)
    )

    assert only_write(client) == (
        "/people/sample-account/stash/123.json",
        {
            "pack": {
                "skein_length": "180",
                "length_units": "meters",
                "skein_weight": "3.5",
                "weight_units": "ounces",
            }
        },
    )


def test_update_clears_fields_with_empty_strings() -> None:
    client = FakeRavelryClient()

    make_service(client).update_stash(
        123,
        StashChanges(),
        ["colorway", "dye_lot", "location", "notes", "tags"],
    )

    assert only_write(client)[1] == {
        "dye_lot": "",
        "location": "",
        "notes": "",
        "tag_list": "",
        "pack": {"colorway": ""},
    }


@pytest.mark.parametrize(
    ("changes", "clear_fields", "message"),
    [
        ({}, [], "at least one field"),
        ({}, ["status"], "Cannot clear status"),
        ({"location": "Box"}, ["location"], "both set and clear location"),
        ({"tags": ["x"]}, ["tags"], "both set and clear tags"),
        ({"handspun": False, "status": 5}, [], "only for handspun"),
    ],
)
def test_update_rejects_invalid_input(changes, clear_fields, message) -> None:
    client = FakeRavelryClient()

    with pytest.raises(RavelryValidationError, match=message):
        make_service(client).update_stash(123, StashChanges(**changes), clear_fields)

    assert client.writes == []


def test_update_checks_the_status_against_the_stored_handspun_flag() -> None:
    client = FakeRavelryClient(handspun=False)

    with pytest.raises(RavelryValidationError, match="only for handspun"):
        make_service(client).update_stash(123, StashChanges(status=5))


def test_update_cannot_unset_handspun_while_spinning_is_in_progress() -> None:
    client = FakeRavelryClient(stash_status={"id": 5})

    with pytest.raises(RavelryValidationError, match="only for handspun"):
        make_service(client).update_stash(123, StashChanges(handspun=False))


def test_update_cannot_rename_an_entry_linked_to_a_yarn() -> None:
    client = FakeRavelryClient(yarn={"id": 77})

    with pytest.raises(RavelryValidationError, match="cannot be renamed"):
        make_service(client).update_stash(123, StashChanges(name="New name"))

    assert client.writes == []


def test_update_checks_ownership_before_writing() -> None:
    client = FakeRavelryClient(user={"username": "someone-else"})

    with pytest.raises(RavelryNotFound):
        make_service(client).update_stash(123, StashChanges(notes="x"))

    assert client.writes == []


@pytest.mark.parametrize(
    ("changes", "override", "field"),
    [
        ({"handspun": True}, {"handspun": False}, "handspun"),
        ({"status": 2}, {"stash_status": ""}, "status"),
        ({"name": "New"}, {"name": "Old"}, "name"),
        ({"yarn_id": 77}, {"yarn": ""}, "yarn_id"),
        ({"skeins": 3}, {"packs": []}, "skeins"),
        (
            {"grams_per_skein": 90},
            {"packs": [{"primary_pack_id": "", "grams_per_skein": 100}]},
            "grams_per_skein",
        ),
    ],
)
def test_values_ravelry_stores_differently_are_reported(
    changes, override, field
) -> None:
    client = FakeRavelryClient()
    client.override = override

    with pytest.raises(RavelrySavedDifferently, match=f"entry 123 .*{field}"):
        make_service(client).update_stash(123, StashChanges(**changes))


@pytest.mark.parametrize("response", [{}, {"stash": []}, [], "text"])
def test_a_write_response_without_an_entry_is_rejected(response) -> None:
    client = FakeRavelryClient()
    client.response = response

    with pytest.raises(RavelryResponseError, match="no stash object"):
        make_service(client).update_stash(123, StashChanges(notes="x"))

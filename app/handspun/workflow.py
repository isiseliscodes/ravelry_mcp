"""The fiber -> handspun project -> skein flow, across the API and Ravelry."""

import fcntl
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from app.handspun.client import HandspunClient
from app.handspun.constants import FINISHED_STATUS_ID, MAX_PROGRESS
from app.handspun.errors import HandspunValidationError
from app.ravelry.errors import RavelryNotFound, RavelrySavedDifferently
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.stash import RavelryStashService
from app.ravelry.stash_input import StashChanges, build_stash_payload
from app.ravelry.stash_writes import RavelryStashWriteService


@contextmanager
def _exclusive(lock_file: Path) -> Iterator[None]:
    """Let one caller in at a time, also across MCP server containers.

    Two calls finishing the same project at once would both create a skein.
    """
    with lock_file.open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


@dataclass(frozen=True)
class FinishedProject:
    """A finished project and its yarn stash entry on Ravelry."""

    project: dict[str, Any]
    stash: dict[str, Any]
    stash_created: bool


class HandspunWorkflow:
    """Keep handspun projects linked to real Ravelry fiber and yarn."""

    def __init__(
        self,
        handspun: HandspunClient,
        fiber: RavelryFiberService,
        stash: RavelryStashService,
        stash_writer: RavelryStashWriteService,
        lock_file: Path,
    ) -> None:
        self._handspun = handspun
        self._fiber = fiber
        self._stash = stash
        self._stash_writer = stash_writer
        self._lock_file = lock_file

    def create_project(self, fields: Mapping[str, Any]) -> dict[str, Any]:
        """Create a project after checking that its source fiber exists."""
        self._check_links(fields)
        return self._handspun.create_project(fields)

    def update_project(
        self, project_id: int, fields: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Update a project that stays unfinished."""
        if fields.get("project_status_id") == FINISHED_STATUS_ID:
            raise HandspunValidationError(
                "Use finish_handspun to finish a project: it also adds the skein "
                "to the yarn stash."
            )
        self._check_links(fields)
        return self._handspun.update_project(project_id, fields)

    def finish_project(
        self, project_id: int, skein: StashChanges, completed: str | None = None
    ) -> FinishedProject:
        """Finish a project and add its yarn to the Ravelry stash exactly once.

        Every step can be repeated. The skein carries a tag that identifies the
        project, so when an earlier attempt created it but could not record its
        ID, the retry finds it instead of creating another one.
        """
        with _exclusive(self._lock_file):
            project = self._handspun.get_project(project_id)
            linked = self._get_linked_skein(project)
            tag = skein_tag(project)
            skein = replace(
                skein,
                name=skein.name or project["name"],
                handspun=True,
                tags=[*(skein.tags or ()), tag],
            )
            build_stash_payload(skein)  # reject bad input before changing anything
            existing = linked or self._find_skein(tag)

            fields: dict[str, Any] = {
                "project_status_id": FINISHED_STATUS_ID,
                "progress": MAX_PROGRESS,
            }
            if completed is not None:
                fields["completed"] = completed
            project = self._handspun.update_project(project_id, fields)

            try:
                stash = existing or self._stash_writer.create_stash(skein)
            except RavelrySavedDifferently as exc:
                if exc.saved_id:  # the entry exists: keep it linked
                    self._link_skein(project_id, exc.saved_id)
                raise
            if not linked:
                project = self._link_skein(project_id, stash["id"])
            return FinishedProject(project, stash, stash_created=existing is None)

    def _check_links(self, fields: Mapping[str, Any]) -> None:
        for field, stash, get_entry in (
            ("fiber_stash_id", "fiber stash", self._fiber.get_fiber),
            ("stash_id", "yarn stash", self._stash.get_stash),
        ):
            entry_id = fields.get(field)
            if entry_id is None:
                continue
            try:
                get_entry(entry_id)
            except RavelryNotFound as exc:
                raise HandspunValidationError(
                    f"{field} {entry_id} is not in the {stash} on Ravelry."
                ) from exc

    def _link_skein(self, project_id: int, stash_id: int) -> dict[str, Any]:
        return self._handspun.update_project(project_id, {"stash_id": stash_id})

    def _get_linked_skein(self, project: dict[str, Any]) -> dict[str, Any] | None:
        stash_id = project.get("stash_id")
        if not stash_id:
            return None
        try:
            return self._stash.get_stash(stash_id)
        except RavelryNotFound as exc:
            raise HandspunValidationError(
                f"The project is linked to yarn stash entry {stash_id}, which no "
                "longer exists on Ravelry. Clear stash_id with "
                "update_handspun_progress to create a new entry."
            ) from exc

    def _find_skein(self, tag: str) -> dict[str, Any] | None:
        summary = self._stash.find_by_tag(tag)
        return None if summary is None else self._stash.get_stash(summary["id"])


def skein_tag(project: Mapping[str, Any]) -> str:
    """Return the tag that marks the skein of a project.

    The creation time keeps it unique if the local database is ever recreated
    and starts counting project IDs from 1 again.
    """
    digits = "".join(c for c in project["created_at"][:19] if c.isdigit())
    return f"handspun-{project['id']}-{digits}"

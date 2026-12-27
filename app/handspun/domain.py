"""The handspun project entity, with field names in Ravelry's style."""

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, kw_only=True)
class HandspunProject:
    """One spinning project, from fiber to finished skeins."""

    id: int
    username: str
    name: str
    project_status_id: int
    progress: int
    started: date | None
    completed: date | None
    notes: str | None
    grist: float | None  # yards per pound
    wpi: int | None  # wraps per inch
    twist_direction: str | None  # "S" or "Z"
    plies: int | None
    tools: list[str]
    skein_names: list[str]
    fiber_stash_id: int | None  # source fiber, on Ravelry
    stash_id: int | None  # resulting yarn stash entry, on Ravelry
    permalink: str | None  # last part of its address on ravelry.com, if imported
    ravelry_id: int | None  # its ID on ravelry.com, which survives a rename
    synchronized: bool  # Ravelry was checked and has the same data
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class HandspunPage:
    """One page of projects and the total across all pages."""

    projects: list[HandspunProject]
    total: int

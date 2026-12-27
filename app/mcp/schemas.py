"""Shared success response schemas for MCP tools."""

from typing import Any, Literal

from pydantic import BaseModel


class ToolSuccess[DataT](BaseModel):
    """Stable envelope for successful MCP tool results."""

    status: Literal["success"] = "success"
    data: DataT


class WhoamiData(BaseModel):
    """Authenticated account identity returned by the whoami tool."""

    username: str


class ProjectsPageData(BaseModel):
    """One page of projects returned by the list_projects tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    projects: list[dict[str, Any]]


class ProjectDetailData(BaseModel):
    """Project detail returned by the get_project tool."""

    project: dict[str, Any]


class ProjectPhotoData(BaseModel):
    """Photo added to a project by the add_project_photo tool."""

    project_id: int
    confirmed: bool
    photo: dict[str, Any] | None = None


class PatternsPageData(BaseModel):
    """One page of patterns returned by the search_patterns tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    patterns: list[dict[str, Any]]


class StashPageData(BaseModel):
    """One page of yarn stash entries returned by the list_stash tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    stash: list[dict[str, Any]]


class StashDetailData(BaseModel):
    """Yarn stash entry returned by the get, create and update stash tools."""

    stash: dict[str, Any]


class FiberPageData(BaseModel):
    """One page of fiber stash entries returned by the list_fiber tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    fiber_stash: list[dict[str, Any]]


class FiberDetailData(BaseModel):
    """Fiber stash entry returned by the get, create and update fiber tools."""

    fiber_stash: dict[str, Any]


class QueuePageData(BaseModel):
    """One page of queue entries returned by the list_queue tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    queued_projects: list[dict[str, Any]]


class QueueEntryData(BaseModel):
    """Queue entry returned by the add, move and update queue tools."""

    queued_project: dict[str, Any]


class HandspunPageData(BaseModel):
    """One page of handspun projects returned by the list_handspun tool."""

    page: int
    page_size: int
    total: int | None = None
    page_count: int | None = None
    handspun_projects: list[dict[str, Any]]


class HandspunDetailData(BaseModel):
    """Handspun project returned by the get, create and update tools."""

    handspun_project: dict[str, Any]


class FinishedHandspunData(BaseModel):
    """Result of the finish_handspun tool."""

    handspun_project: dict[str, Any]
    stash: dict[str, Any]
    stash_created: bool

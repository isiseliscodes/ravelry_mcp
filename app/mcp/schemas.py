"""Shared success response schemas for MCP tools."""

from typing import Literal

from pydantic import BaseModel


class ToolSuccess[DataT](BaseModel):
    """Stable envelope for successful MCP tool results."""

    status: Literal["success"] = "success"
    data: DataT


class WhoamiData(BaseModel):
    """Authenticated account identity returned by the whoami tool."""

    username: str

"""Shared, safe error format for MCP tool failures."""

from enum import StrEnum

from mcp.server.mcpserver.exceptions import ToolError

from app.ravelry.errors import (
    RavelryAccountMismatch,
    RavelryConnectionError,
    RavelryError,
    RavelryForbidden,
    RavelryRequestError,
    RavelryUnauthorized,
    RavelryUnavailable,
)


class ToolErrorCode(StrEnum):
    """Stable error categories exposed to MCP clients."""

    ACCOUNT_MISMATCH = "account_mismatch"
    AUTHENTICATION_FAILED = "authentication_failed"
    SERVICE_UNAVAILABLE = "service_unavailable"
    RAVELRY_ERROR = "ravelry_error"


def to_tool_error(error: RavelryError) -> ToolError:
    """Map an expected Ravelry failure to a safe, client-visible MCP error."""
    if isinstance(error, RavelryAccountMismatch):
        code = ToolErrorCode.ACCOUNT_MISMATCH
        message = str(error)
    elif isinstance(error, (RavelryUnauthorized, RavelryForbidden)):
        code = ToolErrorCode.AUTHENTICATION_FAILED
        message = "Ravelry rejected the configured API credentials. Check .env."
    elif isinstance(error, (RavelryConnectionError, RavelryUnavailable)):
        code = ToolErrorCode.SERVICE_UNAVAILABLE
        message = "Ravelry is temporarily unavailable or could not be reached."
    else:
        code = ToolErrorCode.RAVELRY_ERROR
        if isinstance(error, RavelryRequestError) and error.status_code is not None:
            message = f"Ravelry returned HTTP {error.status_code}."
        else:
            message = "Ravelry could not verify the configured account."
    return ToolError(f"{code.value}: {message}")

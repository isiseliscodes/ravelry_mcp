"""Shared, safe error format for MCP tool failures."""

from enum import StrEnum

from mcp.server.mcpserver.exceptions import ToolError

from app.handspun.errors import (
    HandspunError,
    HandspunNotFound,
    HandspunValidationError,
)
from app.ravelry.errors import (
    RavelryAccountMismatch,
    RavelryConnectionError,
    RavelryError,
    RavelryForbidden,
    RavelryNotFound,
    RavelryRequestError,
    RavelryResponseError,
    RavelrySavedDifferently,
    RavelryUnauthorized,
    RavelryUnavailable,
    RavelryUnconfirmedRequest,
    RavelryValidationError,
)


class ToolErrorCode(StrEnum):
    """Stable error categories exposed to MCP clients."""

    ACCOUNT_MISMATCH = "account_mismatch"
    AUTHENTICATION_FAILED = "authentication_failed"
    ACCESS_DENIED = "access_denied"
    NOT_FOUND = "not_found"
    INVALID_RESPONSE = "invalid_response"
    VALIDATION_FAILED = "validation_failed"
    WRITE_MISMATCH = "write_mismatch"
    SERVICE_UNAVAILABLE = "service_unavailable"
    RAVELRY_ERROR = "ravelry_error"


def to_tool_error(error: RavelryError | HandspunError) -> ToolError:
    """Map an expected failure to a safe, client-visible MCP error."""
    if isinstance(error, HandspunError):
        return _handspun_tool_error(error)
    if isinstance(error, RavelryAccountMismatch):
        code = ToolErrorCode.ACCOUNT_MISMATCH
        message = str(error)
    elif isinstance(error, RavelryUnauthorized):
        code = ToolErrorCode.AUTHENTICATION_FAILED
        message = "Ravelry rejected the configured API credentials. Check .env."
    elif isinstance(error, RavelryForbidden):
        code = ToolErrorCode.ACCESS_DENIED
        message = (
            "Ravelry denied access to that resource. If every tool fails this "
            "way, check the API credentials in .env."
        )
    elif isinstance(error, RavelryNotFound):
        code = ToolErrorCode.NOT_FOUND
        message = "Ravelry could not find that resource in the configured account."
    elif isinstance(error, RavelryValidationError):
        code = ToolErrorCode.VALIDATION_FAILED
        message = str(error)
    elif isinstance(error, RavelrySavedDifferently):
        code = ToolErrorCode.WRITE_MISMATCH
        message = str(error)
    elif isinstance(error, RavelryResponseError):
        code = ToolErrorCode.INVALID_RESPONSE
        message = "Ravelry returned a response in an unexpected format."
    elif isinstance(error, RavelryUnconfirmedRequest):
        code = ToolErrorCode.SERVICE_UNAVAILABLE
        message = (
            "Ravelry did not answer, so a change may or may not have been saved. "
            "Check it on ravelry.com before trying again."
        )
    elif isinstance(error, (RavelryConnectionError, RavelryUnavailable)):
        code = ToolErrorCode.SERVICE_UNAVAILABLE
        message = "Ravelry is temporarily unavailable or could not be reached."
    else:
        code = ToolErrorCode.RAVELRY_ERROR
        if isinstance(error, RavelryRequestError) and error.status_code is not None:
            message = f"Ravelry returned HTTP {error.status_code}."
        else:
            message = "Ravelry request failed."
    return ToolError(f"{code.value}: {message}")


def _handspun_tool_error(error: HandspunError) -> ToolError:
    """Map failures of the local handspun API, whose messages are already safe."""
    if isinstance(error, HandspunValidationError):
        code = ToolErrorCode.VALIDATION_FAILED
    elif isinstance(error, HandspunNotFound):
        code = ToolErrorCode.NOT_FOUND
    else:
        code = ToolErrorCode.SERVICE_UNAVAILABLE
    return ToolError(f"{code.value}: {' '.join(str(arg) for arg in error.args)}")

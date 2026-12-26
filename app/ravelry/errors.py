"""Typed errors raised by the Ravelry integration."""


class RavelryError(Exception):
    """Base class for errors raised while communicating with Ravelry."""


class RavelryRequestError(RavelryError):
    """A request could not be completed or returned an unsuccessful status."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RavelryConnectionError(RavelryRequestError):
    """The API could not be reached or the request timed out."""


class RavelryUnconfirmedRequest(RavelryConnectionError):
    """A POST was sent but no answer arrived, so it may have been processed."""


class RavelryBadRequest(RavelryRequestError):
    """Ravelry rejected the request (400)."""


class RavelryUnauthorized(RavelryRequestError):
    """The credentials were missing or rejected (401)."""


class RavelryForbidden(RavelryRequestError):
    """Credentials do not allow this request (403)."""


class RavelryNotFound(RavelryRequestError):
    """The requested resource does not exist (404)."""


class RavelryMethodNotAllowed(RavelryRequestError):
    """The endpoint does not allow this HTTP method (405)."""


class RavelryUnavailable(RavelryRequestError):
    """Ravelry remained unavailable after read retries (503)."""


class RavelryUnexpectedStatus(RavelryRequestError):
    """An unexpected non-success status was returned."""


class RavelryResponseError(RavelryError):
    """Ravelry returned a successful response with an invalid shape."""


class RavelryAccountMismatch(RavelryError):
    """The authenticated Ravelry account differs from configured username."""


class RavelryValidationError(RavelryError):
    """Input was rejected locally; nothing was sent to Ravelry."""


class RavelrySavedDifferently(RavelryError):
    """Ravelry accepted a write but stored different values than requested."""

    def __init__(self, message: str, *, saved_id: int | None = None) -> None:
        super().__init__(message)
        self.saved_id = saved_id

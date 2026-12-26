"""Errors raised by the handspun add-on."""


class HandspunError(Exception):
    """Base class for handspun errors."""


class HandspunValidationError(HandspunError):
    """A business rule rejected the input; nothing was saved."""


class HandspunNotFound(HandspunError):
    """The user has no handspun project with that ID."""


class HandspunUnavailable(HandspunError):
    """The handspun API could not be reached or failed."""

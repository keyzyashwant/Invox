"""Domain exceptions and the HTTP handlers that will map them.

Handlers are not registered yet.
"""


class InvoxError(Exception):
    """Base class for expected domain failures."""


class NotFoundError(InvoxError):
    """The requested record does not exist."""


class ConflictError(InvoxError):
    """The write conflicted with current state."""

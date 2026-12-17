"""Errors that the user can understand and fix."""


class DomainError(Exception):
    """A business rule was violated. The text of the error is shown to the user as it is."""

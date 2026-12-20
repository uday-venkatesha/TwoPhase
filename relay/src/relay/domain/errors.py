"""Stable domain failures without exposing another customer's records or SQL."""


class DomainError(ValueError):
    """Describe a rejected action using a machine-readable code and public-safe message."""

    def __init__(self, code: str, message: str) -> None:
        """Retain the failure code for future tool and API adapters."""
        super().__init__(message)
        self.code = code

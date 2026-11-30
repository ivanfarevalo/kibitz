"""Expected, user-facing failures raised by the core. The API layer maps them to HTTP."""

from typing import ClassVar


class KibitzError(Exception):
    """Base class for expected failures.

    `code` is a stable snake_case identifier the frontend can switch on; never rename one.
    """

    code: ClassVar[str] = "kibitz_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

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


class NoConfidentMatchError(KibitzError):
    """No title matched well enough to show (precision over recall)."""

    code: ClassVar[str] = "no_confident_match"


class IndexUnavailableError(KibitzError):
    """The title index hasn't been built or can't be opened."""

    code: ClassVar[str] = "index_unavailable"


class InvalidImageError(KibitzError):
    """The uploaded bytes aren't an image we can decode (JPEG, PNG, WebP)."""

    code: ClassVar[str] = "invalid_image"

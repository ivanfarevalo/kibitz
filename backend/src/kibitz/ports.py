"""Protocols the services depend on. Adapters implement them; only main.py picks which.

Keep each one small (one or two methods): interface segregation keeps fakes trivial.
"""

from typing import Protocol

from kibitz.domain.models import Candidate, IndexInfo, Title


class TitleIndex(Protocol):
    """Read-only search over known titles and their aliases."""

    def search(self, query: str, limit: int) -> list[Candidate]:
        """Candidates whose names resemble `query` (already normalised), best-first-ish.

        Raises IndexUnavailableError if the index can't be opened.
        """
        ...

    def get(self, imdb_id: str) -> Title | None: ...

    def info(self) -> IndexInfo | None:
        """Build metadata, or None if the index is unavailable."""
        ...

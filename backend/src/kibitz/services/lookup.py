"""Turn free text (typed, spoken or read off a screen) into one confident title match."""

from kibitz.domain.errors import NoConfidentMatchError
from kibitz.domain.matching import DEFAULT_POLICY, MatchPolicy, choose
from kibitz.domain.models import Match, TitleKind
from kibitz.domain.normalize import normalize
from kibitz.ports import TitleIndex


class LookupService:
    def __init__(
        self, index: TitleIndex, policy: MatchPolicy = DEFAULT_POLICY, candidate_limit: int = 50
    ) -> None:
        self._index = index
        self._policy = policy
        self._candidate_limit = candidate_limit

    def lookup(self, text: str, year: int | None = None, kind: TitleKind | None = None) -> Match:
        """Best confident match for `text`, using `year` and `kind` hints when given.

        Raises:
            NoConfidentMatchError: nothing matched well enough.
            IndexUnavailableError: the title index isn't available.
        """
        query = normalize(text)
        if query:
            candidates = self._index.search(query, self._candidate_limit)
            match = choose(query, candidates, year, self._policy, kind)
            if match is not None:
                return match
        raise NoConfidentMatchError(f"No confident match for {text!r}.")

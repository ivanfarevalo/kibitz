"""Score candidates against a query and decide whether the best one is confident enough.

Precision over recall: showing a 9.1 on the wrong movie is worse than showing nothing, so the
thresholds are deliberately strict. Text similarity alone decides acceptance; popularity and
year only break ties and order candidates, so a famous title can't win on fame alone.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from rapidfuzz import fuzz

from kibitz.domain.models import SERIES_TYPES, Candidate, Match, Title, TitleKind, kind_of


@dataclass(frozen=True, slots=True)
class MatchPolicy:
    """Every tunable threshold in one place. Change these only with an eval run."""

    accept_similarity: float = 88.0  # accept outright at or above this
    min_similarity: float = 80.0  # ...or at or above this with a clear lead
    min_lead: float = 8.0  # rank-score lead over the best *different* title
    votes_weight: float = 1.0  # rank points per order of magnitude of IMDb votes
    year_bonus: float = 5.0  # rank points when the year matches (within year_tolerance)
    year_penalty: float = 25.0  # similarity points lost on a year mismatch: enough to reject
    year_tolerance: int = 1  # release dates differ by a year across regions
    kind_bonus: float = 5.0  # rank points when the kind hint (movie or series) matches
    kind_penalty: float = 25.0  # similarity points lost on a kind mismatch: enough to reject
    # An exact hit on a title's main name beats one on another title's alias
    # ("Fast & Furious" is the 2009 film, not an alias of the 2001 one).
    primary_bonus: float = 3.0


DEFAULT_POLICY = MatchPolicy()


def year_matches(title: Title, year: int, tolerance: int) -> bool:
    """True if `year` fits the title: its release year, or any year a series was running.

    Streaming UIs often show a series' latest season year, not the year it started.
    """
    if title.year is None:
        return True
    if title.type in SERIES_TYPES:
        last = title.end_year if title.end_year is not None else 9999  # still running
        return title.year - tolerance <= year <= last + tolerance
    return abs(title.year - year) <= tolerance


def score(
    query: str,
    candidate: Candidate,
    year: int | None,
    policy: MatchPolicy = DEFAULT_POLICY,
    kind: TitleKind | None = None,
) -> Match:
    """Score one candidate. `query` must already be normalised.

    `year` and `kind` are optional hints (from the screen, or from a reader that recognised
    the title): a match earns rank points, a mismatch costs enough similarity to reject.
    """
    similarity = fuzz.token_sort_ratio(query, candidate.matched_text)
    rank_bonus = policy.votes_weight * math.log10(max(candidate.title.votes, 1))
    if candidate.is_primary:
        rank_bonus += policy.primary_bonus
    if year is not None and candidate.title.year is not None:
        if year_matches(candidate.title, year, policy.year_tolerance):
            rank_bonus += policy.year_bonus
        else:
            similarity -= policy.year_penalty
    if kind is not None:
        if kind_of(candidate.title.type) == kind:
            rank_bonus += policy.kind_bonus
        else:
            similarity -= policy.kind_penalty
    return Match(
        title=candidate.title,
        matched_text=candidate.matched_text,
        similarity=similarity,
        rank_score=similarity + rank_bonus,
    )


def rank(
    query: str,
    candidates: Iterable[Candidate],
    year: int | None = None,
    policy: MatchPolicy = DEFAULT_POLICY,
    kind: TitleKind | None = None,
) -> list[Match]:
    """Score all candidates, keep the best-scoring name per title, best first."""
    best_per_title: dict[str, Match] = {}
    for candidate in candidates:
        match = score(query, candidate, year, policy, kind)
        current = best_per_title.get(match.title.imdb_id)
        if current is None or match.rank_score > current.rank_score:
            best_per_title[match.title.imdb_id] = match
    return sorted(best_per_title.values(), key=lambda m: m.rank_score, reverse=True)


def choose(
    query: str,
    candidates: Iterable[Candidate],
    year: int | None = None,
    policy: MatchPolicy = DEFAULT_POLICY,
    kind: TitleKind | None = None,
) -> Match | None:
    """The best match if it is confident enough, otherwise None."""
    ranked = rank(query, candidates, year, policy, kind)
    if not ranked:
        return None
    best = ranked[0]
    if best.similarity >= policy.accept_similarity:
        return best
    if best.similarity >= policy.min_similarity:
        runner_up = ranked[1].rank_score if len(ranked) > 1 else 0.0
        if best.rank_score - runner_up >= policy.min_lead:
            return best
    return None

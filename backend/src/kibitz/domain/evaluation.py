"""Scoring recognizers against labelled frames: precision first, then recall, latency, cost.

A frame's label lists the IMDb IDs a person can read or recognise on it. Per frame:
true positives are labelled titles the recognizer found, false positives are titles it
reported that aren't labelled (the costly mistake: a rating on the wrong movie), and false
negatives are labelled titles it missed. Totals are micro-averaged over all frames.
"""

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from kibitz.domain.recognition import RecognizedTitle

DEFAULT_THRESHOLDS: tuple[float, ...] = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)


@dataclass(frozen=True, slots=True)
class LabeledSample:
    name: str  # e.g. "2026-12-01-netflix-home-01"
    service: str  # e.g. "netflix"
    expected: frozenset[str]  # IMDb IDs visible on the frame
    notes: str = ""


@dataclass(frozen=True, slots=True)
class SampleOutcome:
    sample: LabeledSample
    predicted: tuple[RecognizedTitle, ...]
    latency_ms: float
    cost_usd: float = 0.0
    error: str | None = None  # the recognizer raised; counts as finding nothing

    def found(self, threshold: float = 0.0) -> frozenset[str]:
        return frozenset(t.imdb_id for t in self.predicted if t.confidence >= threshold)

    def true_positives(self, threshold: float = 0.0) -> frozenset[str]:
        return self.found(threshold) & self.sample.expected

    def false_positives(self, threshold: float = 0.0) -> frozenset[str]:
        return self.found(threshold) - self.sample.expected

    def false_negatives(self, threshold: float = 0.0) -> frozenset[str]:
        return self.sample.expected - self.found(threshold)


@dataclass(frozen=True, slots=True)
class Scores:
    frames: int
    true_positives: int
    false_positives: int
    false_negatives: int
    errors: int

    @property
    def precision(self) -> float | None:
        """Share of reported titles that were right; None if nothing was reported."""
        reported = self.true_positives + self.false_positives
        return self.true_positives / reported if reported else None

    @property
    def recall(self) -> float | None:
        """Share of labelled titles that were found; None if nothing was labelled."""
        labelled = self.true_positives + self.false_negatives
        return self.true_positives / labelled if labelled else None


@dataclass(frozen=True, slots=True)
class Latency:
    p50_ms: float
    p95_ms: float
    max_ms: float


def score(outcomes: Iterable[SampleOutcome], threshold: float = 0.0) -> Scores:
    outcomes = list(outcomes)
    return Scores(
        frames=len(outcomes),
        true_positives=sum(len(o.true_positives(threshold)) for o in outcomes),
        false_positives=sum(len(o.false_positives(threshold)) for o in outcomes),
        false_negatives=sum(len(o.false_negatives(threshold)) for o in outcomes),
        errors=sum(1 for o in outcomes if o.error is not None),
    )


def score_by_service(
    outcomes: Iterable[SampleOutcome], threshold: float = 0.0
) -> dict[str, Scores]:
    groups: dict[str, list[SampleOutcome]] = {}
    for outcome in outcomes:
        groups.setdefault(outcome.sample.service, []).append(outcome)
    return {service: score(group, threshold) for service, group in sorted(groups.items())}


def folder_of(name: str) -> str:
    """The folder a sample sits in ("netflix/2026-12-22_all-services" for
    "netflix/2026-12-22_all-services/2026-12-22-001"): its service and capture, or ""."""
    return name.rsplit("/", 1)[0] if "/" in name else ""


def score_by_folder(outcomes: Iterable[SampleOutcome], threshold: float = 0.0) -> dict[str, Scores]:
    """Scores per folder, so each capture (a photo session) can be read on its own."""
    groups: dict[str, list[SampleOutcome]] = {}
    for outcome in outcomes:
        groups.setdefault(folder_of(outcome.sample.name), []).append(outcome)
    return {folder: score(group, threshold) for folder, group in sorted(groups.items())}


def precision_recall_curve(
    outcomes: Sequence[SampleOutcome], thresholds: Iterable[float] = DEFAULT_THRESHOLDS
) -> list[tuple[float, Scores]]:
    """Scores at each confidence threshold, to choose where to cut (precision first)."""
    return [(t, score(outcomes, t)) for t in thresholds]


def latency(outcomes: Iterable[SampleOutcome]) -> Latency | None:
    times = sorted(o.latency_ms for o in outcomes)
    if not times:
        return None
    p95 = times[0] if len(times) == 1 else statistics.quantiles(times, n=20, method="inclusive")[-1]
    return Latency(p50_ms=statistics.median(times), p95_ms=p95, max_ms=times[-1])


def total_cost(outcomes: Iterable[SampleOutcome]) -> float:
    return sum(o.cost_usd for o in outcomes)

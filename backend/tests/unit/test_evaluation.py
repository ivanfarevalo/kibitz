import pytest

from kibitz.domain.evaluation import (
    LabeledSample,
    SampleOutcome,
    folder_of,
    latency,
    precision_recall_curve,
    score,
    score_by_folder,
    score_by_service,
    total_cost,
)
from kibitz.domain.recognition import RecognizedTitle


def found(*pairs: tuple[str, float]) -> tuple[RecognizedTitle, ...]:
    return tuple(RecognizedTitle(imdb_id=i, title=i, confidence=c) for i, c in pairs)


def outcome(
    expected: set[str],
    predicted: tuple[RecognizedTitle, ...] = (),
    *,
    service: str = "netflix",
    name: str = "frame",
    latency_ms: float = 10.0,
    cost: float = 0.0,
    error: str | None = None,
) -> SampleOutcome:
    sample = LabeledSample(name=name, service=service, expected=frozenset(expected))
    return SampleOutcome(sample, predicted, latency_ms, cost, error)


def test_per_frame_sets() -> None:
    o = outcome({"tt1", "tt2"}, found(("tt1", 0.9), ("tt3", 0.6)))
    assert o.true_positives() == {"tt1"}
    assert o.false_positives() == {"tt3"}
    assert o.false_negatives() == {"tt2"}


def test_threshold_drops_low_confidence_titles() -> None:
    o = outcome({"tt1"}, found(("tt1", 0.9), ("tt3", 0.6)))
    assert o.false_positives(threshold=0.7) == frozenset()
    assert o.true_positives(threshold=0.95) == frozenset()


def test_micro_averaged_scores() -> None:
    outcomes = [
        outcome({"tt1", "tt2"}, found(("tt1", 1.0), ("tt2", 1.0))),  # 2 TP
        outcome({"tt3"}, found(("tt4", 1.0))),  # 1 FP, 1 FN
    ]
    s = score(outcomes)
    assert (s.frames, s.true_positives, s.false_positives, s.false_negatives) == (2, 2, 1, 1)
    assert s.precision == pytest.approx(2 / 3)
    assert s.recall == pytest.approx(2 / 3)


def test_precision_is_undefined_when_nothing_is_reported() -> None:
    s = score([outcome({"tt1"})])
    assert s.precision is None
    assert s.recall == 0.0


def test_recall_is_undefined_when_nothing_is_labelled() -> None:
    s = score([outcome(set(), found(("tt1", 1.0)))])
    assert s.recall is None
    assert s.precision == 0.0


def test_errors_are_counted_and_score_as_nothing_found() -> None:
    s = score([outcome({"tt1"}, error="TimeoutError: slow")])
    assert s.errors == 1
    assert s.false_negatives == 1


def test_scores_by_service() -> None:
    outcomes = [
        outcome({"tt1"}, found(("tt1", 1.0)), service="netflix"),
        outcome({"tt2"}, service="prime"),
    ]
    by = score_by_service(outcomes)
    assert list(by) == ["netflix", "prime"]
    assert by["netflix"].recall == 1.0
    assert by["prime"].recall == 0.0


def test_scores_by_folder_separate_captures() -> None:
    outcomes = [
        outcome({"tt1"}, found(("tt1", 1.0)), name="netflix/2026-12-10_session/2026-12-10-001"),
        outcome({"tt2"}, name="netflix/2026-12-22_all-services/2026-12-22-001"),
        outcome({"tt3"}, found(("tt3", 1.0)), name="loose-frame"),
    ]
    by = score_by_folder(outcomes)
    assert list(by) == ["", "netflix/2026-12-10_session", "netflix/2026-12-22_all-services"]
    assert by["netflix/2026-12-10_session"].recall == 1.0
    assert by["netflix/2026-12-22_all-services"].recall == 0.0
    assert folder_of("prime/2026-12-22-001") == "prime"


def test_precision_recall_curve_trades_recall_for_precision() -> None:
    outcomes = [outcome({"tt1"}, found(("tt1", 0.9), ("tt9", 0.55)))]
    curve = dict(precision_recall_curve(outcomes, thresholds=(0.0, 0.6, 0.95)))
    assert curve[0.0].precision == 0.5
    assert curve[0.6].precision == 1.0
    assert curve[0.6].recall == 1.0
    assert curve[0.95].precision is None
    assert curve[0.95].recall == 0.0


def test_latency_summary() -> None:
    outcomes = [outcome(set(), latency_ms=ms) for ms in range(1, 101)]
    lat = latency(outcomes)
    assert lat is not None
    assert lat.p50_ms == 50.5
    assert lat.p95_ms == pytest.approx(95.05)
    assert lat.max_ms == 100


def test_latency_of_one_frame_and_none() -> None:
    one = latency([outcome(set(), latency_ms=7.0)])
    assert one is not None
    assert (one.p50_ms, one.p95_ms, one.max_ms) == (7.0, 7.0, 7.0)
    assert latency([]) is None


def test_total_cost() -> None:
    assert total_cost([outcome(set(), cost=0.002), outcome(set(), cost=0.003)]) == pytest.approx(
        0.005
    )

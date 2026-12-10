"""Run a recognizer over a labelled dataset and record what happened on every frame."""

import time
from collections.abc import Callable

from kibitz.domain.evaluation import SampleOutcome
from kibitz.ports import LabeledDataset, Recognizer


def evaluate(
    recognizer: Recognizer,
    dataset: LabeledDataset,
    clock: Callable[[], float] = time.perf_counter,
) -> list[SampleOutcome]:
    """One outcome per frame. A recognizer that raises scores as finding nothing on that frame,
    with the error recorded, so one bad frame doesn't abort a long (and possibly paid) run.
    """
    outcomes: list[SampleOutcome] = []
    for sample, image in dataset.samples():
        started = clock()
        try:
            recognition = recognizer.recognize(image)
        except Exception as exc:
            elapsed = (clock() - started) * 1000
            outcomes.append(
                SampleOutcome(sample, (), elapsed, error=f"{type(exc).__name__}: {exc}")
            )
            continue
        elapsed = (clock() - started) * 1000
        outcomes.append(SampleOutcome(sample, recognition.titles, elapsed, recognition.cost_usd))
    return outcomes

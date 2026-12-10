"""Reference recognizers that check the evaluation harness itself, not recognition.

- OracleRecognizer knows every frame's labels: it must score precision 1 and recall 1.
- NullRecognizer finds nothing: recall 0, precision undefined.
If either scores anything else, the harness is broken.
"""

import hashlib

from kibitz.domain.recognition import Recognition, RecognizedTitle
from kibitz.ports import LabeledDataset


class OracleRecognizer:
    name = "oracle"

    def __init__(self, dataset: LabeledDataset) -> None:
        self._answers: dict[str, frozenset[str]] = {
            hashlib.sha256(image).hexdigest(): sample.expected
            for sample, image in dataset.samples()
        }

    def recognize(self, image: bytes) -> Recognition:
        expected = self._answers.get(hashlib.sha256(image).hexdigest(), frozenset())
        return Recognition(
            titles=tuple(
                RecognizedTitle(imdb_id=i, title=i, confidence=1.0) for i in sorted(expected)
            )
        )


class NullRecognizer:
    name = "null"

    def recognize(self, image: bytes) -> Recognition:
        return Recognition(titles=())

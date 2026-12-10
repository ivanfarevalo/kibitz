"""TextReader backed by RapidOCR: PP-OCR detection + recognition models on ONNX Runtime (CPU).

The models ship inside the `rapidocr` package (no download at runtime). RapidOCR and Pillow
come from the `ocr` dependency group and are imported lazily, so the API and its production
image run without them until OCR is needed there.
"""

import io
from collections.abc import Sequence
from typing import Any

from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box, TextReading, TextRegion


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def quad_to_box(quad: Sequence[Sequence[float]], width: int, height: int) -> Box:
    """A detected text quadrilateral (4 pixel points) as an axis-aligned 0-1 box."""
    xs = [float(p[0]) for p in quad]
    ys = [float(p[1]) for p in quad]
    left, top = _clamp(min(xs) / width), _clamp(min(ys) / height)
    right, bottom = _clamp(max(xs) / width), _clamp(max(ys) / height)
    return Box(
        x=round(left, 4), y=round(top, 4), w=round(right - left, 4), h=round(bottom - top, 4)
    )


class RapidOcrReader:
    def __init__(self, min_confidence: float = 0.5) -> None:
        from rapidocr import RapidOCR  # lazy: optional `ocr` dependency group

        # Quiet: at the default "info" level it logs every model load on every start.
        self._engine: Any = RapidOCR(params={"Global.log_level": "warning"})
        self._min_confidence = min_confidence

    def read(self, image: bytes) -> TextReading:
        width, height = self._size(image)
        output = self._engine(image)
        if output.boxes is None or not output.txts:
            return TextReading(regions=())
        regions: list[TextRegion] = []
        for quad, text, confidence in zip(output.boxes, output.txts, output.scores, strict=True):
            text = str(text).strip()
            if not text or float(confidence) < self._min_confidence:
                continue
            regions.append(
                TextRegion(
                    text=text,
                    confidence=round(float(confidence), 3),
                    box=quad_to_box(quad.tolist(), width, height),
                )
            )
        return TextReading(regions=tuple(regions))

    @staticmethod
    def _size(image: bytes) -> tuple[int, int]:
        from PIL import Image, UnidentifiedImageError

        try:
            with Image.open(io.BytesIO(image)) as img:
                return img.size
        except (UnidentifiedImageError, OSError) as exc:
            raise InvalidImageError("The image could not be decoded (JPEG, PNG or WebP).") from exc

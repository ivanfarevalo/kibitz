"""RapidOCR on rendered images, and the full OCR -> filter -> lookup path on the fixture index.

Uses the real PP-OCR models bundled with the `rapidocr` package (no network).
"""

import io
from pathlib import Path

import pytest

# Imported at collection on purpose: urllib3 (pulled in by RapidOCR) probes IPv6 support by
# opening a local socket when first imported, which pytest-socket would block inside a test.
import urllib3  # noqa: F401
from PIL import Image, ImageDraw, ImageFont

from kibitz.adapters.rapidocr_reader import RapidOcrReader, quad_to_box
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box
from kibitz.domain.text_filter import keep_title_like
from kibitz.services.lookup import LookupService
from kibitz.services.recognition import TextLookupRecognizer


def render(lines: list[tuple[str, tuple[int, int]]], size: tuple[int, int] = (1000, 500)) -> bytes:
    """White text on a dark background, like a streaming UI; PNG bytes."""
    image = Image.new("RGB", size, (20, 20, 24))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=52)
    for text, xy in lines:
        draw.text(xy, text, fill=(240, 240, 240), font=font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture(scope="module")
def reader() -> RapidOcrReader:
    return RapidOcrReader()  # loads the models once for the module


def test_quad_to_box_normalises_and_clamps() -> None:
    quad = [[100, 50], [300, 50], [300, 90], [100, 90]]
    assert quad_to_box(quad, width=1000, height=500) == Box(0.1, 0.1, 0.2, 0.08)
    overflowing = [[-5, -5], [1010, -5], [1010, 505], [-5, 505]]
    assert quad_to_box(overflowing, width=1000, height=500) == Box(0.0, 0.0, 1.0, 1.0)


def test_reads_text_with_boxes(reader: RapidOcrReader) -> None:
    reading = reader.read(render([("STRANGER THINGS", (60, 80)), ("Ozark", (60, 300))]))
    texts = [r.text.upper() for r in reading.regions]
    assert texts == ["STRANGER THINGS", "OZARK"]
    first = reading.regions[0]
    assert first.confidence > 0.9
    assert first.box is not None
    assert 0.03 < first.box.x < 0.1  # drawn at x=60 of 1000
    assert 0.1 < first.box.y < 0.25  # drawn at y=80 of 500
    assert reading.cost_usd == 0.0


def test_blank_image_reads_nothing(reader: RapidOcrReader) -> None:
    assert reader.read(render([])).regions == ()


def test_undecodable_bytes(reader: RapidOcrReader) -> None:
    with pytest.raises(InvalidImageError):
        reader.read(b"definitely not an image")


def test_ocr_filter_lookup_end_to_end(reader: RapidOcrReader, fixture_data_dir: Path) -> None:
    lookup = LookupService(SqliteTitleIndex(fixture_data_dir / "imdb.db"))
    recognizer = TextLookupRecognizer("rapidocr+lookup", reader, lookup, keep_title_like)
    image = render(
        [
            ("Continue Watching", (40, 30)),
            ("BREAKING BAD", (40, 130)),
            ("98% Match", (40, 230)),
            ("Money Heist", (520, 130)),
            ("Play", (520, 330)),
        ]
    )
    result = recognizer.recognize(image)
    assert {t.imdb_id for t in result.titles} == {"tt0903747", "tt6468322"}
    assert all(t.box is not None for t in result.titles)
    assert all(t.confidence > 0.8 for t in result.titles)

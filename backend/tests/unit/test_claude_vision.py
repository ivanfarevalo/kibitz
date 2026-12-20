import io

import pytest
from PIL import Image

from kibitz.adapters.claude_vision import (
    MAX_EDGE,
    MAX_VISUAL_TOKENS,
    ClaudeReadError,
    hints,
    prepare_image,
    resized_size,
    to_regions,
)
from kibitz.domain.errors import InvalidImageError
from kibitz.domain.recognition import Box


@pytest.mark.parametrize(
    ("size", "limits", "expected"),
    [
        # Worked examples from the vision guide (standard tier: 1568 px, 1568 tokens).
        ((1920, 1080), (1568, 1568), (1456, 819)),
        ((1075, 1520), (1568, 1568), (924, 1307)),
        # High-resolution tier: small images are untouched; big phone photos shrink.
        ((1280, 540), (MAX_EDGE, MAX_VISUAL_TOKENS), (1280, 540)),
    ],
)
def test_resized_size(
    size: tuple[int, int], limits: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert resized_size(*size, *limits) == expected


def test_resized_size_respects_both_limits() -> None:
    w, h = resized_size(4032, 3024)
    assert (w, h) != (4032, 3024)
    assert -(-w // 28) * -(-h // 28) <= MAX_VISUAL_TOKENS
    assert max(w, h) <= MAX_EDGE
    assert abs(w / h - 4032 / 3024) < 0.01


def jpeg(size: tuple[int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (10, 10, 10)).save(buffer, "JPEG")
    return buffer.getvalue()


def test_prepare_image_resizes_to_what_claude_processes() -> None:
    prepared = prepare_image(jpeg((4032, 3024)))
    assert (prepared.width, prepared.height) == resized_size(4032, 3024)
    with Image.open(io.BytesIO(prepared.jpeg)) as img:
        assert img.size == (prepared.width, prepared.height)


def test_prepare_image_rejects_garbage() -> None:
    with pytest.raises(InvalidImageError):
        prepare_image(b"not an image")


def test_to_regions_converts_pixels_to_fractions() -> None:
    output = {
        "titles": [
            {
                "text": " Ozark ",
                "confidence": 0.97,
                "box": {"x1": 100, "y1": 50, "x2": 300, "y2": 90},
            },
            {"text": "Dark", "confidence": 1.4},  # no box; confidence clamped
        ]
    }
    regions = to_regions(output, width=1000, height=500)
    assert regions[0].text == "Ozark"
    assert regions[0].confidence == 0.97
    assert regions[0].box == Box(0.1, 0.1, 0.2, 0.08)
    assert regions[1].confidence == 1.0
    assert regions[1].box is None


def test_to_regions_clamps_swaps_and_drops_bad_boxes() -> None:
    output = {
        "titles": [
            {"text": "A", "confidence": 0.9, "box": {"x1": 1200, "y1": 600, "x2": 900, "y2": 400}},
            {"text": "B", "confidence": 0.9, "box": {"x1": 10, "y1": 10, "x2": 10.5, "y2": 40}},
            {"text": "C", "confidence": "high", "box": {"x1": "?"}},
            {"text": "  ", "confidence": 0.9},
            "junk",
        ]
    }
    a, b, c = to_regions(output, width=1000, height=500)
    assert a.box == Box(0.9, 0.8, 0.1, 0.2)  # swapped corners, clamped to the image
    assert b.box is None  # degenerate
    assert c.confidence == 0.0
    assert c.box is None


def test_to_regions_rejects_wrong_shape() -> None:
    with pytest.raises(ClaudeReadError):
        to_regions({"answer": []}, 100, 100)


def test_to_regions_reads_hints_preferring_what_the_screen_shows() -> None:
    output = {
        "titles": [
            {"text": "Love", "confidence": 0.9, "shown_kind": "series", "known_kind": "movie",
             "shown_year": 2018, "known_year": 2016},
            {"text": "Taxi", "confidence": 0.9, "known_year": 2004, "known_kind": "movie"},
            {"text": "Ozark", "confidence": 0.9, "shown_year": 99, "shown_kind": "show"},
        ]
    }  # fmt: skip
    love, taxi, ozark = to_regions(output, width=100, height=100)
    assert (love.year, love.kind) == (2018, "series")
    assert (taxi.year, taxi.kind) == (None, "movie")  # a remembered year is not used
    assert (ozark.year, ozark.kind) == (None, None)  # invalid values are ignored


def test_hint_sources_are_configurable() -> None:
    item = {"known_year": 2016, "known_kind": "series", "shown_year": 2018}
    assert hints(item, kind_sources=("shown",)) == (2018, None)
    assert hints(item, year_sources=("known",)) == (2016, "series")

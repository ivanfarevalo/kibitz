import io

import cv2
import numpy as np
import pytest
from PIL import Image

from kibitz.adapters.screen_crop import ScreenCropReader, crop_to, to_photo
from kibitz.adapters.screen_detect import ScreenGuess, detect_screen
from kibitz.domain.recognition import Box, TextReading, TextRegion

PHOTO = (1600, 1000)  # w, h
TV = (400, 300, 1200, 750)  # bezel, px: 800x450, 16:9


def tv_photo() -> bytes:
    """A dim room with a black-bezelled TV showing a dark UI and a row of bright tiles."""
    rng = np.random.default_rng(0)
    w, h = PHOTO
    img = np.clip(rng.normal(70, 4, (h, w, 3)), 0, 255).astype(np.uint8)
    x1, y1, x2, y2 = TV
    cv2.rectangle(img, (x1, y1), (x2, y2), (5, 5, 5), -1)
    cv2.rectangle(img, (x1 + 15, y1 + 15), (x2 - 15, y2 - 15), (40, 28, 25), -1)
    for i in range(4):
        cv2.rectangle(
            img, (x1 + 50 + i * 180, y1 + 150), (x1 + 200 + i * 180, y1 + 260), (200, 170, 90), -1
        )
    ok, jpeg = cv2.imencode(".jpg", img)
    assert ok
    return jpeg.tobytes()


class FakeReader:
    """Records the image it was given; finds one title filling the left half of it."""

    def __init__(self) -> None:
        self.seen: list[tuple[int, int]] = []

    def read(self, image: bytes) -> TextReading:
        with Image.open(io.BytesIO(image)) as img:
            self.seen.append(img.size)
        region = TextRegion("Gifted", 0.9, Box(0.0, 0.0, 0.5, 1.0), year=2017, kind="movie")
        return TextReading(regions=(region, TextRegion("no box", 0.5)), cost_usd=0.001)


SCREEN = ScreenGuess(corners=[(0.25, 0.3), (0.75, 0.3), (0.75, 0.75), (0.25, 0.75)], score=0.2)


def test_reads_the_screen_at_full_resolution_and_maps_boxes_back() -> None:
    inner = FakeReader()
    reading = ScreenCropReader(inner, find_screen=lambda _: SCREEN, margin=0.0).read(tv_photo())
    assert inner.seen == [(800, 450)]  # the screen's pixels, not a shrunken photo
    gifted, no_box = reading.regions
    assert gifted.box is not None  # the left half of the screen, in photo fractions
    assert (gifted.box.x, gifted.box.y, gifted.box.w, gifted.box.h) == pytest.approx(
        (0.25, 0.3, 0.25, 0.45)
    )
    assert (gifted.text, gifted.year, gifted.kind) == ("Gifted", 2017, "movie")
    assert no_box.box is None
    assert reading.cost_usd == 0.001


def test_margin_keeps_a_border_around_a_rough_outline() -> None:
    crop = crop_to(tv_photo(), SCREEN.corners, margin=0.05)
    with Image.open(io.BytesIO(crop.jpeg)) as img:
        assert img.size == (880, 495)
    assert crop.frame.x == pytest.approx(0.225)


def test_no_screen_found_reads_the_whole_photo() -> None:
    inner = FakeReader()
    reading = ScreenCropReader(inner, find_screen=lambda _: None).read(tv_photo())
    assert inner.seen == [PHOTO]
    assert reading.regions[0].box == Box(0.0, 0.0, 0.5, 1.0)


def test_finds_the_tv_in_a_photo() -> None:
    screen = detect_screen(tv_photo())
    assert screen is not None
    xs, ys = [x for x, _ in screen.corners], [y for _, y in screen.corners]
    # The outline is the bezel or the screen inside it; either is a good crop.
    assert min(xs) == pytest.approx(0.25, abs=0.015) and max(xs) == pytest.approx(0.75, abs=0.015)
    assert min(ys) == pytest.approx(0.30, abs=0.02) and max(ys) == pytest.approx(0.75, abs=0.02)
    inner = FakeReader()
    ScreenCropReader(inner).read(tv_photo())
    width, height = inner.seen[0]
    assert 780 <= width <= 860 and 430 <= height <= 500


def test_boxes_never_leave_the_photo() -> None:
    box = to_photo(Box(0.9, 0.9, 0.1, 0.1), Box(0.5, 0.5, 0.5, 0.5))
    assert (box.x, box.y, box.w, box.h) == pytest.approx((0.95, 0.95, 0.05, 0.05))
    edge = to_photo(Box(1.0, 1.0, 0.0, 0.0), Box(0.5, 0.5, 0.5, 0.5))
    assert (edge.x + edge.w, edge.y + edge.h) == (1.0, 1.0)

import numpy as np
import pytest
from kibitz.domain.recognition import Box
from scene import box_iou, make_scene

from kibitz_annotator.detect import (
    TileGuess,
    detect_screen,
    detect_tiles,
    order_corners,
    quad_iou,
    reading_order,
)


def iou_with_truth(corners: list[tuple[float, float]], truth: list[tuple[float, float]]) -> float:
    a = order_corners(np.array(corners, np.float32) * 1000)
    b = order_corners(np.array(truth, np.float32) * 1000)
    return quad_iou(a, b)


def test_order_corners() -> None:
    pts = np.array([[9, 9], [0, 0], [0, 9], [9, 0]], np.float32)
    assert order_corners(pts).tolist() == [[0, 0], [9, 0], [9, 9], [0, 9]]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_screen_without_prior_finds_the_screen_not_the_bezel(seed: int) -> None:
    scene = make_scene(seed)
    guess = detect_screen(scene.jpeg)
    assert guess is not None
    assert iou_with_truth(guess.corners, scene.screen) > 0.97


@pytest.mark.parametrize("shift", [(0.0, 0.0), (0.02, -0.015), (-0.05, 0.03)])
def test_screen_snaps_to_the_real_outline_near_a_prior(shift: tuple[float, float]) -> None:
    scene = make_scene()
    prior = [(x + shift[0], y + shift[1]) for x, y in scene.screen]
    guess = detect_screen(scene.jpeg, prior)
    assert guess is not None
    assert iou_with_truth(guess.corners, scene.screen) > 0.97
    assert 0.6 <= guess.score <= 1.0


def test_screen_far_from_the_prior_returns_nothing() -> None:
    scene = make_scene()
    assert detect_screen(scene.jpeg, [(x + 0.3, y + 0.3) for x, y in scene.screen]) is None


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_tiles_are_found_inside_the_screen(seed: int) -> None:
    scene = make_scene(seed)
    found = detect_tiles(scene.jpeg, scene.screen)
    matched = [t for t in scene.tiles if any(box_iou(t, f.box) >= 0.6 for f in found)]
    false = [f for f in found if not any(box_iou(t, f.box) >= 0.6 for t in scene.tiles)]
    assert len(matched) == len(scene.tiles)  # 11 tiles: 5 landscape, 6 posters
    assert not false  # no rows, headers or artwork details
    assert all(0 < f.score <= 1 for f in found)


def test_tiles_come_back_in_reading_order() -> None:
    scene = make_scene()
    found = detect_tiles(scene.jpeg, scene.screen)
    first_row = found[:5]
    assert [round(f.box.x, 2) for f in first_row] == sorted(round(f.box.x, 2) for f in first_row)
    assert all(f.box.y < found[5].box.y for f in first_row)


def test_reading_order_groups_slanted_rows() -> None:
    def t(x: float, y: float) -> TileGuess:
        return TileGuess(Box(x, y, 0.1, 0.1), 1.0)

    # A row slanting upwards to the right, then a second row.
    tiles = [t(0.6, 0.20), t(0.1, 0.24), t(0.35, 0.22), t(0.1, 0.5), t(0.4, 0.48)]
    ordered = reading_order(tiles)
    assert [(b.box.x, b.box.y) for b in ordered] == [
        (0.1, 0.24), (0.35, 0.22), (0.6, 0.20), (0.1, 0.5), (0.4, 0.48),
    ]  # fmt: skip

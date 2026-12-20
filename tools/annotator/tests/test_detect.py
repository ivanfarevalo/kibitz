import cv2
import numpy as np
import pytest
from kibitz.domain.recognition import Box
from scene import SCREEN, _tile_rects, box_iou, make_scene

from kibitz_annotator.detect import (
    TileGuess,
    detect_screen,
    detect_tiles,
    order_corners,
    quad_iou,
    reading_order,
    rectify,
    track_screen,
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


# ----------------------------------------------------------------- tracking between photos

ROOM_SCREEN = np.array([(560, 380), (1240, 400), (1230, 780), (570, 790)], np.float32)
CAMERA_MOVED = np.array([[1.04, 0.02, -60], [-0.015, 1.04, 35], [0.00001, 0.0, 1]], np.float64)


def room_photo(seed: int, screen_seed: int, moved: bool = False) -> bytes:
    """A cluttered room (shapes the matcher can lock onto) with a screen showing changing content;
    optionally seen from a camera that moved (CAMERA_MOVED)."""
    rng = np.random.default_rng(seed)
    img = np.full((1100, 1800, 3), 120, np.uint8)
    for _ in range(400):
        colour = tuple(int(c) for c in rng.integers(0, 255, 3))
        x, y = int(rng.integers(0, 1800)), int(rng.integers(0, 1100))
        if rng.random() < 0.5:
            cv2.circle(img, (x, y), int(rng.integers(5, 40)), colour, -1)
        else:
            cv2.rectangle(
                img,
                (x, y),
                (x + int(rng.integers(10, 80)), y + int(rng.integers(10, 80))),
                colour,
                -1,
            )
    content = np.random.default_rng(screen_seed).integers(0, 255, (60, 100, 3)).astype(np.uint8)
    content = cv2.resize(content, (680, 400), interpolation=cv2.INTER_NEAREST)
    flat = np.array([(0, 0), (680, 0), (680, 400), (0, 400)], np.float32)
    warp = cv2.getPerspectiveTransform(flat, ROOM_SCREEN)
    screen = cv2.warpPerspective(content, warp, (1800, 1100))
    mask = np.zeros((1100, 1800), np.uint8)
    cv2.fillConvexPoly(mask, ROOM_SCREEN.astype(np.int32), 255)
    img[mask > 0] = screen[mask > 0]
    if moved:
        img = cv2.warpPerspective(img, CAMERA_MOVED, (1800, 1100), borderValue=(120, 120, 120))
    ok, jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return jpeg.tobytes()


def fractions(points: np.ndarray) -> list[tuple[float, float]]:
    return [(float(x) / 1800, float(y) / 1100) for x, y in points]


def test_track_screen_follows_the_camera_between_photos() -> None:
    before = room_photo(seed=1, screen_seed=10)
    after = room_photo(seed=1, screen_seed=11, moved=True)  # new content, camera moved
    expected = cv2.perspectiveTransform(ROOM_SCREEN.reshape(-1, 1, 2), CAMERA_MOVED).reshape(4, 2)

    guess = track_screen(before, fractions(ROOM_SCREEN), after)

    assert guess is not None
    error = np.abs(np.array(guess.corners) - np.array(fractions(expected))).max()
    assert error < 0.005  # under half a percent of the photo: a few pixels
    assert guess.score > 0.5


def test_track_screen_gives_up_on_a_different_room() -> None:
    before = room_photo(seed=1, screen_seed=10)
    elsewhere = room_photo(seed=2, screen_seed=10)
    assert track_screen(before, fractions(ROOM_SCREEN), elsewhere) is None


def test_tiles_cut_by_the_screen_edge_are_marked_partial() -> None:
    scene = make_scene()
    assert not any(t.partial for t in detect_tiles(scene.jpeg, scene.screen))
    # Pretend the screen ends 70% of the way down: the poster row is sliced by its bottom edge,
    # like Netflix's next row peeking in.
    tl, tr, br, bl = scene.screen
    cut = 0.7
    shorter = [
        tl,
        tr,
        (tr[0] + cut * (br[0] - tr[0]), tr[1] + cut * (br[1] - tr[1])),
        (tl[0] + cut * (bl[0] - tl[0]), tl[1] + cut * (bl[1] - tl[1])),
    ]
    tiles = detect_tiles(scene.jpeg, shorter)
    assert [t.partial for t in tiles] == [False] * 5 + [True] * 6


def test_screen_boxes_map_back_to_the_photo_boxes() -> None:
    """A tile's screen box, sent through the screen's homography, lands on its photo box: the
    mapping the UI uses to keep the two in step."""
    scene = make_scene(0)
    unit = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
    homography = cv2.getPerspectiveTransform(unit, np.array(scene.screen, np.float32))
    for tile in detect_tiles(scene.jpeg, scene.screen):
        assert tile.screen_box is not None
        s = tile.screen_box
        quad = np.array([[[s.x, s.y], [s.x + s.w, s.y], [s.x + s.w, s.y + s.h], [s.x, s.y + s.h]]])
        pts = cv2.perspectiveTransform(quad.astype(np.float32), homography)[0]
        (x1, y1), (x2, y2) = pts.min(axis=0), pts.max(axis=0)
        back = Box(x=float(x1), y=float(y1), w=float(x2 - x1), h=float(y2 - y1))
        assert box_iou(back, tile.box) >= 0.9


def test_rectify_flattens_the_screen_to_16_by_9() -> None:
    """Flattened, the screen is its original 16:9 image again: each tile sits square-on at its
    rectangle on the TV, with the dark gaps between tiles where they should be."""
    scene = make_scene(0)
    flat = cv2.imdecode(np.frombuffer(rectify(scene.jpeg, scene.screen), np.uint8), 1)
    assert flat is not None
    h, w = flat.shape[:2]
    assert abs(w / h - 16 / 9) < 0.01
    flat = cv2.resize(flat, SCREEN).astype(np.float32)
    for x, y, tw, th in _tile_rects():
        assert flat[y + th // 4, x + 3 * tw // 4].mean() > 70  # inside the tile, off the artwork
        assert flat[y + th // 2, x + tw + 12].mean() < 45  # the gap to the next tile
        assert flat[y - 10, x + tw // 2].mean() < 45  # just above the tile

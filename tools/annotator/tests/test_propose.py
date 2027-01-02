"""Tile proposals: carried from another photo of the same screen, and the rows' grid filled in.

Synthetic screens: two rows of tiles whose artwork is random texture (like posters: detail for
features to match), photographed from two camera positions.
"""

from collections.abc import Sequence

import cv2
import numpy as np
from numpy.typing import NDArray

from kibitz_annotator.propose import (
    Labelled,
    Proposal,
    SBox,
    SourceTile,
    features,
    fill_grid,
    flatten,
    iou,
    propose,
)

SCREEN = (1280, 720)
ROWS = [(110, 210, 118, 240), (330, 160, 240, 195)]  # top, tile width, height, pitch (px)
CAMERA_A = [(210, 160), (1440, 120), (1470, 880), (180, 930)]  # screen corners in the photo
CAMERA_B = [(120, 200), (1500, 210), (1480, 1000), (140, 960)]  # closer, from the other side
PHOTO = (1600, 1100)


def artwork(seed: int, w: int, h: int) -> NDArray[np.uint8]:
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 255, (h // 6 + 1, w // 6 + 1, 3), dtype=np.uint8)
    art = np.asarray(cv2.resize(noise, (w, h), interpolation=cv2.INTER_CUBIC), np.uint8)
    cv2.putText(art, f"T{seed}", (8, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    return art


def screen(
    posters: Sequence[Sequence[int | None]],
) -> tuple[NDArray[np.uint8], list[tuple[SBox, int]]]:
    """A dark UI with rows of tiles; posters[r][i] is the artwork in row r's slot i (None: no
    tile). Returns the image and each tile's screen box with its artwork id."""
    img = np.full((SCREEN[1], SCREEN[0], 3), (22, 18, 18), np.uint8)
    tiles = []
    for (top, w, h, pitch), row in zip(ROWS, posters, strict=True):
        for i, poster in enumerate(row):
            x = 60 + i * pitch
            if poster is None or x >= SCREEN[0]:
                continue
            visible = min(w, SCREEN[0] - x)
            img[top : top + h, x : x + visible] = artwork(poster, w, h)[:, :visible]
            box = SBox(x / SCREEN[0], top / SCREEN[1], visible / SCREEN[0], h / SCREEN[1])
            tiles.append((box, poster))
    return img, tiles


def photo(content: NDArray[np.uint8], quad: list[tuple[int, int]]) -> tuple[bytes, list]:
    w, h = PHOTO
    room = np.full((h, w, 3), 70, np.uint8)
    src = np.array([[0, 0], [SCREEN[0], 0], [SCREEN[0], SCREEN[1]], [0, SCREEN[1]]], np.float32)
    matrix = cv2.getPerspectiveTransform(src, np.array(quad, np.float32))
    warped = cv2.warpPerspective(content, matrix, (w, h))
    mask = cv2.warpPerspective(np.full(content.shape[:2], 255, np.uint8), matrix, (w, h))
    room[mask > 0] = warped[mask > 0]
    ok, jpeg = cv2.imencode(".jpg", room, [cv2.IMWRITE_JPEG_QUALITY, 92])
    assert ok
    return jpeg.tobytes(), [(x / w, y / h) for x, y in quad]


def labelled_source(
    posters: Sequence[Sequence[int | None]], quad: list[tuple[int, int]]
) -> Labelled:
    content, tiles = screen(posters)
    jpeg, corners = photo(content, quad)
    source_tiles = [SourceTile(box, f"tt{1000000 + p}", f"Title {p}") for box, p in tiles]
    return Labelled("source.jpg", features(flatten(jpeg, corners)), source_tiles)


FULL = [[1, 2, 3, 4, 5], [11, 12, 13, 14, 15, 16]]


def carried_titles(found: list[Proposal]) -> dict[str, SBox]:
    return {p.imdb_id: p.sbox for p in found if p.imdb_id}


def test_carries_tiles_and_titles_to_another_shot_of_the_same_screen() -> None:
    source = labelled_source(FULL, CAMERA_A)
    content, truth = screen(FULL)
    jpeg, corners = photo(content, CAMERA_B)

    found = propose(jpeg, corners, labelled=[source], detect=False)

    titles = carried_titles(found)
    assert len(titles) >= 9  # nearly every tile, each with its own title
    for box, poster in truth:
        if f"tt{1000000 + poster}" in titles:
            assert iou(titles[f"tt{1000000 + poster}"], box) >= 0.7


def test_a_scrolled_row_carries_titles_to_their_new_place_and_a_new_poster_gets_none() -> None:
    source = labelled_source(FULL, CAMERA_A)
    # The top row scrolled one tile left; in the poster row, 13 was replaced by a new title.
    after = [[2, 3, 4, 5, 6], [11, 12, 99, 14, 15, 16]]
    content, truth = screen(after)
    jpeg, corners = photo(content, CAMERA_A)

    found = propose(jpeg, corners, labelled=[source], detect=False)

    titles = carried_titles(found)
    where = {f"tt{1000000 + p}": box for box, p in truth}
    for imdb_id, box in titles.items():
        assert imdb_id in where, f"{imdb_id} isn't on this screen any more"
        assert iou(box, where[imdb_id]) >= 0.7
    assert "tt1000002" in titles and "tt1000003" in titles  # moved with the scroll
    assert "tt1000013" not in titles and "tt1000099" not in titles


def test_grid_fills_a_missing_tile_and_the_cut_off_end_of_a_row() -> None:
    w, h, pitch = 0.16, 0.2, 0.2  # slots start at 0.05, 0.25, 0.45, 0.65, 0.85
    found = [Proposal(SBox(0.05 + i * pitch, 0.3, w, h), "detected") for i in (0, 1, 3)]

    added = fill_grid(found)

    assert sorted(round(p.sbox.x, 3) for p in added) == [0.45, 0.85]
    end = max(added, key=lambda p: p.sbox.x)
    assert end.partial and abs(end.sbox.right - 1.0) < 1e-6  # cut off by the screen's edge
    assert all(p.source == "grid" and not p.imdb_id for p in added)


def test_grid_leaves_rows_alone_unless_their_tiles_agree() -> None:
    # A wide focused card next to normal tiles, spaced unevenly: no spacing to trust.
    found = [
        Proposal(SBox(0.05, 0.3, 0.30, 0.2), "detected"),
        Proposal(SBox(0.40, 0.3, 0.16, 0.2), "detected"),
    ]
    assert fill_grid(found) == []


def test_a_single_tile_row_borrows_the_template_spacing() -> None:
    template = [SBox(0.05 + i * 0.19, 0.1, 0.16, 0.2) for i in range(4)]
    found = [Proposal(SBox(0.24, 0.6, 0.16, 0.2), "detected")]
    added = fill_grid(found, template=template)
    assert sorted(round(p.sbox.x, 2) for p in added) == [0.05, 0.43, 0.62, 0.81]

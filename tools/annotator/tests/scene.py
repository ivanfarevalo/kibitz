"""A synthetic photo of a TV showing a streaming row, with the true screen corners and tile boxes.

Dim room, black bezel seen at an angle, a dark UI with a row header, landscape tiles and posters
(each with inner detail, like real artwork). Good enough to test the detectors' geometry; real
photos will need tuning on top.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from kibitz.domain.recognition import Box
from numpy.typing import NDArray

PHOTO = (1600, 1100)  # w, h
SCREEN = (1280, 720)
SCREEN_QUAD = [(210, 160), (1440, 120), (1470, 880), (180, 930)]  # px in the photo, TL TR BR BL


@dataclass(frozen=True)
class Scene:
    jpeg: bytes
    screen: list[tuple[float, float]]  # fractions, TL TR BR BL
    tiles: list[Box]  # fractions, axis-aligned bounds of each projected tile


def _tile_rects() -> list[tuple[int, int, int, int]]:
    rects = [(60 + i * 240, 110, 210, 118) for i in range(5)]  # landscape row
    rects += [(60 + i * 195, 330, 160, 240) for i in range(6)]  # poster row
    return rects


def _screen_image(rng: np.random.Generator) -> NDArray[np.uint8]:
    img = np.full((SCREEN[1], SCREEN[0], 3), (22, 18, 18), np.uint8)
    cv2.putText(
        img, "Continue Watching", (60, 85), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (230, 230, 230), 2
    )
    for x, y, w, h in _tile_rects():
        color = tuple(int(c) for c in rng.integers(90, 230, size=3))
        cv2.rectangle(img, (x, y), (x + w, y + h), color, -1)
        # Artwork detail: a darker block and a title line inside the tile.
        cv2.rectangle(
            img,
            (x + w // 8, y + h // 2),
            (x + w // 2, y + 4 * h // 5),
            tuple(c // 2 for c in color),
            -1,
        )
        cv2.putText(
            img, "TITLE", (x + 10, y + h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (250, 250, 250), 2
        )
    return img


def make_scene(seed: int = 0, quality: int = 90) -> Scene:
    rng = np.random.default_rng(seed)
    w, h = PHOTO
    room = np.linspace(55, 85, h, dtype=np.float32)[:, None, None].repeat(w, 1).repeat(3, 2)
    photo = np.clip(room + rng.normal(0, 4, room.shape), 0, 255).astype(np.uint8)
    quad = np.array(SCREEN_QUAD, np.float32)
    centre = quad.mean(axis=0)
    bezel = (centre + (quad - centre) * 1.04).astype(np.int32)
    cv2.fillConvexPoly(photo, bezel, (12, 12, 12))

    src = np.array(
        [[0, 0], [SCREEN[0] - 1, 0], [SCREEN[0] - 1, SCREEN[1] - 1], [0, SCREEN[1] - 1]], np.float32
    )
    matrix = cv2.getPerspectiveTransform(src, quad)
    warped = cv2.warpPerspective(_screen_image(rng), matrix, (w, h))
    mask = cv2.warpPerspective(np.full((SCREEN[1], SCREEN[0]), 255, np.uint8), matrix, (w, h))
    photo[mask > 0] = warped[mask > 0]

    tiles: list[Box] = []
    for x, y, tw, th in _tile_rects():
        corners = np.array([[[x, y], [x + tw, y], [x + tw, y + th], [x, y + th]]], np.float32)
        p = cv2.perspectiveTransform(corners, matrix)[0]
        (left, top), (right, bottom) = p.min(axis=0) / [w, h], p.max(axis=0) / [w, h]
        tiles.append(Box(float(left), float(top), float(right - left), float(bottom - top)))
    ok, buf = cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return Scene(
        jpeg=buf.tobytes(),
        screen=[(x / w, y / h) for x, y in SCREEN_QUAD],
        tiles=tiles,
    )


def box_iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
    iy = max(0.0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
    inter = ix * iy
    return inter / (a.w * a.h + b.w * b.h - inter)

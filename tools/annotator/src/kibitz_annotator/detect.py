"""Find the TV screen and the title tiles on it, to pre-draw boxes in the annotator.

Deterministic OpenCV, no learned model: a bootstrap that the annotator's corrections improve on.

- Screen: closed 4-sided outlines from two edge passes (one sensitive enough for a dark UI against
  a black bezel). With a prior (the screen corners of a previous photo taken from the same spot)
  the candidate overlapping it most wins; without one, the innermost large outline (the screen
  inside the bezel).
- Tiles: the screen is first warped flat (a perspective transform), because tiles are axis-aligned
  rectangles there but trapezoids in the photo. Rectangles come from two passes (edges, and a
  brightness threshold for bright tiles on dark UIs), filtered by size, aspect and how rectangular
  they are; duplicates, rows (rectangles holding several tile-sized ones) and details inside a
  tile are dropped. Survivors are mapped back to the photo as axis-aligned boxes.

All inputs and outputs are fractions (0-1) of the upright photo; corners are TL, TR, BR, BL.
"""

import io
from dataclasses import dataclass

import cv2
import numpy as np
from cv2.typing import MatLike
from kibitz.domain.recognition import Box
from numpy.typing import NDArray
from PIL import Image, ImageOps

Quad = list[tuple[float, float]]
Points = NDArray[np.float32]

WORK_EDGE = 1280  # detection runs on a downscaled copy
FLAT_WIDTH = 1280  # width of the flattened screen


@dataclass(frozen=True, slots=True)
class ScreenGuess:
    corners: Quad
    score: float  # IoU with the prior when one was given, else the share of the photo covered


@dataclass(frozen=True, slots=True)
class TileGuess:
    box: Box
    score: float  # rectangularity, 0-1


def decode(image: bytes) -> MatLike:
    """Upright BGR image as the browser shows it (EXIF rotation applied), long edge capped."""
    with Image.open(io.BytesIO(image)) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
    rgb.thumbnail((WORK_EDGE, WORK_EDGE), Image.Resampling.LANCZOS)
    return cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)


def order_corners(points: Points) -> Points:
    """Order 4 points as top-left, top-right, bottom-right, bottom-left."""
    s = points.sum(axis=1)
    d = points[:, 1] - points[:, 0]
    return np.array(
        [points[np.argmin(s)], points[np.argmin(d)], points[np.argmax(s)], points[np.argmax(d)]],
        dtype=np.float32,
    )


def quad_iou(a: Points, b: Points) -> float:
    inter, _ = cv2.intersectConvexConvex(a.astype(np.float32), b.astype(np.float32))
    union = cv2.contourArea(a) + cv2.contourArea(b) - inter
    return float(inter / union) if union > 0 else 0.0


# (Canny low, high, dilation iterations). The sensitive pass finds dark-UI-on-black-bezel edges.
EDGE_PASSES = ((30, 90, 2), (10, 30, 1))


def _quads(gray: MatLike, min_area: float) -> list[Points]:
    """Convex 4-sided outlines larger than min_area (pixels), pooled over the edge passes."""
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    quads: list[Points] = []
    for low, high, dilate in EDGE_PASSES:
        edges = cv2.dilate(
            cv2.Canny(blurred, low, high), np.ones((3, 3), np.uint8), iterations=dilate
        )
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            if cv2.contourArea(contour) < min_area:
                continue
            hull = cv2.convexHull(contour)
            approx = cv2.approxPolyDP(hull, 0.02 * cv2.arcLength(hull, True), True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                quad = order_corners(approx.reshape(4, 2).astype(np.float32))
                if all(quad_iou(quad, q) < 0.98 for q in quads):
                    quads.append(quad)
    return quads


def _innermost_screen(quads: list[Points]) -> Points:
    """The largest outline is often the bezel: step in to the smallest outline nested inside it
    that still covers most of it (the screen), but not to a hero banner or a row of tiles."""
    largest = max(quads, key=lambda q: cv2.contourArea(q))
    area = cv2.contourArea(largest)
    nested = [
        q
        for q in quads
        if cv2.contourArea(q) >= 0.80 * area
        and cv2.intersectConvexConvex(q, largest)[0] >= 0.98 * cv2.contourArea(q)
    ]
    return min(nested, key=lambda q: cv2.contourArea(q))


def detect_screen(image: bytes, prior: Quad | None = None) -> ScreenGuess | None:
    img = decode(image)
    h, w = img.shape[:2]
    scale = np.array([w, h], dtype=np.float32)
    quads = _quads(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), min_area=0.10 * w * h)
    if not quads:
        return None
    if prior is not None:
        # The prior says where to look; the innermost-outline rule still picks screen over bezel.
        prior_px = order_corners(np.array(prior, dtype=np.float32) * scale)
        near = [q for q in quads if quad_iou(q, prior_px) >= 0.6]
        if not near:
            return None  # nothing near where the screen was: leave the prior to the user
        best = _innermost_screen(near)
        score = quad_iou(best, prior_px)
    else:
        best = _innermost_screen(quads)
        score = cv2.contourArea(best) / (w * h)
    corners = [(round(float(x / w), 4), round(float(y / h), 4)) for x, y in best]
    return ScreenGuess(corners=corners, score=round(float(score), 3))


def _flatten(img: MatLike, quad_px: Points) -> tuple[MatLike, Points]:
    """The screen warped to a flat rectangle, and the matrix mapping flat points back."""
    tl, tr, br, bl = quad_px
    width = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    height = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    flat_w = FLAT_WIDTH
    flat_h = max(1, round(FLAT_WIDTH * float(height / max(width, 1.0))))
    dst = np.array([[0, 0], [flat_w - 1, 0], [flat_w - 1, flat_h - 1], [0, flat_h - 1]], np.float32)
    matrix = cv2.getPerspectiveTransform(quad_px.astype(np.float32), dst)
    flat = cv2.warpPerspective(img, matrix, (flat_w, flat_h))
    return flat, np.linalg.inv(matrix).astype(np.float32)


def _rect_candidates(gray: MatLike) -> list[tuple[int, int, int, int, float]]:
    h, w = gray.shape
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 120)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    found: list[tuple[int, int, int, int, float]] = []
    for binary in (edges, bright):
        contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, bw, bh = cv2.boundingRect(contour)
            area = bw * bh / (w * h)
            if not 0.004 <= area <= 0.30 or not 0.3 <= bw / bh <= 4.0:
                continue
            rectangularity = cv2.contourArea(cv2.convexHull(contour)) / (bw * bh)
            if rectangularity >= 0.8:
                found.append((x, y, bw, bh, min(1.0, rectangularity)))
    return found


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / (a[2] * a[3] + b[2] * b[3] - inter)


def _inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    ix = max(0, min(inner[0] + inner[2], outer[0] + outer[2]) - max(inner[0], outer[0]))
    iy = max(0, min(inner[1] + inner[3], outer[1] + outer[3]) - max(inner[1], outer[1]))
    return ix * iy >= 0.9 * inner[2] * inner[3]


def _select(
    cands: list[tuple[int, int, int, int, float]],
) -> list[tuple[int, int, int, int, float]]:
    # 1. Duplicates (the two passes often find the same tile): keep the more rectangular.
    kept: list[tuple[int, int, int, int, float]] = []
    for c in sorted(cands, key=lambda c: (c[4], c[2] * c[3]), reverse=True):
        if all(_iou(c[:4], k[:4]) < 0.6 for k in kept):
            kept.append(c)

    # 2. Rows and panels: a rectangle holding two or more tile-sized ones is not a tile.
    def tile_sized_children(c: tuple[int, int, int, int, float]) -> int:
        return sum(
            1
            for o in kept
            if o is not c and _inside(o[:4], c[:4]) and o[2] * o[3] >= 0.08 * c[2] * c[3]
        )

    kept = [c for c in kept if tile_sized_children(c) < 2]
    # 3. Details inside a tile (title blocks, badges): keep the outer tile.
    return [c for c in kept if not any(o is not c and _inside(c[:4], o[:4]) for o in kept)]


def detect_tiles(image: bytes, screen: Quad) -> list[TileGuess]:
    img = decode(image)
    h, w = img.shape[:2]
    quad_px = order_corners(np.array(screen, dtype=np.float32) * np.array([w, h], np.float32))
    flat, back = _flatten(img, quad_px)
    tiles: list[TileGuess] = []
    for x, y, bw, bh, score in _select(_rect_candidates(cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY))):
        corners = np.array([[[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]]], np.float32)
        photo = cv2.perspectiveTransform(corners, back)[0]
        left, top = np.clip(photo.min(axis=0) / [w, h], 0.0, 1.0)
        right, bottom = np.clip(photo.max(axis=0) / [w, h], 0.0, 1.0)
        if right - left <= 0 or bottom - top <= 0:
            continue
        box = Box(
            x=round(float(left), 4),
            y=round(float(top), 4),
            w=round(float(right - left), 4),
            h=round(float(bottom - top), 4),
        )
        tiles.append(TileGuess(box=box, score=round(float(score), 3)))
    return reading_order(tiles)


def reading_order(tiles: list[TileGuess]) -> list[TileGuess]:
    """Rows top to bottom (tiles overlapping vertically share a row, even on a slanted photo),
    each row left to right."""
    rows: list[list[TileGuess]] = []
    for tile in sorted(tiles, key=lambda t: t.box.y + t.box.h / 2):
        centre = tile.box.y + tile.box.h / 2
        row = rows[-1] if rows else None
        if row and abs(centre - (row[0].box.y + row[0].box.h / 2)) < row[0].box.h / 2:
            row.append(tile)
        else:
            rows.append([tile])
    return [t for row in rows for t in sorted(row, key=lambda t: t.box.x)]

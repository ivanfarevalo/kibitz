"""Find the TV screen in a photo: deterministic OpenCV, no learned model.

Closed 4-sided, TV-shaped outlines from two edge passes (one sensitive enough for a dark UI
against a black bezel); the innermost large one wins (the screen inside the bezel). With rough
corners as a prior, only outlines overlapping it count. On a single photo the outline is often
rough (the bezel or the stand, 2026-12-22 experiment), which is fine for cropping to the TV;
the annotator also tracks the screen across photos taken from the same spot.

All inputs and outputs are fractions (0-1) of the upright photo; corners are TL, TR, BR, BL.
"""

import io
from dataclasses import dataclass

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray
from PIL import Image, ImageOps

Quad = list[tuple[float, float]]
Points = NDArray[np.float32]

WORK_EDGE = 1280  # detection runs on a downscaled copy


@dataclass(frozen=True, slots=True)
class ScreenGuess:
    corners: Quad
    score: float  # IoU with the prior when one was given, else the share of the photo covered


def decode(image: bytes, max_edge: int | None = WORK_EDGE) -> MatLike:
    """Upright BGR image as the browser shows it (EXIF rotation applied), long edge capped
    (`None`: full resolution)."""
    with Image.open(io.BytesIO(image)) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
    if max_edge is not None:
        rgb.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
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


def _aspect(quad: Points) -> float:
    tl, tr, br, bl = quad
    across = np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)
    down = np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)
    return float(across / max(down, 1e-6))


def detect_screen(image: bytes, prior: Quad | None = None) -> ScreenGuess | None:
    img = decode(image)
    h, w = img.shape[:2]
    scale = np.array([w, h], dtype=np.float32)
    # A TV across the room fills under a tenth of a phone photo; it is wide (16:9 seen at an
    # angle), which rules out walls, doors and tables.
    found = _quads(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), min_area=0.03 * w * h)
    quads = [q for q in found if 1.2 <= _aspect(q) <= 2.6]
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

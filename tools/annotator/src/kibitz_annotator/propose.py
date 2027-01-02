"""Propose the tiles of a photo whose screen is set, from three sources, in this order:

1. Carried: labelled photos of the same screen (another zoom or angle, or a scroll that kept some
   rows) are matched by content. SIFT features of the flattened screens are matched, and
   transforms are fitted one after another (RANSAC), since rows can scroll on their own. A
   labelled tile is carried, with its title, only if enough matches fall inside it and its pixels
   correlate with the pixels where it lands: its own artwork was found at the new place. A
   poster repeated in another row can't drag its neighbours along, and interface details that
   stay put while a row scrolls under them (badges, the focus outline) can't vouch for a tile.
   A movement only one tile supports (Netflix enlarges the focused tile) carries the title, not
   the box.
2. Detected: rectangles found on the flattened screen (`detect.detect_tiles`).
3. Grid: tiles in a row share a size and a spacing. Each row's size and spacing are measured
   from the tiles found so far (or taken from a template, the previous photo's tiles, when a row
   has a single tile), and the gaps and the cut-off ends of the row are filled, where the photo
   shows tile-like content.

Everything here is in screen space: fractions (0-1) of the screen flattened to a rectangle.
There the same tile has the same box whatever the camera's zoom or angle.
"""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median

import cv2
import numpy as np
from cv2.typing import MatLike

from kibitz_annotator.detect import Quad, detect_tiles, order_corners

FLAT_W, FLAT_H = 960, 540  # the flattened screen used for matching and for the grid's evidence
MIN_MODEL_INLIERS = 12  # matches agreeing on one movement before it is used
MIN_TILE_INLIERS = 6  # matches inside a tile before it is carried
MAX_MODELS = 4  # rows that scrolled separately
# Correlation of a tile's pixels with the pixels where it is carried to, on the lightly blurred
# screen and on its fine detail (the blur removed): Netflix's focused card has the same layout
# for every title (a face in the middle, a dark vignette, a badge), which fools the first alone.
# Measured on 75 labelled photos: detail >= 0.6 kept 45 of 68 right carries and no wrong one.
MIN_LOOKALIKE = 0.6
MIN_DETAIL = 0.6


@dataclass(frozen=True, slots=True)
class SBox:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


@dataclass(frozen=True, slots=True)
class SourceTile:
    """A labelled tile of another photo, in that photo's screen space."""

    sbox: SBox
    imdb_id: str | None = None
    title: str | None = None
    partial: bool = False


@dataclass(frozen=True, slots=True)
class Proposal:
    sbox: SBox
    source: str  # "carried", "detected" or "grid"
    partial: bool = False
    imdb_id: str | None = None
    title: str | None = None
    carried_from: str | None = None  # the photo a carried tile or title came from


# ------------------------------------------------------------------ geometry


def iou(a: SBox, b: SBox) -> float:
    ix = max(0.0, min(a.right, b.right) - max(a.x, b.x))
    iy = max(0.0, min(a.bottom, b.bottom) - max(a.y, b.y))
    inter = ix * iy
    union = a.w * a.h + b.w * b.h - inter
    return inter / union if union > 0 else 0.0


def overlap_of(a: SBox, b: SBox) -> float:
    """How much of `a` lies inside `b` (0-1)."""
    ix = max(0.0, min(a.right, b.right) - max(a.x, b.x))
    iy = max(0.0, min(a.bottom, b.bottom) - max(a.y, b.y))
    return ix * iy / max(a.w * a.h, 1e-9)


def clip(box: SBox) -> tuple[SBox | None, bool]:
    """The part of the box on the screen, and whether anything was cut off."""
    x0, y0 = max(0.0, box.x), max(0.0, box.y)
    x1, y1 = min(1.0, box.right), min(1.0, box.bottom)
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        return None, True
    cut = x0 > box.x + 1e-6 or y0 > box.y + 1e-6 or x1 < box.right - 1e-6 or y1 < box.bottom - 1e-6
    return SBox(x0, y0, x1 - x0, y1 - y0), cut


def photo_box_to_screen(box: tuple[float, float, float, float], corners: Quad) -> SBox:
    """A box on the photo (x, y, w, h fractions) as a box on the flattened screen: older labels
    have only photo boxes."""
    unit = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
    to_screen = cv2.getPerspectiveTransform(order_corners(np.array(corners, np.float32)), unit)
    x, y, w, h = box
    pts = np.array([[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]], np.float32)
    s = cv2.perspectiveTransform(pts, to_screen)[0]
    (x0, y0), (x1, y1) = s.min(axis=0), s.max(axis=0)
    return SBox(float(x0), float(y0), float(x1 - x0), float(y1 - y0))


def _covered(box: SBox, others: list[Proposal]) -> bool:
    return any(iou(box, o.sbox) >= 0.4 or overlap_of(box, o.sbox) >= 0.5 for o in others)


# ------------------------------------------------------------------ flattened screens


def flatten(image: bytes, corners: Quad) -> MatLike:
    """The screen warped to FLAT_W x FLAT_H, grayscale. Imported photos are upright JPEGs with no
    metadata, so OpenCV can decode them directly (at half size: plenty for a 960 px screen)."""
    raw = np.frombuffer(image, np.uint8)
    gray = cv2.imdecode(raw, cv2.IMREAD_REDUCED_GRAYSCALE_2)
    if gray is None:
        raise ValueError("not an image OpenCV can read")
    h, w = gray.shape[:2]
    quad = order_corners(np.array(corners, np.float32) * np.array([w, h], np.float32))
    target = np.array([[0, 0], [FLAT_W, 0], [FLAT_W, FLAT_H], [0, FLAT_H]], np.float32)
    matrix = cv2.getPerspectiveTransform(quad, target)
    return cv2.warpPerspective(gray, matrix, (FLAT_W, FLAT_H), flags=cv2.INTER_AREA)


@dataclass(frozen=True, slots=True)
class Features:
    points: np.ndarray  # (n, 2) in screen fractions
    descriptors: np.ndarray | None
    flat: np.ndarray  # the flattened screen, lightly blurred, for comparing pixels
    detail: np.ndarray  # its fine detail (float16): the screen minus a heavy blur


def features(flat: MatLike) -> Features:
    sift = cv2.SIFT.create(nfeatures=2500)
    keypoints, descriptors = sift.detectAndCompute(flat, None)
    points = np.array([k.pt for k in keypoints], np.float32).reshape(-1, 2) / [FLAT_W, FLAT_H]
    soft = cv2.GaussianBlur(flat, (5, 5), 0)
    fine = flat.astype(np.float32) - cv2.GaussianBlur(flat.astype(np.float32), (0, 0), 6)
    detail = cv2.GaussianBlur(fine, (3, 3), 0).astype(np.float16)
    return Features(points.astype(np.float32), descriptors, soft, detail)


class FeatureCache:
    """Features per (photo, screen corners): matching a photo against every labelled photo of its
    capture would otherwise decode and warp each one again."""

    def __init__(self, size: int = 96) -> None:
        self._items: OrderedDict[tuple[str, tuple[float, ...]], Features] = OrderedDict()
        self._size = size

    def get(self, name: str, corners: Quad, load: Callable[[], bytes]) -> Features:
        key = (name, tuple(round(v, 4) for point in corners for v in point))
        if key in self._items:
            self._items.move_to_end(key)
            return self._items[key]
        found = features(flatten(load(), corners))
        self._items[key] = found
        if len(self._items) > self._size:
            self._items.popitem(last=False)
        return found


# ------------------------------------------------------------------ 1. carried


@dataclass(frozen=True, slots=True)
class Movement:
    """A similarity transform in screen space (source -> target), and the matches behind it."""

    matrix: np.ndarray  # 2x3
    source_points: np.ndarray  # inliers, in the source


def movements(source: Features, target: Features) -> list[Movement]:
    """Transforms that each move a group of the source's matched features onto the target's,
    best first (sequential RANSAC: fit, remove its inliers, fit again)."""
    if source.descriptors is None or target.descriptors is None:
        return []
    if len(source.points) < MIN_MODEL_INLIERS or len(target.points) < MIN_MODEL_INLIERS:
        return []
    pairs = cv2.BFMatcher().knnMatch(source.descriptors, target.descriptors, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    src = np.array([source.points[m.queryIdx] for m in good], np.float32).reshape(-1, 2)
    dst = np.array([target.points[m.trainIdx] for m in good], np.float32).reshape(-1, 2)
    found: list[Movement] = []
    scale = np.array([FLAT_W, FLAT_H], np.float32)  # fit in pixels: the threshold is in pixels
    while len(src) >= MIN_MODEL_INLIERS and len(found) < MAX_MODELS:
        matrix, mask = cv2.estimateAffinePartial2D(
            src * scale, dst * scale, method=cv2.RANSAC, ransacReprojThreshold=4.0
        )
        if matrix is None or mask is None:
            break
        inliers = mask.ravel().astype(bool)
        if int(inliers.sum()) < MIN_MODEL_INLIERS:
            break
        zoom = float(np.hypot(matrix[0, 0], matrix[1, 0]))
        if 0.8 <= zoom <= 1.25:  # the same screen: tiles don't change size between photos
            to_fractions = matrix.copy()
            to_fractions[:, 2] /= scale
            to_fractions[0, 1] *= FLAT_H / FLAT_W
            to_fractions[1, 0] *= FLAT_W / FLAT_H
            found.append(Movement(matrix=to_fractions, source_points=src[inliers]))
        src, dst = src[~inliers], dst[~inliers]
    return found


def _move(box: SBox, matrix: np.ndarray) -> SBox:
    corners = np.array([[box.x, box.y], [box.right, box.bottom]], np.float32)
    moved = corners @ matrix[:, :2].T + matrix[:, 2]
    (x0, y0), (x1, y1) = moved.min(axis=0), moved.max(axis=0)
    return SBox(float(x0), float(y0), float(x1 - x0), float(y1 - y0))


def _inside_count(points: np.ndarray, box: SBox) -> int:
    if not len(points):
        return 0
    x, y = points[:, 0], points[:, 1]
    return int(((x >= box.x) & (x <= box.right) & (y >= box.y) & (y <= box.bottom)).sum())


def lookalike(
    box: SBox, matrix: np.ndarray, source: Features, target: Features, detail: bool = False
) -> float:
    """Correlation (-1 to 1) between the source's pixels in `box` and the target's pixels where
    the movement puts them: a grid of points across the tile, compared where both are on screen.
    `detail`: compare the fine detail instead of the blurred screen."""
    us, vs = np.meshgrid(np.linspace(0.05, 0.95, 24), np.linspace(0.05, 0.95, 16))
    pts = np.stack([box.x + us.ravel() * box.w, box.y + vs.ravel() * box.h], axis=1)
    moved = pts @ matrix[:, :2].T + matrix[:, 2]
    on_screen = (moved >= 0).all(axis=1) & (moved < 1).all(axis=1)
    ok = on_screen & (pts >= 0).all(axis=1) & (pts < 1).all(axis=1)
    if ok.sum() < 40:
        return 0.0
    if detail:
        us, vs = np.meshgrid(np.linspace(0.05, 0.95, 48), np.linspace(0.05, 0.95, 32))
        pts = np.stack([box.x + us.ravel() * box.w, box.y + vs.ravel() * box.h], axis=1)
        moved = pts @ matrix[:, :2].T + matrix[:, 2]
        on_screen = (moved >= 0).all(axis=1) & (moved < 1).all(axis=1)
        ok = on_screen & (pts >= 0).all(axis=1) & (pts < 1).all(axis=1)
    a_img, b_img = (source.detail, target.detail) if detail else (source.flat, target.flat)
    a, b = _sample(a_img, pts[ok]), _sample(b_img, moved[ok])
    if a.std() < (1 if detail else 4) or b.std() < (1 if detail else 4):  # nothing to compare
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def _sample(img: np.ndarray, points: np.ndarray) -> np.ndarray:
    x = np.clip((points[:, 0] * FLAT_W).astype(int), 0, FLAT_W - 1)
    y = np.clip((points[:, 1] * FLAT_H).astype(int), 0, FLAT_H - 1)
    return img[y, x].astype(np.float32)


def carry(
    tiles: list[SourceTile], source: Features, target: Features, source_name: str
) -> list[Proposal]:
    """The source's tiles whose own content was found in the target, moved there. A tile cut off
    in the source is carried only where it is cut off again (its full size is unknown)."""
    carried: list[Proposal] = []
    models = movements(source, target)
    support = [
        sum(_inside_count(m.source_points, t.sbox) >= MIN_TILE_INLIERS for t in tiles)
        for m in models
    ]
    for tile in tiles:
        counts = [_inside_count(m.source_points, tile.sbox) for m in models]
        if not counts or max(counts) < MIN_TILE_INLIERS:
            continue
        i = int(np.argmax(counts))
        best = models[i]
        if lookalike(tile.sbox, best.matrix, source, target) < MIN_LOOKALIKE:
            continue
        if lookalike(tile.sbox, best.matrix, source, target, detail=True) < MIN_DETAIL:
            continue
        box, cut = clip(_move(tile.sbox, best.matrix))
        if box is None or box.w * box.h < 0.3 * tile.sbox.w * tile.sbox.h:
            continue
        if support[i] < 2 or (tile.partial and not cut):
            # One tile's own movement (it may have changed size), or cut off there but not
            # here: keep only the title, for a tile found another way.
            carried.append(
                Proposal(box, "title-only", False, tile.imdb_id, tile.title, source_name)
            )
            continue
        carried.append(
            Proposal(box, "carried", cut or tile.partial, tile.imdb_id, tile.title, source_name)
        )
    return carried


# ------------------------------------------------------------------ 3. grid


@dataclass(frozen=True, slots=True)
class Row:
    top: float
    height: float
    width: float  # the row's tile width
    pitch: float | None  # distance between tile starts; None when unknown
    phase: float  # a tile starts at phase + k * pitch
    tiles: tuple[SBox, ...]  # tiles of the row's size and spacing (others are left out)


EDGE = 0.01  # a box this close to the screen's edge is cut off by it
SIZE_TOLERANCE = 0.1  # tiles of one row differ in width by at most this fraction
PITCH_TOLERANCE = 0.06  # a gap between tile starts is a whole number of pitches, within this
# A grid slot must be at least this busy (std of brightness) relative to its row's tiles.
TEXTURE_FLOOR = 0.0


def _same_row(a: SBox, b: SBox) -> bool:
    shared = max(0.0, min(a.bottom, b.bottom) - max(a.y, b.y))
    return shared >= 0.6 * min(a.h, b.h)


def _full_width(box: SBox) -> bool:
    return box.x > EDGE and box.right < 1 - EDGE


def _full_height(box: SBox) -> bool:
    return box.y > EDGE and box.bottom < 1 - EDGE


def rows_of(boxes: list[SBox]) -> list[Row]:
    """Group tiles into rows (they share most of their height), and measure each row from its
    tiles of a common width: a row's pitch is known only when two or more of them are spaced
    whole pitches apart. Boxes of another size (the focused card, details inside it) stay out."""
    groups: list[list[SBox]] = []
    for box in sorted(boxes, key=lambda b: b.h, reverse=True):  # whole tiles seed the rows
        for group in groups:
            if _same_row(box, group[0]):
                group.append(box)
                break
        else:
            groups.append([box])
    rows: list[Row] = []
    for group in groups:
        widths = [b.w for b in group if _full_width(b)]
        if not widths:
            continue
        # The most common width: the one most other tiles of the row agree with.
        width = max(widths, key=lambda w: sum(abs(o - w) <= SIZE_TOLERANCE * w for o in widths))
        same = [b for b in group if _full_width(b) and abs(b.w - width) <= SIZE_TOLERANCE * width]
        width = median(b.w for b in same)
        heights = [b.h for b in same if _full_height(b)] or [b.h for b in same]
        tops = [b.y for b in same if _full_height(b)] or [b.y for b in same]
        starts = sorted(b.x for b in same)
        rows.append(
            Row(
                top=median(tops),
                height=median(heights),
                width=width,
                pitch=_pitch(starts, width),
                phase=starts[0],
                tiles=tuple(sorted(same, key=lambda b: b.x)),
            )
        )
    return sorted(rows, key=lambda r: r.top)


def _pitch(starts: list[float], width: float) -> float | None:
    """The spacing of a row: gaps between tile starts are whole multiples of it (missing tiles
    leave double gaps). None unless every gap agrees."""
    gaps = [b - a for a, b in pairwise(starts)]
    if not gaps or min(gaps) < 0.9 * width:
        return None
    unit = min(gaps)
    if unit > 1.6 * width:  # only double gaps seen: no reliable unit
        return None
    pitch = median(g / round(g / unit) for g in gaps)
    if any(abs(g / pitch - round(g / pitch)) > PITCH_TOLERANCE * round(g / pitch) for g in gaps):
        return None
    return pitch


def _texture(flat: MatLike, box: SBox) -> float:
    """How busy the flattened screen is inside a box (std of brightness)."""
    x0, y0 = max(0, int(box.x * FLAT_W)), max(0, int(box.y * FLAT_H))
    x1, y1 = int(box.right * FLAT_W), int(box.bottom * FLAT_H)
    patch = flat[y0:y1, x0:x1]
    return float(patch.std()) if patch.size >= 16 else 0.0


def fill_grid(
    found: list[Proposal], flat: MatLike | None = None, template: list[SBox] | None = None
) -> list[Proposal]:
    """Tiles the rows' spacing predicts but nothing has proposed: gaps, and the row's cut-off
    ends. A row with a single tile borrows the spacing of a row of its width, in this photo or
    in the template (the previous photo's tiles). A slot is kept when at least 35% of it is on
    the screen and, given the image, it is not much plainer than the row's tiles, so a row's
    empty margin isn't filled. (Requiring sharp sides was tried: the tiles detection misses are
    the ones with faint borders, so it rejected most real ones.)"""
    boxes = [p.sbox for p in found if p.source != "title-only"]
    rows = rows_of(boxes)
    template_rows = rows_of(template) if template else []
    added: list[Proposal] = []
    for row in rows:
        pitch = row.pitch
        if pitch is None:
            similar = [
                r.pitch
                for r in [*rows, *template_rows]
                if r.pitch is not None and abs(r.width - row.width) <= SIZE_TOLERANCE * row.width
            ]
            if not similar:
                continue
            pitch = similar[0]
        floor = None
        if flat is not None and TEXTURE_FLOOR > 0:
            floor = TEXTURE_FLOOR * median(_texture(flat, b) for b in row.tiles)
        first = row.phase - pitch * int((row.phase + row.width) / pitch + 1)
        k = 0
        while (x := first + k * pitch) < 1.0:
            k += 1
            box, cut = clip(SBox(x, row.top, row.width, row.height))
            if box is None or box.w < 0.35 * row.width or box.h < 0.35 * row.height:
                continue
            if _covered(box, [*found, *added]):
                continue
            if floor is not None and _texture(flat, box) < floor:  # type: ignore[arg-type]
                continue
            added.append(Proposal(box, "grid", cut))
    return added


# ------------------------------------------------------------------ all together


@dataclass(frozen=True, slots=True)
class Labelled:
    """A labelled photo of the same capture, to carry tiles from."""

    name: str
    features: Features
    tiles: list[SourceTile]


def propose(
    image: bytes,
    corners: Quad,
    target: Features | None = None,
    labelled: list[Labelled] | None = None,
    template: list[SBox] | None = None,
    detect: bool = True,
) -> list[Proposal]:
    """Carried, then detected, then grid tiles; titles of carried tiles (and of cut-off ones that
    only matched in part) go to the tile they land on."""
    flat = flatten(image, corners)
    target = target or features(flat)
    carried: list[Proposal] = []
    titles: list[Proposal] = []
    for source in labelled or []:
        for p in carry(source.tiles, source.features, target, source.name):
            if p.source == "title-only":
                titles.append(p)
            elif not _covered(p.sbox, carried):
                carried.append(p)
    found = list(carried)
    if detect:
        for tile in detect_tiles(image, corners):
            if tile.screen_box is None:
                continue
            b = tile.screen_box
            box = SBox(b.x, b.y, b.w, b.h)
            if not _covered(box, found):
                found.append(Proposal(box, "detected", tile.partial))
    found += fill_grid(found, flat, template)
    return assign_titles(_reading_order(found), titles)


def assign_titles(found: list[Proposal], titles: list[Proposal]) -> list[Proposal]:
    """Titles that matched without their box go to the tile they overlap best (IoU >= 0.5), one
    tile per title and one title per tile, best overlaps first."""
    out = list(found)
    pairs = sorted(
        (
            (iou(t.sbox, p.sbox), i, j)
            for j, t in enumerate(titles)
            for i, p in enumerate(out)
            if t.imdb_id and p.imdb_id is None
        ),
        reverse=True,
    )
    used_tiles: set[int] = set()
    used_titles: set[str] = {p.imdb_id for p in out if p.imdb_id}
    for overlap, i, j in pairs:
        t = titles[j]
        if overlap < 0.5:
            break
        if t.imdb_id is None or i in used_tiles or t.imdb_id in used_titles:
            continue
        out[i] = replace(out[i], imdb_id=t.imdb_id, title=t.title, carried_from=t.carried_from)
        used_tiles.add(i)
        used_titles.add(t.imdb_id)
    return out


def _reading_order(found: list[Proposal]) -> list[Proposal]:
    rows: list[list[Proposal]] = []
    for p in sorted(found, key=lambda p: p.sbox.y + p.sbox.h / 2):
        if rows and _same_row(p.sbox, rows[-1][0].sbox):
            rows[-1].append(p)
        else:
            rows.append([p])
    return [p for row in rows for p in sorted(row, key=lambda p: p.sbox.x)]

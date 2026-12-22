"""Crop the photo to the TV before another reader sees it.

The TV fills about a tenth of a phone photo taken from the couch, so a reader that shrinks the
photo (Claude caps images at ~1.15 MP) gets few pixels per title. Cropped to the screen at full
resolution, it needs no shrinking. On 75 Netflix photos (2026-12-22) Haiku found 88.0% of titles
on the crop vs 83.2% on the whole photo, with fewer wrong matches and lower cost. A rough outline
is enough: the crop to the detected screen scored within a point of the crop to the labelled one.
When no screen is found, the whole photo is read.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass, replace

from PIL import Image, ImageOps

from kibitz.adapters.screen_detect import Quad, ScreenGuess, detect_screen
from kibitz.domain.recognition import Box, TextReading
from kibitz.ports import TextReader

MARGIN = 0.03  # of the screen's width/height on each side: keeps titles cut by a rough outline
JPEG_QUALITY = 93


@dataclass(frozen=True, slots=True)
class Crop:
    jpeg: bytes
    frame: Box  # where the crop sits in the photo, as fractions


def crop_to(image: bytes, corners: Quad, margin: float = MARGIN) -> Crop:
    """The upright photo cut to the bounding box of `corners` (fractions), plus a margin."""
    with Image.open(io.BytesIO(image)) as img:
        photo = ImageOps.exif_transpose(img).convert("RGB")
    w, h = photo.size
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    mx, my = (max(xs) - min(xs)) * margin, (max(ys) - min(ys)) * margin
    left, top = max(0, int((min(xs) - mx) * w)), max(0, int((min(ys) - my) * h))
    right, bottom = min(w, int((max(xs) + mx) * w)), min(h, int((max(ys) + my) * h))
    if right <= left or bottom <= top:
        raise ValueError(f"empty crop for corners {corners}")
    out = io.BytesIO()
    photo.crop((left, top, right, bottom)).save(out, "JPEG", quality=JPEG_QUALITY)
    frame = Box(x=left / w, y=top / h, w=(right - left) / w, h=(bottom - top) / h)
    return Crop(jpeg=out.getvalue(), frame=frame)


def to_photo(box: Box, frame: Box) -> Box:
    """A box in the crop's fractions, as fractions of the whole photo."""
    x, y = frame.x + box.x * frame.w, frame.y + box.y * frame.h
    return Box(
        x=min(1.0, x),
        y=min(1.0, y),
        w=min(1.0 - x, box.w * frame.w),
        h=min(1.0 - y, box.h * frame.h),
    )


class ScreenCropReader:
    """A `TextReader` that reads the screen only: finds it, crops to it, maps boxes back."""

    def __init__(
        self,
        inner: TextReader,
        find_screen: Callable[[bytes], ScreenGuess | None] = detect_screen,
        margin: float = MARGIN,
    ) -> None:
        self._inner = inner
        self._find_screen = find_screen
        self._margin = margin

    def read(self, image: bytes) -> TextReading:
        screen = self._find_screen(image)
        if screen is None:
            return self._inner.read(image)
        crop = crop_to(image, screen.corners, self._margin)
        reading = self._inner.read(crop.jpeg)
        regions = tuple(
            replace(r, box=to_photo(r.box, crop.frame)) if r.box is not None else r
            for r in reading.regions
        )
        return replace(reading, regions=regions)

"""What every Claude-based title reader shares: the prompt, the output schema, image sizing and
turning Claude's pixel boxes into 0-1 fractions.

Used by the Claude Code CLI reader (development, on a Claude subscription) and, later, by an
Anthropic API reader (deployment, with its own credentials): only the transport differs.

Coordinates follow the vision guide: send the image at the size Claude processes it (no silent
server-side resize), state that size in the prompt, ask for absolute pixels, and normalise in
our own code. Claude does poorly with normalised coordinates.
"""

import io
import math
from dataclasses import dataclass
from typing import Any

from kibitz.domain.models import TitleKind
from kibitz.domain.recognition import Box, TextRegion

DEFAULT_MODEL = "claude-opus-5-5"

# High-resolution tier (Claude 4.7 and later): images are resized to fit both limits.
MAX_EDGE = 2576
MAX_VISUAL_TOKENS = 4784

SYSTEM_PROMPT = (
    "You read movie and TV show titles off photos of TV screens for a ratings app. "
    "Report only titles that are actually on screen; a wrong title is worse than a missing one. "
    "Answer only with the requested structured output."
)

# Many titles share a name (Love, the 2015 film and the 2016 series), so the lookup takes a year
# and a kind as hints. What the screen prints is kept apart from what Claude recognises, so the
# two sources can be scored separately (`hints` decides which to use; ADR 0009).
HINTS_PROMPT = (
    "Many titles share a name, so also give, only when you can: shown_year and shown_kind, the "
    "release year and whether it is a movie or a series, only if printed on screen for that "
    "title (for example 'Show', 'Movie', '3 Seasons', '2018'); and known_year and known_kind, "
    "the original release year and kind of the title, if you recognise this specific title (from "
    "its artwork, cast or context). Omit any you are not sure of."
)

USER_PROMPT = (
    "The image at {path} is a photo of a TV showing a streaming service. It is {width}x{height} "
    "pixels. List every movie or TV show title visible on the screen, written as it appears "
    "(including stylised title art on posters and tiles). Skip menus, buttons, row headers, "
    "badges, ratings, years and episode labels. For each title give your confidence from 0 to 1 "
    "that you read it correctly, and its bounding box in absolute pixel coordinates of this "
    "image: x1,y1 top-left and x2,y2 bottom-right. " + HINTS_PROMPT + " If no title is "
    "readable, return an empty list."
)

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "titles": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "confidence": {"type": "number"},
                    "shown_year": {"type": "integer"},
                    "shown_kind": {"type": "string", "enum": ["movie", "series"]},
                    "known_year": {"type": "integer"},
                    "known_kind": {"type": "string", "enum": ["movie", "series"]},
                    "box": {
                        "type": "object",
                        "properties": {
                            "x1": {"type": "number"},
                            "y1": {"type": "number"},
                            "x2": {"type": "number"},
                            "y2": {"type": "number"},
                        },
                        "required": ["x1", "y1", "x2", "y2"],
                    },
                },
                "required": ["text", "confidence"],
            },
        }
    },
    "required": ["titles"],
}


class ClaudeReadError(Exception):
    """Claude couldn't read the frame (process failure, refusal, malformed output)."""


def resized_size(
    width: int, height: int, max_edge: int = MAX_EDGE, max_tokens: int = MAX_VISUAL_TOKENS
) -> tuple[int, int]:
    """The size Claude resizes an image to (from the vision guide; keep Python's round())."""

    def fits(w: int, h: int) -> bool:
        return (
            math.ceil(w / 28) * 28 <= max_edge
            and math.ceil(h / 28) * 28 <= max_edge
            and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens
        )

    if fits(width, height):
        return width, height
    if height > width:
        h, w = resized_size(height, width, max_edge, max_tokens)
        return w, h
    aspect = width / height
    lo, hi = 1, width  # lo always fits; hi never fits
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


@dataclass(frozen=True, slots=True)
class PreparedImage:
    jpeg: bytes
    width: int
    height: int


def prepare_image(image: bytes) -> PreparedImage:
    """Upright RGB JPEG at exactly the size Claude processes, so its pixel boxes match ours."""
    from PIL import Image, ImageOps, UnidentifiedImageError  # ocr dependency group

    from kibitz.domain.errors import InvalidImageError

    try:
        with Image.open(io.BytesIO(image)) as img:
            rgb = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidImageError("The image could not be decoded (JPEG, PNG or WebP).") from exc
    width, height = resized_size(*rgb.size)
    if (width, height) != rgb.size:
        rgb = rgb.resize((width, height), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    rgb.save(buffer, "JPEG", quality=90)
    return PreparedImage(buffer.getvalue(), width, height)


def to_regions(output: Any, width: int, height: int) -> tuple[TextRegion, ...]:
    """Validate Claude's structured output and convert pixel boxes to 0-1 fractions."""
    if not isinstance(output, dict) or not isinstance(output.get("titles"), list):
        raise ClaudeReadError(f"unexpected output shape: {str(output)[:200]}")
    regions: list[TextRegion] = []
    for item in output["titles"]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        try:
            confidence = min(1.0, max(0.0, float(item.get("confidence", 0.0))))
        except (TypeError, ValueError):
            confidence = 0.0
        year, kind = hints(item)
        box = _box(item.get("box"), width, height)
        regions.append(TextRegion(text, round(confidence, 3), box, year, kind))
    return tuple(regions)


def hints(
    item: dict[str, Any],
    year_sources: tuple[str, ...] = ("shown",),
    kind_sources: tuple[str, ...] = ("shown", "known"),
) -> tuple[int | None, TitleKind | None]:
    """The year and kind hints from one item: the first valid value from each source list.

    By default the year comes only from the screen: Claude's remembered years are wrong for
    releases newer than its training data, and a wrong year rejects the right title. Its
    movie-or-series call is reliable, so the kind may come from either.
    """
    year: int | None = None
    kind: TitleKind | None = None
    for source in year_sources:
        raw = item.get(f"{source}_year")
        if isinstance(raw, int) and 1880 <= raw <= 2100:
            year = raw
            break
    for source in kind_sources:
        raw = item.get(f"{source}_kind")
        if raw in ("movie", "series"):
            kind = raw
            break
    return year, kind


def _box(raw: Any, width: int, height: int) -> Box | None:
    if not isinstance(raw, dict):
        return None
    try:
        x1, y1, x2, y2 = (float(raw[k]) for k in ("x1", "y1", "x2", "y2"))
    except (KeyError, TypeError, ValueError):
        return None
    left, right = sorted((min(max(x1, 0.0), width), min(max(x2, 0.0), width)))
    top, bottom = sorted((min(max(y1, 0.0), height), min(max(y2, 0.0), height)))
    if right - left < 1 or bottom - top < 1:
        return None
    return Box(
        x=round(left / width, 4),
        y=round(top / height, 4),
        w=round((right - left) / width, 4),
        h=round((bottom - top) / height, 4),
    )

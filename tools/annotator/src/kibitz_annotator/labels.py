"""Label schema v2: what the annotator reads and writes, one JSON sidecar per photo.

Backward compatible with the evaluation harness (backend/src/kibitz/adapters/folder_dataset.py):
it reads `service` and `titles[].imdb_id` and ignores everything else.

    {
      "schema_version": 2,
      "service": "netflix",
      "notes": "lamp glare top-left",
      "screen": {"corners": [[0.08, 0.12], [0.93, 0.10], [0.95, 0.88], [0.06, 0.90]]},
      "titles": [
        {"imdb_id": "tt4574334", "title": "Stranger Things",
         "box": {"x": 0.12, "y": 0.41, "w": 0.18, "h": 0.06}}
      ],
      "unidentified": [{"box": {"x": 0.5, "y": 0.4, "w": 0.18, "h": 0.06}, "note": "too blurry"}],
      "updated_at": "2026-12-12T10:30:00+00:00"
    }

All coordinates are fractions of the (upright) photo, origin top-left. Screen corners are in
order top-left, top-right, bottom-right, bottom-left. Unidentified tiles keep their boxes for
training a tile detector without counting in title precision/recall.
"""

import json
import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

Fraction = Annotated[float, Field(ge=0.0, le=1.0)]
SERVICES = ("netflix", "prime", "disney", "max", "hulu", "apple", "paramount", "peacock", "other")


class BoxLabel(BaseModel):
    x: Fraction
    y: Fraction
    w: Fraction
    h: Fraction

    @model_validator(mode="after")
    def _inside_frame(self) -> "BoxLabel":
        if self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError("box extends past the edge of the photo")
        if self.w <= 0 or self.h <= 0:
            raise ValueError("box has no area")
        return self


class ScreenLabel(BaseModel):
    corners: Annotated[list[tuple[Fraction, Fraction]], Field(min_length=4, max_length=4)]


class TitleLabel(BaseModel):
    imdb_id: Annotated[str, Field(pattern=r"^tt\d{7,9}$")]
    title: str
    box: BoxLabel | None = None
    partial: bool = False  # cut off by the screen's edge (e.g. the next row peeking in)
    # The tile as fractions of the flattened screen (0,0 = the screen's top-left corner): drawn
    # there when the screen is set, so it stays put relative to the TV from photo to photo.
    screen_box: BoxLabel | None = None


class TileLabel(BaseModel):
    box: BoxLabel
    note: str = ""
    partial: bool = False
    screen_box: BoxLabel | None = None


class Label(BaseModel):
    schema_version: int = 2
    service: str = "other"
    notes: str = ""
    screen: ScreenLabel | None = None
    titles: list[TitleLabel] = Field(default_factory=list[TitleLabel])
    unidentified: list[TileLabel] = Field(default_factory=list[TileLabel])
    updated_at: str | None = None


def label_path(image: Path) -> Path:
    return image.with_suffix(".json")


def load_label(image: Path) -> Label:
    """The photo's label, or an empty one if it hasn't been labelled yet."""
    path = label_path(image)
    if not path.is_file():
        return Label()
    return Label.model_validate(json.loads(path.read_text(encoding="utf-8")))


_locks: dict[Path, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(path, threading.Lock())


def save_label(image: Path, label: Label) -> Label:
    """Write atomically (temp file + rename), stamping updated_at.

    Two saves of the same photo can arrive together (the save on changing photo, and Cmd+S), and
    the server handles requests in parallel threads: each write gets its own temp file, and
    writes to one label take turns, so the last one to arrive wins and none fails."""
    stamped = label.model_copy(
        update={"updated_at": datetime.now(UTC).isoformat(timespec="seconds")}
    )
    path = label_path(image)
    text = stamped.model_dump_json(indent=2, exclude_none=True) + "\n"
    with _lock_for(path):
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            Path(tmp).replace(path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return stamped

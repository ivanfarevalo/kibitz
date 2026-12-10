"""LabeledDataset over a folder of frames with JSON sidecar labels (format: lab/README.md).

lab/data/screens/2026-12-01-netflix-home-01.jpg
lab/data/screens/2026-12-01-netflix-home-01.json
  {"service": "netflix", "device": "iphone", "notes": "...",
   "titles": [{"imdb_id": "tt0903747", "title": "Breaking Bad"}]}
"""

import json
import re
from collections.abc import Iterator
from pathlib import Path

from kibitz.domain.evaluation import LabeledSample

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
_IMDB_ID = re.compile(r"^tt\d{7,9}$")


class DatasetError(Exception):
    """A frame or label is missing or malformed. The message names the file."""


def parse_label(path: Path) -> LabeledSample:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetError(f"{path.name}: invalid JSON ({exc.msg}, line {exc.lineno})") from exc
    if not isinstance(raw, dict):
        raise DatasetError(f"{path.name}: expected a JSON object")
    service = raw.get("service")
    titles = raw.get("titles")
    if not isinstance(service, str) or not service:
        raise DatasetError(f'{path.name}: "service" must be a non-empty string')
    if not isinstance(titles, list):
        raise DatasetError(f'{path.name}: "titles" must be a list (may be empty)')
    expected: set[str] = set()
    for i, entry in enumerate(titles):
        imdb_id = entry.get("imdb_id") if isinstance(entry, dict) else None
        if not isinstance(imdb_id, str) or not _IMDB_ID.match(imdb_id):
            raise DatasetError(f'{path.name}: titles[{i}] needs an "imdb_id" like "tt0903747"')
        expected.add(imdb_id)
    notes = raw.get("notes", "")
    return LabeledSample(
        name=path.stem,
        service=service.lower(),
        expected=frozenset(expected),
        notes=notes if isinstance(notes, str) else "",
    )


class FolderDataset:
    """Every image in `root` that has a same-named .json label, in name order."""

    def __init__(self, root: Path) -> None:
        if not root.is_dir():
            raise DatasetError(f"dataset folder not found: {root}")
        self.root = root

    def images(self) -> list[Path]:
        return sorted(p for p in self.root.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)

    def unlabelled(self) -> list[Path]:
        """Images without a label: skipped by `samples()`, reported so they aren't forgotten."""
        return [p for p in self.images() if not p.with_suffix(".json").is_file()]

    def samples(self) -> Iterator[tuple[LabeledSample, bytes]]:
        for image in self.images():
            label = image.with_suffix(".json")
            if label.is_file():
                yield parse_label(label), image.read_bytes()

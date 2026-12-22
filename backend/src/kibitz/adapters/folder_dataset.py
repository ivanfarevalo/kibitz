"""LabeledDataset over a folder of frames with JSON sidecar labels (format: lab/README.md).

<lab>/data/screens/netflix/2026-12-01-001.jpg
<lab>/data/screens/netflix/2026-12-01-001.json
  {"service": "netflix", "device": "iphone", "notes": "...",
   "titles": [{"imdb_id": "tt0903747", "title": "Breaking Bad"}]}

Subfolders are searched too; a sample's name is its path without the extension
("netflix/2026-12-01-001").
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


def parse_label(path: Path, name: str | None = None) -> LabeledSample:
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
        name=name or path.stem,
        service=service.lower(),
        expected=frozenset(expected),
        notes=notes if isinstance(notes, str) else "",
    )


class FolderDataset:
    """Every image under `root` (subfolders too) with a same-named .json label, in name order."""

    def __init__(self, root: Path) -> None:
        if not root.is_dir():
            raise DatasetError(f"dataset folder not found: {root}")
        self.root = root

    def images(self) -> list[Path]:
        found = (
            p
            for p in self.root.rglob("*")
            if p.is_file()
            and p.suffix.lower() in IMAGE_SUFFIXES
            and not any(part.startswith(".") for part in p.relative_to(self.root).parts)
        )
        return sorted(found, key=lambda p: p.relative_to(self.root).as_posix())

    def name(self, image: Path) -> str:
        """The sample's name: its path under root without the extension."""
        return image.relative_to(self.root).with_suffix("").as_posix()

    def unlabelled(self) -> list[Path]:
        """Images without a label: skipped by `samples()`, reported so they aren't forgotten."""
        return [p for p in self.images() if not p.with_suffix(".json").is_file()]

    def validate(self) -> int:
        """Parse every label without reading images; the number of labelled frames. Lets a
        long (possibly paid) run fail on a broken label before it starts."""
        labels = [p.with_suffix(".json") for p in self.images()]
        return len([parse_label(label) for label in labels if label.is_file()])

    def samples(self) -> Iterator[tuple[LabeledSample, bytes]]:
        for image in self.images():
            label = image.with_suffix(".json")
            if label.is_file():
                yield parse_label(label, self.name(image)), image.read_bytes()

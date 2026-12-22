import gzip
import io
from pathlib import Path

import pytest

# Imported at collection on purpose: urllib3 (pulled in by RapidOCR) probes IPv6 support by
# opening a local socket when first imported, which pytest-socket would block inside a test.
import urllib3  # noqa: F401
from fastapi.testclient import TestClient
from kibitz.indexing.imdb import BuildConfig, build_index
from PIL import Image, ImageDraw, ImageFont

from kibitz_annotator.app import Config, create_app

N = "\\N"
BASICS = [
    ("tconst", "titleType", "primaryTitle", "originalTitle", "isAdult", "startYear", "endYear", "runtimeMinutes", "genres"),
    ("tt0903747", "tvSeries", "Breaking Bad", "Breaking Bad", "0", "2008", "2013", "49", "Crime,Drama"),
    ("tt4574334", "tvSeries", "Stranger Things", "Stranger Things", "0", "2016", "2025", "51", "Drama,Horror"),
    ("tt5071412", "tvSeries", "Ozark", "Ozark", "0", "2017", "2022", "60", "Crime,Drama"),
    ("tt0482606", "movie", "The Strangers", "The Strangers", "0", "2008", N, "86", "Horror"),
]  # fmt: skip
RATINGS = [
    ("tconst", "averageRating", "numVotes"),
    ("tt0903747", "9.5", "2300000"),
    ("tt4574334", "8.6", "1400000"),
    ("tt5071412", "8.5", "400000"),
    ("tt0482606", "5.8", "150000"),
]
AKAS = [
    ("titleId", "ordering", "title", "region", "language", "types", "attributes", "isOriginalTitle")
]


def _tsv(path: Path, rows: list[tuple[str, ...]]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        f.writelines("\t".join(r) + "\n" for r in rows)


@pytest.fixture(autouse=True)
def _isolated_lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never touch the developer's real lab, even when `.env` sets LAB_DIR."""
    monkeypatch.setenv("LAB_DIR", str(tmp_path / "isolated-lab"))


@pytest.fixture(scope="session")
def index_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("index")
    raw = root / "raw"
    raw.mkdir()
    _tsv(raw / "title.basics.tsv.gz", BASICS)
    _tsv(raw / "title.ratings.tsv.gz", RATINGS)
    _tsv(raw / "title.akas.tsv.gz", AKAS)
    out = root / "imdb.db"
    build_index(
        BuildConfig(raw_dir=raw, out_path=out, min_titles=1, required_ids=(), download=False)
    )
    return out


def render(lines: list[tuple[str, tuple[int, int]]], size: tuple[int, int] = (1000, 500)) -> bytes:
    """Light text on a dark background (like a streaming UI), as JPEG bytes."""
    image = Image.new("RGB", size, (20, 20, 24))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=52)
    for text, xy in lines:
        draw.text(xy, text, fill=(240, 240, 240), font=font)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


@pytest.fixture
def screens(tmp_path: Path) -> Path:
    folder = tmp_path / "screens"
    folder.mkdir()
    (folder / "2026-12-12-001.jpg").write_bytes(
        render([("BREAKING BAD", (60, 80)), ("Ozark", (600, 300))])
    )
    (folder / "2026-12-12-002.jpg").write_bytes(render([("Continue Watching", (60, 80))]))
    return folder


@pytest.fixture
def client(screens: Path, tmp_path: Path, index_path: Path) -> TestClient:
    config = Config(screens=screens, inbox=tmp_path / "inbox", index_path=index_path)
    return TestClient(create_app(config))

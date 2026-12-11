"""Photo import and cropping.

Phone photos arrive as HEIC or JPEG, often stored sideways with the rotation in EXIF, and
carrying metadata such as GPS location. `import_inbox` turns each one into an upright JPEG with
no metadata, at most 4096 px on the long edge, named by the date it was taken. Originals are
moved to inbox/imported/, never deleted.

Folders are kept: inbox/netflix/IMG_1206.HEIC becomes screens/netflix/2026-12-10-001.jpg (and
moves to inbox/imported/netflix/). A photo's name is its path under screens/, with forward
slashes: "netflix/2026-12-10-001.jpg".
"""

import io
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pillow_heif
from kibitz.domain.recognition import Box
from PIL import Image, ImageOps

pillow_heif.register_heif_opener()  # lets Pillow open .heic/.heif

INBOX_SUFFIXES = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
# A TV across the room fills under half a phone photo's width: keep enough pixels for small tile
# text (experiments can downsample later; they can't get detail back).
MAX_EDGE = 4096
JPEG_QUALITY = 90
_DATETIME_ORIGINAL = 0x9003  # EXIF tag
_EXIF_IFD = 0x8769


@dataclass(frozen=True, slots=True)
class ImportResult:
    imported: list[str]
    skipped: list[str]  # not an image Pillow can open


def _visible(path: Path, root: Path) -> bool:
    return not any(part.startswith(".") for part in path.relative_to(root).parts)


def list_images(screens: Path) -> list[Path]:
    """Every photo under screens/, in subfolders too, sorted by name (folder, then date)."""
    if not screens.is_dir():
        return []
    found = (p for p in screens.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
    return sorted((p for p in found if _visible(p, screens)), key=lambda p: image_name(screens, p))


def image_name(screens: Path, image: Path) -> str:
    """The photo's name: its path under screens/, e.g. "netflix/2026-12-10-001.jpg"."""
    return image.relative_to(screens).as_posix()


def folder_of(name: str) -> str:
    """Top folder of a photo name ("netflix" for "netflix/2026-12-10-001.jpg"), or ""."""
    return name.split("/", 1)[0] if "/" in name else ""


def _taken_on(img: Image.Image, fallback: Path) -> str:
    exif = img.getexif()
    raw = exif.get_ifd(_EXIF_IFD).get(_DATETIME_ORIGINAL) or exif.get(0x0132)  # DateTime
    if isinstance(raw, str):
        try:
            return datetime.strptime(raw.strip(), "%Y:%m:%d %H:%M:%S").date().isoformat()
        except ValueError:
            pass
    return datetime.fromtimestamp(fallback.stat().st_mtime, tz=UTC).date().isoformat()


def _next_name(screens: Path, day: str) -> Path:
    n = 1
    while (screens / f"{day}-{n:03d}.jpg").exists():
        n += 1
    return screens / f"{day}-{n:03d}.jpg"


def normalize_photo(img: Image.Image, max_edge: int = MAX_EDGE) -> Image.Image:
    """Upright (EXIF rotation applied), RGB, long edge at most max_edge, no metadata kept."""
    upright = ImageOps.exif_transpose(img)
    rgb = upright.convert("RGB")
    rgb.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", rgb.size)
    clean.paste(rgb)  # a fresh image carries no EXIF/GPS/ICC metadata
    return clean


def _inbox_photos(inbox: Path) -> list[Path]:
    """Photos in the inbox and its subfolders, except imported/ and hidden folders."""
    done = inbox / "imported"
    return sorted(
        p
        for p in inbox.rglob("*")
        if p.is_file()
        and p.suffix.lower() in INBOX_SUFFIXES
        and done not in p.parents
        and _visible(p, inbox)
    )


def import_inbox(inbox: Path, screens: Path, max_edge: int = MAX_EDGE) -> ImportResult:
    screens.mkdir(parents=True, exist_ok=True)
    done = inbox / "imported"
    imported: list[str] = []
    skipped: list[str] = []
    if not inbox.is_dir():
        return ImportResult(imported, skipped)
    for source in _inbox_photos(inbox):
        folder = source.parent.relative_to(inbox)  # Path(".") at the top of the inbox
        try:
            with Image.open(source) as img:
                day = _taken_on(img, source)
                photo = normalize_photo(img, max_edge)
        except (OSError, ValueError):
            skipped.append((folder / source.name).as_posix())
            continue
        (screens / folder).mkdir(parents=True, exist_ok=True)
        target = _next_name(screens / folder, day)
        photo.save(target, "JPEG", quality=JPEG_QUALITY, optimize=True)
        (done / folder).mkdir(parents=True, exist_ok=True)
        source.replace(done / folder / source.name)
        imported.append(image_name(screens, target))
    return ImportResult(imported, skipped)


def crop(image: bytes, box: Box, pad: float = 0.04, min_height: int = 96) -> bytes:
    """The box's region (with a little padding), upscaled if small, as PNG bytes for OCR."""
    with Image.open(io.BytesIO(image)) as img:
        width, height = img.size
        left = max(0.0, box.x - pad * box.w) * width
        top = max(0.0, box.y - pad * box.h) * height
        right = min(1.0, box.x + box.w * (1 + pad)) * width
        bottom = min(1.0, box.y + box.h * (1 + pad)) * height
        region = img.convert("RGB").crop((round(left), round(top), round(right), round(bottom)))
    if region.height < min_height:
        scale = min_height / max(region.height, 1)
        region = region.resize(
            (max(1, round(region.width * scale)), min_height), Image.Resampling.LANCZOS
        )
    buffer = io.BytesIO()
    region.save(buffer, "PNG")
    return buffer.getvalue()

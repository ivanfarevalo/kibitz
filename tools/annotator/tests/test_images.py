import io
import json
import os
from pathlib import Path

import pytest
from kibitz.domain.recognition import Box
from PIL import Image

from kibitz_annotator.images import (
    camera_path,
    crop,
    folder_of,
    image_name,
    import_inbox,
    list_images,
)

ORIENTATION = 0x0112
EXIF_IFD = 0x8769
GPS_IFD = 0x8825
DATETIME_ORIGINAL = 0x9003


def phone_jpeg(path: Path, size: tuple[int, int] = (4000, 3000), rotate: bool = True) -> None:
    """A photo stored sideways with EXIF orientation 6 (rotate 90 deg CW), a date and GPS."""
    img = Image.new("RGB", size, (30, 30, 30))
    img.paste((200, 50, 50), (0, 0, size[0] // 4, size[1] // 4))  # red block top-left
    exif = img.getexif()
    if rotate:
        exif[ORIENTATION] = 6
    exif.get_ifd(EXIF_IFD)[DATETIME_ORIGINAL] = "2026:12:11 20:15:00"
    exif.get_ifd(GPS_IFD)[2] = (37.0, 46.0, 30.0)  # GPSLatitude
    exif[0x010F], exif[0x0110] = "Apple", "iPhone 16 Plus"  # Make, Model
    exif[0xA431] = "F2LXK0000000"  # BodySerialNumber: must not be kept
    sub = exif.get_ifd(EXIF_IFD)
    sub[0xA405] = 52  # FocalLengthIn35mmFilm (2x)
    sub[0x829A] = 1 / 30  # ExposureTime
    sub[0x8827] = 500  # ISO
    img.save(path, "JPEG", exif=exif.tobytes())


def test_import_makes_upright_metadata_free_jpegs(tmp_path: Path) -> None:
    inbox, screens = tmp_path / "inbox", tmp_path / "screens"
    inbox.mkdir()
    phone_jpeg(inbox / "IMG_0001.JPG")
    phone_jpeg(inbox / "IMG_0002.JPG", rotate=False)
    (inbox / "notes.txt").write_text("not a photo")

    result = import_inbox(inbox, screens, max_edge=2048)  # a small cap keeps the test fast

    assert result.imported == ["2026-12-11-001.jpg", "2026-12-11-002.jpg"]
    with Image.open(screens / "2026-12-11-001.jpg") as out:
        assert out.size == (1536, 2048)  # rotated upright, long edge capped
        exif = out.getexif()
        assert ORIENTATION not in exif
        assert not exif.get_ifd(GPS_IFD)  # location stripped
    with Image.open(screens / "2026-12-11-002.jpg") as out:
        assert out.size == (2048, 1536)
    # Originals are kept, moved out of the way; non-images are left alone.
    assert sorted(p.name for p in (inbox / "imported").iterdir()) == [
        "IMG_0001.JPG",
        "IMG_0002.JPG",
    ]
    assert (inbox / "notes.txt").exists()
    assert [p.name for p in list_images(screens)] == result.imported


def test_import_heic(tmp_path: Path) -> None:
    inbox, screens = tmp_path / "inbox", tmp_path / "screens"
    inbox.mkdir()
    try:
        Image.new("RGB", (800, 600), (10, 120, 200)).save(inbox / "IMG_0003.HEIC", "HEIF")
    except (KeyError, OSError, ValueError) as exc:  # no HEIF encoder in this build
        pytest.skip(f"cannot write HEIC here: {exc}")
    os.utime(inbox / "IMG_0003.HEIC", (1_765_000_000, 1_765_000_000))  # 2025-12-06 UTC
    result = import_inbox(inbox, screens)
    assert len(result.imported) == 1
    with Image.open(screens / result.imported[0]) as out:
        assert out.format == "JPEG"
        assert out.size == (800, 600)


def test_unreadable_files_are_skipped(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "broken.jpg").write_bytes(b"not really a jpeg")
    result = import_inbox(inbox, tmp_path / "screens")
    assert result.skipped == ["broken.jpg"]
    assert (inbox / "broken.jpg").exists()


def test_missing_inbox_imports_nothing(tmp_path: Path) -> None:
    assert import_inbox(tmp_path / "nope", tmp_path / "screens").imported == []


def test_crop_pads_and_upscales_small_regions() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (1000, 500)).save(buffer, "PNG")
    region = crop(buffer.getvalue(), Box(0.1, 0.1, 0.2, 0.04))
    with Image.open(io.BytesIO(region)) as img:
        assert img.height == 96  # 20 px tall + padding, upscaled to the OCR minimum
        assert img.width > 200


def test_import_keeps_folders(tmp_path: Path) -> None:
    inbox, screens = tmp_path / "inbox", tmp_path / "screens"
    (inbox / "netflix").mkdir(parents=True)
    (inbox / ".hidden").mkdir()
    phone_jpeg(inbox / "netflix" / "IMG_0001.JPG")
    phone_jpeg(inbox / "netflix" / "IMG_0002.JPG")
    phone_jpeg(inbox / "IMG_0003.JPG")
    phone_jpeg(inbox / ".hidden" / "IMG_0004.JPG")

    result = import_inbox(inbox, screens)

    assert result.imported == [
        "2026-12-11-001.jpg",
        "netflix/2026-12-11-001.jpg",
        "netflix/2026-12-11-002.jpg",
    ]
    assert (inbox / "imported" / "netflix" / "IMG_0001.JPG").exists()
    assert (inbox / "imported" / "IMG_0003.JPG").exists()
    assert (inbox / ".hidden" / "IMG_0004.JPG").exists()  # hidden folders are left alone
    assert [image_name(screens, p) for p in list_images(screens)] == result.imported
    assert folder_of("netflix/2026-12-11-001.jpg") == "netflix"
    assert folder_of("2026-12-11-001.jpg") == ""
    # A second run finds nothing new: imported/ is never re-imported.
    assert import_inbox(inbox, screens).imported == []


def test_import_keeps_only_allow_listed_camera_settings(tmp_path: Path) -> None:
    inbox, screens = tmp_path / "inbox", tmp_path / "screens"
    inbox.mkdir()
    phone_jpeg(inbox / "IMG_0001.JPG")
    import_inbox(inbox, screens, max_edge=1024)
    camera = json.loads(camera_path(screens / "2026-12-11-001.jpg").read_text())
    assert camera == {
        "make": "Apple",
        "model": "iPhone 16 Plus",
        "taken_at": "2026:12:11 20:15:00",
        "focal_length_35mm": 52,
        "exposure_s": pytest.approx(1 / 30, abs=1e-6),
        "iso": 500,
    }
    text = camera_path(screens / "2026-12-11-001.jpg").read_text()
    assert "37" not in text and "F2LXK" not in text  # no GPS, no serial number
    # The camera file is not a label: the photo still counts as unlabelled.
    assert not (screens / "2026-12-11-001.json").exists()
    assert [p.name for p in list_images(screens)] == ["2026-12-11-001.jpg"]


def test_photos_without_exif_get_no_camera_file(tmp_path: Path) -> None:
    inbox, screens = tmp_path / "inbox", tmp_path / "screens"
    inbox.mkdir()
    Image.new("RGB", (64, 48)).save(inbox / "plain.png")
    import_inbox(inbox, screens)
    assert [p.suffix for p in screens.iterdir()] == [".jpg"]

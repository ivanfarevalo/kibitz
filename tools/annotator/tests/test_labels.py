import json
from pathlib import Path

import pytest
from kibitz.adapters.folder_dataset import parse_label
from pydantic import ValidationError

from kibitz_annotator.labels import (
    BoxLabel,
    Label,
    ScreenLabel,
    TileLabel,
    TitleLabel,
    load_label,
    save_label,
)


def full_label() -> Label:
    return Label(
        service="netflix",
        notes="glare",
        screen=ScreenLabel(corners=[(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]),
        titles=[
            TitleLabel(
                imdb_id="tt0903747", title="Breaking Bad", box=BoxLabel(x=0.1, y=0.2, w=0.3, h=0.1)
            )
        ],
        unidentified=[TileLabel(box=BoxLabel(x=0.5, y=0.5, w=0.2, h=0.1), note="blurry")],
    )


def test_missing_label_is_empty(tmp_path: Path) -> None:
    label = load_label(tmp_path / "x.jpg")
    assert label.titles == [] and label.unidentified == [] and label.screen is None


def test_round_trip_and_timestamp(tmp_path: Path) -> None:
    image = tmp_path / "x.jpg"
    saved = save_label(image, full_label())
    assert saved.updated_at is not None
    assert load_label(image) == saved
    assert not (tmp_path / "x.json.tmp").exists()  # written atomically


def test_saved_labels_are_readable_by_the_evaluation_harness(tmp_path: Path) -> None:
    image = tmp_path / "frame.jpg"
    save_label(image, full_label())
    sample = parse_label(image.with_suffix(".json"))
    assert sample.service == "netflix"
    assert sample.expected == {"tt0903747"}  # unidentified tiles don't count as titles


def test_box_must_stay_inside_the_photo() -> None:
    with pytest.raises(ValidationError, match="past the edge"):
        BoxLabel(x=0.8, y=0.1, w=0.3, h=0.1)
    with pytest.raises(ValidationError):
        BoxLabel(x=-0.1, y=0.1, w=0.3, h=0.1)
    with pytest.raises(ValidationError, match="no area"):
        BoxLabel(x=0.1, y=0.1, w=0.0, h=0.1)


def test_screen_needs_four_corners() -> None:
    with pytest.raises(ValidationError):
        ScreenLabel(corners=[(0.1, 0.1), (0.9, 0.1), (0.9, 0.9)])


def test_imdb_id_format() -> None:
    with pytest.raises(ValidationError):
        TitleLabel(imdb_id="0903747", title="Breaking Bad")


def test_v1_labels_without_boxes_still_load(tmp_path: Path) -> None:
    (tmp_path / "old.json").write_text(
        json.dumps({"service": "prime", "titles": [{"imdb_id": "tt5071412", "title": "Ozark"}]})
    )
    label = load_label(tmp_path / "old.jpg")
    assert label.titles[0].box is None


def test_partial_flag_round_trips_and_defaults_to_false(tmp_path: Path) -> None:
    image = tmp_path / "a.jpg"
    image.write_bytes(b"")
    box = {"x": 0.1, "y": 0.8, "w": 0.2, "h": 0.2}
    label = Label.model_validate(
        {
            "titles": [
                {"imdb_id": "tt0903747", "title": "Breaking Bad", "box": box, "partial": True}
            ],
            "unidentified": [{"box": box, "partial": True, "note": "next row"}],
        }
    )
    save_label(image, label)
    loaded = load_label(image)
    assert loaded.titles[0].partial and loaded.unidentified[0].partial
    assert loaded.unidentified[0].note == "next row"
    # Labels saved before the flag existed load as fully visible.
    old = Label.model_validate({"unidentified": [{"box": box}], "titles": []})
    assert old.unidentified[0].partial is False


def test_concurrent_saves_of_one_label_all_succeed(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    image = tmp_path / "a.jpg"
    image.write_bytes(b"")
    labels = [Label(notes=f"save {i}") for i in range(20)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        saved = list(pool.map(lambda label: save_label(image, label), labels))
    assert len(saved) == 20  # none raised
    assert load_label(image).notes.startswith("save ")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.jpg", "a.json"]  # no temp files left

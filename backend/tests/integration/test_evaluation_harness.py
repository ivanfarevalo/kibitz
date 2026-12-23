"""Dataset loading, the evaluation runner and the CLI, end to end on a tiny fake dataset."""

import json
from pathlib import Path

import pytest

from kibitz.adapters.baseline_recognizers import NullRecognizer, OracleRecognizer
from kibitz.adapters.folder_dataset import DatasetError, FolderDataset, parse_label
from kibitz.domain.recognition import Recognition
from kibitz.evaluation.__main__ import main
from kibitz.services.evaluation import evaluate


def add_frame(root: Path, name: str, label: object | None, image: bytes | None = None) -> None:
    (root / f"{name}.jpg").write_bytes(image or f"fake-jpeg-{name}".encode())
    if label is not None:
        text = label if isinstance(label, str) else json.dumps(label)
        (root / f"{name}.json").write_text(text)


@pytest.fixture
def dataset_dir(tmp_path: Path) -> Path:
    root = tmp_path / "screens"
    root.mkdir()
    add_frame(root, "a-netflix", {"service": "Netflix", "titles": [{"imdb_id": "tt0903747"}]})
    add_frame(
        root,
        "b-prime",
        {
            "service": "prime",
            "notes": "glare",
            "titles": [{"imdb_id": "tt4574334"}, {"imdb_id": "tt5071412"}],
        },
    )
    add_frame(root, "c-empty", {"service": "netflix", "titles": []})
    add_frame(root, "d-unlabelled", None)
    return root


# ----------------------------------------------------------------- dataset


def test_dataset_loads_labelled_frames_in_order(dataset_dir: Path) -> None:
    ds = FolderDataset(dataset_dir)
    samples = [s for s, _ in ds.samples()]
    assert [s.name for s in samples] == ["a-netflix", "b-prime", "c-empty"]
    assert samples[0].service == "netflix"  # lower-cased
    assert samples[1].expected == {"tt4574334", "tt5071412"}
    assert samples[1].notes == "glare"
    assert [p.name for p in ds.unlabelled()] == ["d-unlabelled.jpg"]


def test_missing_folder(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="not found"):
        FolderDataset(tmp_path / "nope")


@pytest.mark.parametrize(
    ("label", "message"),
    [
        ("{not json", "invalid JSON"),
        ("[]", "JSON object"),
        ({"titles": []}, '"service"'),
        ({"service": "netflix"}, '"titles"'),
        ({"service": "netflix", "titles": [{"title": "Ozark"}]}, "imdb_id"),
        ({"service": "netflix", "titles": [{"imdb_id": "12345"}]}, "imdb_id"),
    ],
)
def test_bad_labels_name_the_file(tmp_path: Path, label: object, message: str) -> None:
    path = tmp_path / "frame.json"
    path.write_text(label if isinstance(label, str) else json.dumps(label))
    with pytest.raises(DatasetError, match=message) as err:
        parse_label(path)
    assert "frame.json" in str(err.value)


# ----------------------------------------------------------------- runner


def test_oracle_is_perfect_and_null_finds_nothing(dataset_dir: Path) -> None:
    ds = FolderDataset(dataset_dir)
    oracle = evaluate(OracleRecognizer(ds), ds)
    assert all(o.true_positives() == o.sample.expected for o in oracle)
    assert all(not o.false_positives() for o in oracle)
    null = evaluate(NullRecognizer(), ds)
    assert sum(len(o.false_negatives()) for o in null) == 3


def test_runner_times_each_frame_and_records_errors(dataset_dir: Path) -> None:
    ticks = iter([0.0, 0.5, 1.0, 1.25, 2.0, 2.002])

    class Flaky:
        name = "flaky"

        def recognize(self, image: bytes) -> Recognition:
            if b"b-prime" in image:
                raise TimeoutError("vision API timed out")
            return Recognition(titles=(), cost_usd=0.01)

    outcomes = evaluate(Flaky(), FolderDataset(dataset_dir), clock=lambda: next(ticks))
    assert [round(o.latency_ms) for o in outcomes] == [500, 250, 2]
    assert outcomes[1].error == "TimeoutError: vision API timed out"
    assert [o.cost_usd for o in outcomes] == [0.01, 0.0, 0.01]


# ----------------------------------------------------------------- CLI


def test_cli_oracle_writes_a_perfect_report(
    dataset_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    assert main(["--recognizer", "oracle", "--dataset", str(dataset_dir), "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert report["meta"]["recognizer"] == "oracle"
    assert report["meta"]["frames"] == 3
    assert report["meta"]["unlabelled_skipped"] == ["d-unlabelled.jpg"]
    assert report["overall"]["precision"] == 1.0
    assert report["overall"]["recall"] == 1.0
    assert set(report["by_service"]) == {"netflix", "prime"}
    assert len(report["threshold_sweep"]) == 7
    printed = capsys.readouterr().out
    assert "precision 100.0%" in printed
    assert "1 unlabelled skipped" in printed


def test_cli_writes_runs_into_the_named_experiment(
    dataset_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = tmp_path / "lab"
    (lab / "data").mkdir(parents=True)
    (lab / "experiments" / "2026-12-21_x").mkdir(parents=True)
    monkeypatch.setenv("LAB_DIR", str(lab))
    args = ["--recognizer", "oracle", "--dataset", str(dataset_dir)]
    assert main([*args, "--experiment", "2026-12-21_x"]) == 0
    assert len(list((lab / "experiments" / "2026-12-21_x" / "runs").glob("*_oracle.json"))) == 1
    assert main(args) == 0  # no experiment named: scratch, created on demand
    assert len(list((lab / "experiments" / "scratch" / "runs").glob("*_oracle.json"))) == 1


def test_cli_refuses_an_unknown_experiment(
    dataset_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "data").mkdir()
    monkeypatch.setenv("LAB_DIR", str(tmp_path))
    args = ["--recognizer", "oracle", "--dataset", str(dataset_dir), "--experiment", "nope"]
    assert main(args) == 1
    assert "no experiment folder" in capsys.readouterr().err


def test_cli_says_how_to_fix_a_missing_lab(
    dataset_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LAB_DIR", str(tmp_path / "nowhere"))
    assert main(["--recognizer", "oracle", "--dataset", str(dataset_dir)]) == 1
    assert "Set LAB_DIR in .env" in capsys.readouterr().err
    out = tmp_path / "r.json"  # explicit paths need no lab
    assert main(["--recognizer", "oracle", "--dataset", str(dataset_dir), "--out", str(out)]) == 0


def test_cli_dataset_defaults_to_the_shared_lab(
    dataset_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = tmp_path / "lab"
    (lab / "data").mkdir(parents=True)
    (lab / "data" / "screens").symlink_to(dataset_dir)
    monkeypatch.setenv("LAB_DIR", str(lab))
    out = tmp_path / "r.json"
    assert main(["--recognizer", "oracle", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["meta"]["frames"] == 3


def test_cli_null_has_undefined_precision(dataset_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    assert main(["--recognizer", "null", "--dataset", str(dataset_dir), "--out", str(out)]) == 0
    overall = json.loads(out.read_text())["overall"]
    assert overall["precision"] is None
    assert overall["recall"] == 0.0


def test_cli_reports_wrong_matches_for_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "screens"
    root.mkdir()
    add_frame(root, "x", {"service": "netflix", "titles": [{"imdb_id": "tt0000001"}]}, b"same")
    add_frame(root, "y", {"service": "netflix", "titles": [{"imdb_id": "tt0000002"}]}, b"same")
    # Identical images: the oracle answers both with y's label, so frame x gets a wrong title.
    assert (
        main(["--recognizer", "oracle", "--dataset", str(root), "--out", str(tmp_path / "r.json")])
        == 0
    )
    assert "Wrong matches" in capsys.readouterr().out


def test_cli_fails_cleanly_on_empty_or_broken_datasets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["--recognizer", "null", "--dataset", str(empty)]) == 1
    assert "no labelled frames" in capsys.readouterr().err

    broken = tmp_path / "broken"
    broken.mkdir()
    add_frame(broken, "bad", "{oops")
    assert main(["--recognizer", "null", "--dataset", str(broken)]) == 1
    assert "invalid JSON" in capsys.readouterr().err


def test_cli_rapidocr_needs_the_title_index(
    dataset_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "no-index-here"))
    assert main(["--recognizer", "rapidocr", "--dataset", str(dataset_dir)]) == 1
    assert "just build-index" in capsys.readouterr().err


def test_dataset_searches_subfolders(dataset_dir: Path) -> None:
    (dataset_dir / "netflix").mkdir()
    (dataset_dir / ".cache").mkdir()
    add_frame(dataset_dir / "netflix", "2026-12-10-001", {"service": "netflix", "titles": []})
    add_frame(dataset_dir / "netflix", "2026-12-10-002", None)
    add_frame(dataset_dir / ".cache", "hidden", {"service": "netflix", "titles": []})
    ds = FolderDataset(dataset_dir)
    names = [s.name for s, _ in ds.samples()]
    assert names == ["a-netflix", "b-prime", "c-empty", "netflix/2026-12-10-001"]
    assert [ds.name(p) for p in ds.unlabelled()] == ["d-unlabelled", "netflix/2026-12-10-002"]


def test_claude_crop_wraps_the_claude_reader(
    dataset_dir: Path, fixture_data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kibitz.evaluation.__main__ import RECOGNIZERS

    monkeypatch.setenv("DATA_DIR", str(fixture_data_dir))
    monkeypatch.setenv("VISION_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr("kibitz.evaluation.__main__.shutil.which", lambda _: "/usr/bin/claude")
    dataset = FolderDataset(dataset_dir)
    assert RECOGNIZERS["claude-crop"](dataset).name == "claude-crop:claude-haiku-5-5+lookup"
    assert RECOGNIZERS["claude-cli"](dataset).name == "claude-cli:claude-haiku-5-5+lookup"


def test_claude_recognizers_need_the_cli(
    dataset_dir: Path,
    fixture_data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(fixture_data_dir))
    monkeypatch.setattr("kibitz.evaluation.__main__.shutil.which", lambda _: None)
    out = str(dataset_dir.parent / "r.json")
    assert main(["--recognizer", "claude-crop", "--dataset", str(dataset_dir), "--out", out]) == 1
    assert "isn't on PATH" in capsys.readouterr().err


def test_cli_scores_each_capture_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "screens"
    for capture in ("2026-12-10_session", "2026-12-22_all-services"):
        folder = root / "netflix" / capture
        folder.mkdir(parents=True)
        add_frame(folder, "001", {"service": "netflix", "titles": [{"imdb_id": "tt0903747"}]})
        (folder / "001.camera.json").write_text('{"focal_length_35mm": 52}')  # not a label
    out = tmp_path / "r.json"
    assert main(["--recognizer", "oracle", "--dataset", str(root), "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert report["meta"]["frames"] == 2
    assert list(report["by_folder"]) == [
        "netflix/2026-12-10_session",
        "netflix/2026-12-22_all-services",
    ]
    assert "By folder (capture):" in capsys.readouterr().out

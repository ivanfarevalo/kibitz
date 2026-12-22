from pathlib import Path

import pytest

from kibitz_annotator.__main__ import main


def test_refuses_to_start_an_empty_lab(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--no-browser"]) == 1
    assert "Set LAB_DIR in .env" in capsys.readouterr().out


def test_explicit_folders_need_no_lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    served: list[object] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: served.append(kw))
    screens, inbox = tmp_path / "screens", tmp_path / "inbox"
    screens.mkdir()
    args = ["--screens", str(screens), "--inbox", str(inbox), "--no-browser"]
    assert main([*args, "--index", str(tmp_path / "none.db")]) == 0
    assert served and inbox.is_dir()

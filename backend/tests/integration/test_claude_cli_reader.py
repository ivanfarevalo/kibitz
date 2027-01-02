"""ClaudeCliReader with a fake `claude -p` runner (offline), plus one opt-in live test."""

import io
import json
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw, ImageFont

from kibitz.adapters.claude_cli_reader import ClaudeCliReader, clean_env
from kibitz.adapters.claude_vision import ClaudeReadError
from kibitz.domain.recognition import Box


def frame(size: tuple[int, int] = (1000, 500), text: str = "") -> bytes:
    image = Image.new("RGB", size, (20, 20, 24))
    if text:
        ImageDraw.Draw(image).text(
            (60, 80), text, fill="white", font=ImageFont.load_default(size=52)
        )
    buffer = io.BytesIO()
    image.save(buffer, "JPEG")
    return buffer.getvalue()


class FakeClaude:
    """Records the call and answers like `claude -p --output-format json`."""

    def __init__(self, result: dict[str, Any] | str, returncode: int = 0, stderr: str = "") -> None:
        self.result = result
        self.returncode = returncode
        self.stderr = stderr
        self.cmd: list[str] = []
        self.env: Mapping[str, str] = {}
        self.image_existed = False

    def __call__(
        self, cmd: list[str], env: Mapping[str, str], cwd: Path, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        self.cmd, self.env = cmd, env
        image = Path(cmd[cmd.index("--add-dir") + 1]) / "frame.jpg"
        self.image_existed = image.is_file() and image.read_bytes()[:2] == b"\xff\xd8"
        stdout = self.result if isinstance(self.result, str) else json.dumps(self.result)
        return subprocess.CompletedProcess(cmd, self.returncode, stdout, self.stderr)


def ok(titles: list[dict[str, Any]], cost: float = 0.03) -> dict[str, Any]:
    return {
        "type": "result",
        "is_error": False,
        "structured_output": {"titles": titles},
        "total_cost_usd": cost,
    }


def test_command_is_isolated_and_schema_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "parent")
    monkeypatch.setenv("HOME", "/home/test")
    fake = FakeClaude(ok([]))
    ClaudeCliReader(model="claude-opus-5-5", runner=fake).read(frame())
    cmd = fake.cmd
    assert cmd[:2] == ["claude", "-p"]
    assert "1000x500 pixels" in cmd[2]  # the prompt states the exact image size
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--tools") + 1] == "Read"
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["required"] == ["titles"]
    assert {"--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"} <= set(
        cmd
    )
    assert "--bare" not in cmd  # --bare can't use subscription credentials
    assert fake.image_existed
    assert "CLAUDECODE" not in fake.env and "CLAUDE_CODE_SESSION_ID" not in fake.env
    assert fake.env["HOME"] == "/home/test"


def test_regions_and_cost() -> None:
    fake = FakeClaude(
        ok(
            [
                {
                    "text": "Ozark",
                    "confidence": 0.95,
                    "box": {"x1": 100, "y1": 50, "x2": 300, "y2": 90},
                }
            ],
            cost=0.0326,
        )
    )
    reading = ClaudeCliReader(runner=fake).read(frame())
    assert [(r.text, r.confidence, r.box) for r in reading.regions] == [
        ("Ozark", 0.95, Box(0.1, 0.1, 0.2, 0.08))
    ]
    assert reading.cost_usd == 0.0326


def test_large_photos_are_resized_before_sending() -> None:
    fake = FakeClaude(ok([]))
    ClaudeCliReader(runner=fake).read(frame((4032, 3024)))
    assert "4032x3024" not in fake.cmd[2]
    assert "pixels" in fake.cmd[2]


@pytest.mark.parametrize(
    ("fake", "message"),
    [
        (FakeClaude("", returncode=1, stderr="not logged in"), "not logged in"),
        (
            FakeClaude({"is_error": True, "result": "Credit balance is too low"}, returncode=1),
            "Credit balance",
        ),
        (
            FakeClaude({"is_error": False, "result": "I can't", "stop_reason": "refusal"}),
            "no structured output",
        ),
        (FakeClaude({"is_error": False, "structured_output": {"answer": 1}}), "unexpected output"),
    ],
)
def test_failures_raise_clear_errors(fake: FakeClaude, message: str) -> None:
    with pytest.raises(ClaudeReadError, match=message):
        ClaudeCliReader(runner=fake).read(frame())


def test_timeout_and_missing_binary() -> None:
    def times_out(cmd: list[str], env: Mapping[str, str], cwd: Path, timeout: float) -> Any:
        raise subprocess.TimeoutExpired(cmd, timeout)

    def missing(cmd: list[str], env: Mapping[str, str], cwd: Path, timeout: float) -> Any:
        raise FileNotFoundError(cmd[0])

    with pytest.raises(ClaudeReadError, match="timed out"):
        ClaudeCliReader(runner=times_out, timeout_s=5).read(frame())
    with pytest.raises(ClaudeReadError, match="not found"):
        ClaudeCliReader(runner=missing).read(frame())


def test_clean_env_only_drops_claude_variables() -> None:
    assert clean_env(
        {"CLAUDECODE": "1", "CLAUDE_PID": "2", "PATH": "/bin", "ANTHROPIC_X": "y"}
    ) == {
        "PATH": "/bin",
        "ANTHROPIC_X": "y",
    }


def test_runs_on_the_account_in_the_given_config_folder(tmp_path: Path) -> None:
    fake = FakeClaude({"structured_output": {"titles": []}})
    ClaudeCliReader(runner=fake, config_dir=tmp_path / "other").read(frame())
    assert fake.env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "other")


def test_no_config_folder_keeps_the_default_sign_in() -> None:
    env = ClaudeCliReader().environment({"CLAUDE_CONFIG_DIR": "/parent", "PATH": "/bin"})
    assert env == {"PATH": "/bin"}


@pytest.mark.live_claude
@pytest.mark.skipif(
    os.environ.get("KIBITZ_LIVE_CLAUDE") != "1" or shutil.which("claude") is None,
    reason="opt-in: set KIBITZ_LIVE_CLAUDE=1 (uses your Claude subscription)",
)
def test_live_claude_reads_a_rendered_title() -> None:
    """Real call on your subscription: `KIBITZ_LIVE_CLAUDE=1 uv run pytest -m live_claude`."""
    reading = ClaudeCliReader().read(frame(text="BREAKING BAD"))
    assert any("BREAKING BAD" in r.text.upper() for r in reading.regions)

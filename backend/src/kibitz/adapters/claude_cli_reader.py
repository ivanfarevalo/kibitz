"""TextReader that has Claude read titles off a frame, through the Claude Code CLI (`claude -p`).

DEVELOPMENT ONLY. It runs on the developer's own Claude subscription, for evaluating vision models
on local photos. A deployed Kibitz serving other people must call the Anthropic API with its own
credentials (an API reader sharing `claude_vision`'s prompt and schema).

Each call is a short, isolated Claude Code session: a task-specific system prompt, only the Read
tool, access to one temporary folder holding the image, no MCP servers, no saved session, and
output validated against a JSON schema. `--bare` is deliberately not used: it never reads
subscription (OAuth) credentials. The child process gets an environment without CLAUDE* variables,
so it starts like a fresh CLI run even when launched from inside a Claude Code session. To run
on another signed-in account (a second subscription), pass its config folder: it becomes the
child's `CLAUDE_CONFIG_DIR`, the variable Claude Code uses to pick the folder it signs in from.
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from kibitz.adapters.claude_vision import (
    DEFAULT_MODEL,
    OUTPUT_SCHEMA,
    SYSTEM_PROMPT,
    USER_PROMPT,
    ClaudeReadError,
    prepare_image,
    to_regions,
)
from kibitz.domain.recognition import TextReading

Runner = Callable[[list[str], Mapping[str, str], Path, float], subprocess.CompletedProcess[str]]


def _run(
    cmd: list[str], env: Mapping[str, str], cwd: Path, timeout: float
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        cmd, env=dict(env), cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
    )


def clean_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The environment minus CLAUDE* variables (session markers of a parent Claude Code)."""
    return {k: v for k, v in environ.items() if not k.startswith("CLAUDE")}


class ClaudeCliReader:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        timeout_s: float = 180.0,
        claude_bin: str = "claude",
        runner: Runner = _run,
        config_dir: Path | None = None,
    ) -> None:
        self.model = model
        self._timeout = timeout_s
        self._bin = claude_bin
        self._runner = runner
        self._config_dir = config_dir

    def command(self, image_path: Path, width: int, height: int) -> list[str]:
        prompt = USER_PROMPT.format(path=image_path, width=width, height=height)
        return [
            self._bin, "-p", prompt,
            "--model", self.model,
            "--output-format", "json",
            "--json-schema", json.dumps(OUTPUT_SCHEMA, separators=(",", ":")),
            "--system-prompt", SYSTEM_PROMPT,
            "--tools", "Read",
            "--allowedTools", "Read",
            "--add-dir", str(image_path.parent),
            "--strict-mcp-config",
            "--no-session-persistence",
            "--disable-slash-commands",
        ]  # fmt: skip

    def environment(self, environ: Mapping[str, str]) -> dict[str, str]:
        env = clean_env(environ)
        if self._config_dir is not None:
            env["CLAUDE_CONFIG_DIR"] = str(self._config_dir.expanduser())
        return env

    def read(self, image: bytes) -> TextReading:
        prepared = prepare_image(image)
        with tempfile.TemporaryDirectory(prefix="kibitz-claude-") as tmp:
            folder = Path(tmp)
            (folder / "img").mkdir()
            image_path = folder / "img" / "frame.jpg"
            image_path.write_bytes(prepared.jpeg)
            cmd = self.command(image_path, prepared.width, prepared.height)
            try:
                done = self._runner(cmd, self.environment(os.environ), folder, self._timeout)
            except FileNotFoundError as exc:
                raise ClaudeReadError(
                    f"`{self._bin}` not found: install Claude Code and sign in"
                ) from exc
            except subprocess.TimeoutExpired as exc:
                raise ClaudeReadError(f"claude -p timed out after {self._timeout:.0f} s") from exc
        result = self._parse(done)
        cost = float(result.get("total_cost_usd") or 0.0)  # API-equivalent; not billed on a plan
        return TextReading(
            regions=to_regions(result.get("structured_output"), prepared.width, prepared.height),
            cost_usd=round(cost, 6),
        )

    @staticmethod
    def _parse(done: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        try:
            result = json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            detail = (done.stderr or done.stdout).strip()[:300]
            raise ClaudeReadError(f"claude -p exited {done.returncode}: {detail}") from exc
        if not isinstance(result, dict):
            raise ClaudeReadError("claude -p returned unexpected JSON")
        if done.returncode != 0 or result.get("is_error"):
            reason = result.get("result") or result.get("subtype") or done.stderr.strip()
            raise ClaudeReadError(f"claude -p failed: {str(reason)[:300]}")
        if result.get("structured_output") is None:
            raise ClaudeReadError(
                f"no structured output (stop: {result.get('stop_reason')}): "
                f"{str(result.get('result'))[:200]}"
            )
        return result

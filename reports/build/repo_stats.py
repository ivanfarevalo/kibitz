"""Numbers for reports/a-tour-of-the-kibitz-repo.html: tracked files, lines and tests per area.

Run from the repo root:

    uv run --project backend python reports/build/repo_stats.py

Counts only files tracked by git. Writes
reports/assets/a-tour-of-the-kibitz-repo/repo-stats.json.
"""

import json
import subprocess
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "reports" / "assets" / "a-tour-of-the-kibitz-repo" / "repo-stats.json"

# (label, path prefix) in display order; first match wins.
AREAS = [
    ("backend/src/kibitz/api", "backend/src/kibitz/api/"),
    ("backend/src/kibitz/services", "backend/src/kibitz/services/"),
    ("backend/src/kibitz/domain", "backend/src/kibitz/domain/"),
    ("backend/src/kibitz/adapters", "backend/src/kibitz/adapters/"),
    ("backend/src/kibitz/indexing", "backend/src/kibitz/indexing/"),
    ("backend/src/kibitz (wiring)", "backend/src/kibitz/"),
    ("backend/tests", "backend/tests/"),
    ("docs", "docs/"),
    ("reports", "reports/"),
    (".github", ".github/"),
    (".claude", ".claude/"),
    ("lab", "lab/"),
]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout


def lines(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8").splitlines())
    except UnicodeDecodeError:
        return 0


def main() -> None:
    files = [f for f in git("ls-files").splitlines() if (REPO / f).is_file()]
    per_area: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "lines": 0})
    for f in files:
        area = next(
            (label for label, prefix in AREAS if f.startswith(prefix)), "root files"
        )
        per_area[area]["files"] += 1
        if not f.endswith((".lock", ".html")):  # generated or bundled
            per_area[area]["lines"] += lines(REPO / f)

    collected = subprocess.run(
        ["uv", "run", "pytest", "--collect-only", "-q", "-m", "not real_index"],
        cwd=REPO / "backend",
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    test_ids = [line for line in collected if "::" in line]
    tests_by_kind: dict[str, int] = defaultdict(int)
    for test_id in test_ids:
        tests_by_kind[test_id.split("/")[1]] += 1  # tests/<kind>/...

    result = {
        "commit": git("rev-parse", "--short", "HEAD").strip(),
        "tracked_files": len(files),
        "areas": [
            {"area": label, **per_area[label]}
            for label in [*(label for label, _ in AREAS), "root files"]
            if label in per_area
        ],
        "tests": {
            "total": len(test_ids),
            "by_kind": dict(sorted(tests_by_kind.items())),
        },
        "commits_on_main": int(git("rev-list", "--count", "origin/main").strip()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

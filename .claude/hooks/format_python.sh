#!/usr/bin/env bash
# PostToolUse (Edit|Write): ruff format + fix the edited Python file. Never blocks.
# F401 (unused import) is never auto-fixed: an import added in one edit is often used by the next.
set -uo pipefail
path=$(jq -r '.tool_input.file_path // empty')
[[ "$path" == *.py && -f "$path" ]] || exit 0
root="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}"
cd "$root/backend" 2>/dev/null || exit 0
uv run --quiet ruff format "$path" >/dev/null 2>&1
if ! out=$(uv run --quiet ruff check --fix --unfixable F401 "$path" 2>&1); then
  # Surface remaining lint errors to Claude without blocking.
  echo "$out" >&2
fi
exit 0

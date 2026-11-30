#!/usr/bin/env bash
# SessionStart: remind Claude where the project is on the roadmap.
set -uo pipefail
root="${CLAUDE_PROJECT_DIR:-.}"
line=$(grep -m1 '^\*\*Current stage:' "$root/docs/roadmap.md" 2>/dev/null)
[[ -n "$line" ]] && echo "Kibitz roadmap: ${line//\*/} (see docs/roadmap.md)"
exit 0

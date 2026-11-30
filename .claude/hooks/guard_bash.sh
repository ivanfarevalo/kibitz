#!/usr/bin/env bash
# PreToolUse (Bash): block commands that break project conventions or destroy data.
set -euo pipefail
cmd=$(jq -r '.tool_input.command // empty')

block() { echo "Blocked: $1" >&2; exit 2; }

[[ "$cmd" =~ (^|[^a-z_-])pip3?[[:space:]]+install ]] && block "use 'uv add' (or 'uv add --dev'), never pip."
[[ "$cmd" =~ (^|[[:space:]])poetry([[:space:]]|$) ]] && block "this repo uses uv, not poetry."
[[ "$cmd" =~ rm[[:space:]]+-[a-zA-Z]*r[a-zA-Z]*[[:space:]]+(\./)?data(/|[[:space:]]|$) ]] && block "data/ holds built databases and caches; delete specific files deliberately."
[[ "$cmd" =~ (cat|less|head|tail|more|source)[[:space:]]+[^|]*\.env([[:space:]]|$) ]] && block ".env holds secrets; read .env.example instead."
exit 0

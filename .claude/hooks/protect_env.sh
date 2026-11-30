#!/usr/bin/env bash
# PreToolUse (Read|Edit|Write): block access to .env files except .env.example.
set -euo pipefail
path=$(jq -r '.tool_input.file_path // empty')
name=$(basename "$path")
if [[ "$name" == .env* && "$name" != ".env.example" ]]; then
  echo "Blocked: $name holds secrets. Edit .env.example instead; the user fills .env." >&2
  exit 2
fi
exit 0

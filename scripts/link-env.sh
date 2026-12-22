#!/bin/sh
# Link the main checkout's .env into git worktrees, so every worktree gets the same settings
# (LAB_DIR, DATA_DIR) without copying them. Run by the post-checkout hook, which git also runs
# after `git worktree add`; `--all` links every existing worktree (`just setup` does this).
# Never overwrites: a worktree that already has its own .env keeps it. Never reads the file.
set -eu

main=$(cd "$(git rev-parse --path-format=absolute --git-common-dir)/.." && pwd)

link() {
    [ "$1" = "$main" ] && return 0
    [ -f "$main/.env" ] || return 0
    if [ -e "$1/.env" ] || [ -L "$1/.env" ]; then return 0; fi
    ln -s "$main/.env" "$1/.env"
    echo "linked $1/.env -> $main/.env"
}

if [ "${1:-}" = "--all" ]; then
    git worktree list --porcelain | sed -n 's/^worktree //p' | while IFS= read -r tree; do
        if [ -d "$tree" ]; then link "$tree"; fi
    done
else
    link "$(git rev-parse --show-toplevel)"
fi

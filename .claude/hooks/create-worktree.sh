#!/bin/bash
set -e

INPUT=$(cat)
SLUG=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin)['name'])")
USERNAME=$(git config user.name 2>/dev/null || echo "${USER:-unknown}")
REPO_ROOT=$(git rev-parse --show-toplevel)
WORKTREES_DIR="$REPO_ROOT/.worktrees"

mkdir -p "$WORKTREES_DIR"
git -C "$REPO_ROOT" worktree add "$WORKTREES_DIR/$SLUG" -b "agent/$USERNAME/$SLUG" >&2

echo "$WORKTREES_DIR/$SLUG"

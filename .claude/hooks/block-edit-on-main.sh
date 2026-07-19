#!/bin/bash
# PreToolUse hook: blocks Edit/Write when on main branch.
# Allows edits to .claude/ files (harness config) on any branch.

set -euo pipefail

INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | python3 -c "import sys,json; d=json.load(sys.stdin); ti=d.get('tool_input',{}); print(ti.get('file_path','') or ti.get('filePath',''))" 2>/dev/null || echo "")

# If no file path, allow (shouldn't happen for Edit/Write)
if [ -z "$FILE_PATH" ]; then
  exit 0
fi

# Always allow edits to .claude/ files (harness config)
if echo "$FILE_PATH" | grep -q '/.claude/'; then
  exit 0
fi

# Check current branch
BRANCH=$(git branch --show-current 2>/dev/null || echo "unknown")

if [ "$BRANCH" = "main" ] || [ "$BRANCH" = "master" ]; then
  cat <<'DENY'
BLOCKED: Cannot edit files on the main branch.
Use /start-session to create a feature branch first.
DENY
  exit 2
fi

exit 0

#!/bin/bash
# PreToolUse hook: blocks direct `git commit` unless code review has been done.
# The /commit skill creates .claude/.review-pass after review approval.
# This hook checks for that flag and consumes it.

set -euo pipefail

INPUT=$(cat)
CMD=$(echo "$INPUT" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('tool_input',{}).get('command',''))" 2>/dev/null || echo "")

# Only inspect Bash commands that contain git commit
if echo "$CMD" | grep -qE 'git\s+(.*\s+)?commit'; then
  REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || echo ".")
  FLAG="$REPO_ROOT/.claude/.review-pass"

  if [ -f "$FLAG" ]; then
    # Review was done — allow commit and consume the flag
    rm -f "$FLAG"
    exit 0
  fi

  # No review flag — block the commit
  cat <<'DENY'
BLOCKED: Direct git commit is not allowed. Code review is mandatory.
Use /commit which runs code review → tests → commit automatically.
DENY
  exit 2
fi

exit 0

---
allowed-tools: Read, Edit, Write, Bash, Grep, Glob
description: End a development session — commits work, writes session log, updates STATUS.md
---

End this development session. For each argument provided, treat it as a summary of what was accomplished.

Steps:
1. Detect git: `git rev-parse --git-dir 2>/dev/null`. Many steps below are conditional on git existing.
2. If git exists: `git status` to check for uncommitted changes.
3. If there are uncommitted code changes, use `/commit` to review and commit them.
4. If git exists: `git worktree list` and clean up any stale worktrees.
5. Create a session log at `docs/sessions/YYYY-MM-DD-summary.md` (creating `docs/sessions/` if needed):
   - What was accomplished (features, fixes, decisions)
   - Key commits (from `git log` since session start, if git exists)
   - Blockers or issues encountered
   - What's next
   - If a file for today already exists, append to it with a horizontal rule separator.
6. If `docs/STATUS.md` exists, update it:
   - Check off completed items in "Active Work"
   - Add any new items discovered during the session
   - If it doesn't exist yet, skip (ElvDiscretionaryPM has not created a STATUS.md yet).
7. If git exists and there are doc changes to commit: `touch .claude/.review-pass && git add docs/ && git commit -m "docs: session end — [brief summary]"`
8. Update auto memory with key decisions or patterns discovered during the session.
9. If git exists AND a remote is configured AND this is a feature branch: create a PR to merge into main with proper comments. Otherwise skip.
10. Show final summary of what was accomplished.

$ARGUMENTS

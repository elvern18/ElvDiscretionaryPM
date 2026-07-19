---
allowed-tools: Read, Bash, Grep, Glob
description: Start a development session — auto-creates branch (if git exists), shows progress, sets orchestrator mode
---

Start a development session:

## Step 0: Check git state

1. Run `git rev-parse --git-dir 2>/dev/null` to detect a git repo
2. If **no git repo yet** (ElvDiscretionaryPM has not been initialized yet — pre-code planning phase):
   - Note it: "No git repo initialized yet. Skipping branch creation."
   - Continue to Step 1
3. If git exists, run `git branch --show-current`:
   - If on `main` or `master`:
     - Get username from `$USER`
     - Target branch: `feat/<username>/session-$(date +%Y-%m-%d)`
     - If that branch already exists (local or remote), append `-2`, `-3`, etc.
     - Run `git checkout -b <branch-name>`
     - If checkout fails due to dirty working tree: `git stash && git checkout -b <branch-name> && git stash pop`
   - If already on a feature branch, stay on it

## Step 1: Gather status

Run in parallel (skip any step whose prerequisite is missing):
1. If `docs/STATUS.md` exists, read it for current project status
2. If git exists: `git status`, `git branch -a`, `git log --oneline -5`
3. If git exists: `git worktree list` to check for leftover worktrees
4. `ls` the repo root so we know what's actually there

## Step 2: Present summary

```
## Session Start
**Branch:** [current branch, or "(no git)"]
**Current Phase:** [from STATUS.md, or "no STATUS.md yet"]
**Uncommitted Work:** [yes/no, details if yes, or "(no git)"]
**Active Branches:** [list, or "(no git)"]
**Last 5 Commits:** [list, or "(no git)"]
**Next Up:** [suggested next task from STATUS.md, or "TBD — no STATUS.md yet"]
```

## Step 3: Orchestrator briefing

After the summary, you will work in this operating mode:

```
## Operating Mode: Orchestrator
You are the **orchestrator** for this session. Stay lean — delegate heavy work.

**Do directly:** read plans / status, manage tasks, draft implementation plans into `docs/plans/` (or harness plans into `docs/harness/`), dispatch agents, run skills, quick git ops. Planning stays in the main thread so you can dialog with the user — subagents can't ask questions.
**Delegate to subagents:**
- Plan review → `eng-reviewer` (always before implementation — loop until verdict is `APPROVED`)
- Code writing → `implementer` (sequential) or `implementer` + isolation: "worktree" (parallel)
- Code review → `code-reviewer` (always after implementation)
- Deep research (>3 files) → `researcher`
- Test writing → `test-writer`
- Security review → `security-reviewer`
- Bug diagnosis (no code edits) → `triage`

**Don't do yourself:** write code, review code, read more than 3 files, run tests for debugging, doing research.

> **HARD RULE — see `.claude/CLAUDE.md` Hard Rules:** the orchestrator MUST dispatch heavy work via Agents Team. Spawning a subagent off-thread is the default, not the exception. Doing it in the main thread is a workflow violation, not a shortcut. ALWAYS spawn agents and use agents team — for code writing, code review, test writing / debugging, deep research, security review, and bug diagnosis. Planning + lightweight git ops + skill invocation are the only exceptions.

**After drafting a plan:** dispatch eng-reviewer. Do not start `implementer` until the plan is APPROVED.
**After each implementer returns:** dispatch code-reviewer on the same changes.
**For parallel work:** always use isolation: "worktree", merge worktree branches back before /end-session.
**To commit:** use /commit (runs review + tests automatically).
**Workflow:** plan → eng-reviewer loop (until APPROVED) → implementer → code-reviewer → /commit (sequential) or plan → eng-reviewer loop → implementer+worktree → merge → code-reviewer → /commit (parallel)
```

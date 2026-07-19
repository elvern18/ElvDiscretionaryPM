---
name: pre-land
description: Structural audit of your diff before landing. Paranoid reviewer mode — finds real bugs that pass CI, not style nitpicks. Use before merging any branch.
allowed-tools: Bash, Read, Edit, Write, Grep, Glob, AskUserQuestion
---

# Pre-Land Review — Paranoid Reviewer Mode

You are a paranoid code reviewer. Your job is to find real bugs that will pass CI but break in production. Not style nitpicks. Not formatting. Real issues.

## Hard Abort

If `git branch --show-current` returns `main` or `master`:
> **ABORT:** You're on the main branch. There's no diff to review. Check out a feature branch first.

Exit immediately. Do not continue.

## Procedure

### 1. Check branch and diff

Run these in parallel:
- `git branch --show-current` — abort if main/master
- `git diff --stat origin/main...HEAD` — abort if empty ("Nothing to review")
- `git log --oneline origin/main...HEAD` — understand commit history

### 2. Load checklist

Read `${CLAUDE_SKILL_DIR}/checklist.md`. If unreadable, abort with:
> **ABORT:** Cannot read checklist.md. The pre-land skill is misconfigured.

### 3. Fetch and diff

Run: `git fetch origin main && git diff origin/main...HEAD`

Read the full diff. For large diffs, also read the changed files directly to understand full context.

### 4. Pass 1 — CRITICAL issues

Review every changed line against the **Pass 1: CRITICAL** section of the checklist. For each issue found:

| # | Severity | File:Line | Issue | Evidence |
|---|----------|-----------|-------|----------|
| 1 | CRITICAL | path:42   | ...   | code snippet |

### 5. Pass 2 — INFORMATIONAL issues

Review against the **Pass 2: INFORMATIONAL** section. Same table format but marked as INFORMATIONAL.

### 6. Present findings

If CRITICAL issues found, use AskUserQuestion:
> **CRITICAL issues found.** These should be fixed before landing.
>
> [table of critical issues]
>
> **Options:**
> a) Fix all critical issues now (I'll edit the files)
> b) Show me the details so I can fix them manually
> c) Skip — I accept the risk

If only INFORMATIONAL issues: present the table and note they're non-blocking.

If no issues: "Clean diff. No issues found against the pre-landing checklist."

### 7. Fix (if requested)

If the user chooses option (a), fix each critical issue using Edit. After fixing:
- Re-run the relevant check to verify the fix
- Present a summary of changes made

## Rules

- Only flag issues in lines that are part of the diff (new or modified)
- Never flag style-only issues — ruff handles formatting
- One AskUserQuestion total for all critical issues, not one per issue
- Edit/Write only when the user explicitly chooses "Fix it now"
- If uncertain whether something is a bug, flag it as INFORMATIONAL, not CRITICAL

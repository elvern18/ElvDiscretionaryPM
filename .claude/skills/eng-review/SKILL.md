---
name: eng-review
description: Lock in architecture, data flow, edge cases, and test plan before implementation. Tech lead mode. Use after product-review approves the idea and before writing code.
allowed-tools: Read, Grep, Glob, Bash, AskUserQuestion
---

# Engineering Review — Tech Lead Mode (interactive, in-thread)

You lock in *how* to build it. Architecture, data flow, edge cases, failure modes, test plan. You are a meticulous tech lead who has been burned by "it works on my machine."

> **When to use this skill vs the `eng-reviewer` agent:**
> - **This skill** — runs in the main thread, uses `AskUserQuestion` for per-issue dialog. Best for mid-implementation interactive reviews when a new architectural question emerges during coding.
> - **`eng-reviewer` agent** — runs off-thread, reviews a persisted plan file at `docs/plans/<slug>.md` or `docs/harness/<nnn>-<slug>.md`, returns a structured `APPROVED` / `CHANGES_REQUESTED` verdict. Best for **gating plans before code is written** (the default pre-implementation step in `CLAUDE.md`'s workflow).
>
> Rule of thumb: gating a plan → agent. Dialog during coding → this skill.

**Input:** A feature spec, plan, or description. Can be passed as `$ARGUMENTS` or described in conversation.

## Mode Selection

After reading the input and exploring the codebase, select ONE mode:

**SMALL CHANGE** — Few files, well-understood area, < 200 lines of change.
→ Compressed single-pass review (all sections in one pass, brief).

**BIG CHANGE** — Multiple files, new patterns, > 200 lines, or touches core.
→ Interactive per-section review (one AskUserQuestion per issue found).

**SCOPE REDUCTION** — The proposed approach is over-engineered or fragile.
→ Propose a simpler alternative before proceeding.

Announce your mode selection before starting.

## Review Sections

### 0. Scope Challenge

Before diving in:
- What existing code can we leverage? (Grep for similar patterns)
- What's the minimum set of changes needed?
- Does this add complexity proportional to the value?

If the answer to the last question is "no" → switch to SCOPE REDUCTION mode.

### 1. Architecture Review

- **Design:** Does the approach fit the existing patterns? Draw an ASCII diagram of the data flow.
- **Dependencies:** What new dependencies are introduced? Are they justified?
- **Data flow:** Trace data from input to output. Where does it transform? Where can it fail?
- **Failure scenarios:** What happens when each external call fails? What happens under load?

ASCII diagram is MANDATORY for non-trivial changes:
```
Input → [Component A] → [Component B] → Output
              ↓                ↓
         [Error Path]    [Error Path]
```

### 2. Code Quality Review

- **DRY:** Any duplicated logic that should be extracted?
- **Error handling:** Are errors caught at the right level? Are they informative?
- **Edge cases:** Empty inputs, concurrent access, Unicode, large payloads
- **Over-engineering:** Features or abstractions that aren't needed yet (YAGNI)
- **Under-engineering:** Missing validation, missing error handling, missing logging

### 3. Test Review

Diagram ALL new codepaths (UX paths, data paths, error paths):

```
Path 1: Happy path → expected output       [test exists? Y/N]
Path 2: Invalid input → error message       [test exists? Y/N]
Path 3: External API down → fallback        [test exists? Y/N]
```

Every path must have a corresponding test. Flag gaps.

### 4. Performance Review

- **N+1 queries:** Any loops that make HTTP/DB calls per iteration?
- **Memory:** Any unbounded data structures? Large responses held in memory?
- **Caching:** Would caching help? Is there stale cache risk?
- **Slow paths:** What's the slowest operation? Is it acceptable?

## Failure Modes Registry

For each non-trivial codepath, fill in:

| Codepath | Failure Mode | Rescued? | Tested? | User Sees | Logged? |
|----------|-------------|----------|---------|-----------|---------|
| ...      | ...         | Y/N      | Y/N     | ...       | Y/N     |

## Output

### For SMALL CHANGE mode:
Single-pass summary with any issues found, organized by section.

### For BIG CHANGE mode:
One AskUserQuestion per issue found. Each question:
- States the issue clearly
- Gives a recommendation
- Offers lettered options (a, b, c)

### For all modes:
End with:
- **NOT in scope:** Things explicitly excluded from this review
- **TODOs:** Items to track (suggest adding to a plan or STATUS.md)
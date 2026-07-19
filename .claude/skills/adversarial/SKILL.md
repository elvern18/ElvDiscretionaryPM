---
name: adversarial
description: 3-agent adversarial verification — finder, adversary, referee. Use on high-stakes code changes where you need high confidence there are no bugs. The only skill that spawns agents.
allowed-tools: Bash, Read, Grep, Glob, Agent
disable-model-invocation: true
---

# Adversarial Verification

3-agent verification pattern: bug-finder → bug-adversary → bug-referee.

Each agent runs in its own isolated context with read-only tools. You orchestrate the pipeline and present the final results.

**Input:** `$ARGUMENTS` — a file path, git diff range, or a specific claim to verify (e.g., "the session cleanup handles all edge cases").

## Procedure

### 1. Determine Scope

Figure out what code to analyze:
- If a file path: read the file
- If a diff range (e.g., `origin/main...HEAD`): get the diff
- If a claim: identify the relevant code and get both the code and the diff
- If nothing specified: use `git diff origin/main...HEAD`

Capture the target as a text block to pass to agents.

### 2. Spawn bug-finder

Use the Agent tool:
- **subagent_type:** `bug-finder`
- **prompt:** Include the full target code/diff and instruct it to find all issues with scoring.

Wait for results.

### 3. Spawn bug-adversary

Use the Agent tool:
- **subagent_type:** `bug-adversary`
- **prompt:** Include the full target code/diff AND the complete bug-finder output. Instruct it to challenge each finding.

Wait for results.

### 4. Spawn bug-referee

Use the Agent tool:
- **subagent_type:** `bug-referee`
- **prompt:** Include the full target code/diff AND both the bug-finder and bug-adversary outputs. Instruct it to render final verdicts.

Wait for results.

### 5. Present Results

Display the referee's final summary table:

```
| # | Finder | Adversary | Referee       | Confidence |
|---|--------|-----------|---------------|------------|
| 1 | +10    | CONFIRMED | CONFIRMED BUG | HIGH       |
| 2 | +5     | DISPROVED | FALSE POSITIVE| HIGH       |
| 3 | +5     | UNCERTAIN | NEEDS HUMAN   | LOW        |
```

Then summarize:
- **Confirmed bugs (HIGH confidence):** These are actionable. List them with file:line references.
- **Needs human review:** These are ambiguous. Present the arguments from both sides.
- **False positives:** Dismissed. Mention them briefly for transparency.

## Rules

- Always spawn agents sequentially (finder → adversary → referee), never in parallel
- Pass the FULL output of prior agents to subsequent ones — don't summarize
- Each agent runs in its own context (no shared state)
- You (the skill) never edit code — you only orchestrate and present results

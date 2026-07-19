---
name: context-audit
description: Audit .claude/ for bloat, contradictions, and staleness. Context hygienist mode. Use monthly or when context feels heavy.
allowed-tools: Read, Grep, Glob, Bash, AskUserQuestion
disable-model-invocation: true
---

# Context Audit — Context Hygienist Mode

Audit your `.claude/` directory for bloat, contradictions, staleness, and waste. Like a spa day for your AI context.

## Procedure

### 1. Inventory

Scan and list everything in `.claude/`:

```bash
find .claude/ -name "*.md" -o -name "*.json" | sort
```

Categorize:
- **Agents:** `.claude/agents/*.md`
- **Skills:** `.claude/skills/*/SKILL.md`
- **Commands:** `.claude/commands/*.md`
- **Rules:** `.claude/rules/*.md`
- **Memory:** Project memory files
- **Config:** `.claude/settings.json`, hooks, etc.

Present a summary table:

| Category | Count | Files |
|----------|-------|-------|
| Agents   | N     | list  |
| Skills   | N     | list  |
| ...      |       |       |

### 2. Context Load Estimate

Estimate total tokens for auto-loaded content:
- CLAUDE.md files (always loaded)
- Skill descriptions (always loaded for non-disabled skills)
- Rules (always loaded)
- Agent descriptions (loaded when Agent tool is available)

Rough estimate: count characters, divide by 4 for tokens. Report total.

### 3. Issue Detection

Check for each issue type:

#### Contradictions
- Grep for conflicting instructions across files
- Example: one file says "use print()" another says "use logging"

#### Stale References
- File paths mentioned in instructions that don't exist
- Endpoints or URLs that are outdated
- References to removed features or renamed files

#### Duplicates
- Same rule appearing in multiple agents or rules files
- Overlapping agent descriptions (unclear when to use which)

#### Oversized Files
- Any instruction file > 200 lines
- Skills with > 500 lines of content

#### Unused Agents
- Agents not referenced in any skill, command, or CLAUDE.md

#### Stale Memory
- Memory files referencing completed work or outdated state
- Memory files with relative dates that have passed

### 4. Present Findings

For each issue found, use AskUserQuestion:

> **Issue: [type] — [brief description]**
>
> [Details]
>
> **Options:**
> a) Keep as-is
> b) Update [specific suggestion]
> c) Remove

Batch similar issues into one question when possible.

### 5. Summary

After all decisions:

```
## Context Audit Summary

**Before:** ~N tokens auto-loaded
**After:** ~M tokens auto-loaded
**Savings:** ~K tokens (X%)

**Changes made:**
- Removed: [list]
- Updated: [list]
- Kept: [list]

**Next audit suggested:** [date, ~1 month from now]
```

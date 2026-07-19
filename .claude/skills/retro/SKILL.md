---
name: retro
description: Weekly velocity analysis with persistent trend tracking. Engineering manager mode. Use weekly or with a time range like `/retro 14d` or `/retro compare`.
allowed-tools: Bash, Read, Write, Glob
disable-model-invocation: true
argument-hint: "[7d|14d|24h|compare]"
---

# Retro — Engineering Manager Mode

Weekly velocity analysis with persistent trend tracking. Computes metrics from git history and saves snapshots for week-over-week comparison.

**Arguments:**
- `/retro` — last 7 days (default)
- `/retro 24h` — last 24 hours
- `/retro 14d` — last 14 days
- `/retro compare` — compare current window with last saved retro

## Procedure

Parse `$ARGUMENTS` for time window. Default: `7d`. Convert to `--since` format for git.

### 1. Gather Raw Data

Run in parallel:
```bash
git log --since="<window>" --format="%H|%ai|%s" --no-merges
git log --since="<window>" --format="%H" --no-merges | xargs -I{} git diff-tree --no-commit-id --numstat {} 2>/dev/null
git log --since="<window>" --format="%ai" --no-merges
git shortlog --since="<window>" -sn --no-merges
git log --since="<window>" --format="%H %s" --no-merges | head -50
```

### 2. Compute Metrics

From the raw data, calculate:
- **Commits:** total count
- **LOC:** lines added / removed / net
- **Test ratio:** lines in `tests/` vs total
- **Active days:** unique dates with commits
- **Sessions:** groups of commits within 45-min gaps

### 3. Commit Time Distribution

Build an hourly histogram (0-23h) showing when commits happen.

```
00: ██
01:
...
09: ████████
10: ██████████████
...
```

### 4. Work Session Detection

Group commits by 45-minute gaps. For each session:
- Start time, end time, duration
- Number of commits
- Summary of work done

### 5. Commit Type Breakdown

Parse conventional commit prefixes:
```
feat:     ██████████ 42%
fix:      ████ 18%
test:     ████ 16%
refactor: ██ 10%
docs:     ██ 8%
chore:    █ 6%
```

### 6. Hotspot Analysis

Top 10 most-changed files in the window (by number of commits touching them).

### 7. PR Size Distribution

Categorize PRs by diff size:
- **S:** < 50 lines
- **M:** 50-200 lines
- **L:** 200-500 lines
- **XL:** > 500 lines

### 8. Focus Score + Ship of the Week

- **Focus score:** What percentage of commits are in the top 3 most-changed directories?
- **Ship of the week:** The single most impactful commit or PR (by LOC + test coverage)

### 9. Week-over-Week Trends

Only if window >= 14 days: split into halves and compare metrics.

### 10. Streak Tracking

Count consecutive days with at least one commit. Report current streak and max streak in the window.

### 11. Load History

Check for previous retro data:
```bash
ls .context/retros/ 2>/dev/null
```

If previous retros exist, load the most recent one and compute deltas.

### 12. Save Retro History

Create `.context/` directory if it doesn't exist. Add `.context/` to `.gitignore` if not already there (this is local analytics data, not committed).

Save snapshot:
```bash
mkdir -p .context/retros
```

Write JSON to `.context/retros/YYYY-MM-DD.json` with all computed metrics.

### 13. Write Narrative

Two outputs:

**Tweetable summary** (one line):
> "14 commits across 4 sessions, 68% feat work, +342/-89 LOC, 3-day streak, focus score 82%"

**Full retro** (structured sections with all the data above).

If comparing with a previous retro, highlight what changed (up/down arrows, deltas).

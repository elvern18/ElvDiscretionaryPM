# Harness changes

Non-trivial changes to the dev harness — `.claude/**` (agents, skills, commands, hooks, rules),
`settings.json` / `settings.local.json`, MCP servers, or the default workflow — get a short plan
here first, as `docs/harness/<nnn>-<slug>.md` (e.g. `001-add-metrics-skill.md`).

Keep the two plan directories separate:

- **`docs/plans/`** — product/feature plans (what the dashboard does).
- **`docs/harness/`** — changes to how we build (the `.claude/` tooling and workflow).

This separation keeps product velocity legible in `docs/plans/` without harness churn mixed in.

This harness was lifted from the `openfans` project and re-contextualized for a read-only Polymarket
analytics dashboard. The agent/skill/hook machinery is unchanged; the domain content (CLAUDE.md,
security-reviewer, README) was rewritten.

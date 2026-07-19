# ElvDiscretionaryPM

A personal, **single-user, read-only, enterprise-grade analytics dashboard** for the owner's
**discretionary (manual) Polymarket trading account**. It ingests the account's full trade and
position history from Polymarket's public + authenticated APIs, reconstructs an equity curve, and
computes a world-class catalog of performance and risk metrics (Sharpe, Sortino, Calmar, max
drawdown, win rate, profit factor, expectancy, VaR/CVaR, Kelly, exposure/concentration, and
prediction-market-specific forecasting-skill metrics like Brier score + calibration). The dashboard
is for **observing and analyzing** the owner's own trading — it never places or cancels orders.

This repo's harness (the `.claude/` dev system, CI, monorepo layout, docs conventions) was lifted
from the `openfans` project and re-contextualized for this domain.

## Tech Stack

- **Frontend:** Next.js 14 (App Router) + TypeScript + Tailwind + shadcn/ui (Radix). Charts via the
  library pinned in `docs/plans/0001-dashboard-spec.md`. Deployed on Vercel. (`web/`)
- **Backend (analytics API):** Python 3.12 + FastAPI + uvicorn + Pydantic v2 + httpx, managed with
  `uv`. Houses the Polymarket connector, the ingestion logic, and the metrics engine. Package
  `elvpm_backend`. (`backend/`)
- **Ingestion worker:** Python 3.12 scheduled sync that pulls Polymarket data into Supabase and
  refreshes computed metrics. Package `elvpm_worker`. (`worker/`)
- **Polymarket connector:** httpx + `eth-account` (EIP-712 / L2-HMAC). Patterned on the verified
  client in `/home/elvern/predictionMarket/lib/exchanges/polymarket/`. Talks to
  `data-api.polymarket.com` (public, keyed on the funder/Safe address), `clob.polymarket.com`
  (L2-HMAC authenticated), and `gamma-api.polymarket.com` (public market metadata).
- **Data + Auth:** Supabase (Postgres + Auth + RLS). `supabase-py` on backend/worker,
  `@supabase/supabase-js` / `@supabase/ssr` on frontend.
- **Numerics:** numpy / pandas in the backend metrics engine.
- **Validation:** Pydantic v2. **Logging:** `structlog`, structured JSON, IDs only — never secrets.
- **Tests:** pytest + pytest-asyncio + respx (backend + worker, no live API calls); Vitest +
  Playwright on the frontend.

The account is a **proxy/Safe wallet** (email-signup style): `POLYMARKET_FUNDER_ADDRESS` is the
on-chain wallet that holds funds and is the query key for the data-api; `POLYMARKET_SIGNATURE_TYPE`
is 1 or 2. The CLOB L2 creds (`POLYMARKET_API_KEY` / `_SECRET` / `_PASSPHRASE`) authenticate
read endpoints; `POLYMARKET_PRIVATE_KEY` exists only for L1 signing if ever needed.

## Priority

1. **Correctness of the money math first.** The equity-curve reconstruction and metric formulas are
   the product. A pretty chart over wrong numbers is worthless. Verify against the real account.
2. **Read-only, always.** No order placement / cancellation code paths. The connector exposes only
   read endpoints.
3. **Secret safety is non-negotiable** (see Hard Rules) — the private key and CLOB secret must never
   leave the gitignored env.
4. **Enterprise-grade quality** — clean layering, typed contracts, tests with every change,
   observability, a polished finance-grade UI. This is meant to be world-class, not a toy.
5. Modular, readable code — small files, single responsibility, early returns.
6. Ask when genuinely unclear; otherwise pick a sensible default and note it.

## Hard Rules

- **NEVER log, commit, echo, persist to Postgres, or return to the client these secrets:**
  `POLYMARKET_PRIVATE_KEY` (highest sensitivity), `POLYMARKET_API_SECRET`, `POLYMARKET_PASSPHRASE`,
  `POLYMARKET_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`. Redact in every logger, error formatter, and
  any path that serializes config. The private key never enters the database or any HTTP response.
- **READ-ONLY.** No code path may place, modify, or cancel an order, or move funds. The Polymarket
  connector implements only GET/read endpoints. Anything else is a bug, not a feature.
- All Polymarket credentials live in **gitignored** `.env` / `.env.local` files. Never hardcode.
  The owner's wallet/funder address is a public on-chain identifier (safe to store/show); the
  private key and CLOB secret are not.
- **Supabase RLS** is enabled on every table. Single-owner today, but write policies as if
  multi-tenant — scope on `owner_id` / `auth.uid()`. The anon key is browser-safe; the service-role
  key is backend/worker-only and never shipped to the client.
- **Every code change ships with tests** — see the `test-writer` subagent and the `/pre-land`
  checklist. Backend/worker tests use respx (no live Polymarket calls); fixtures come from recorded
  real response shapes.
- Money is handled as exact decimals server-side (USDC has 6 decimals); never use float for cost
  basis / realized PnL accumulation. Document timestamp units (Polymarket mixes seconds and ms).
- Always ask before destructive or irreversible actions.
- **Orchestrator MUST dispatch heavy work to subagents** — code writing, code review, test
  writing/debugging, deep research (>3 files), security review, and bug diagnosis stay off the main
  thread. Planning + lightweight git ops + skill invocation are the only exceptions. See
  `.claude/commands/start-session.md` for the dispatch table.

## Skills

Harness skills (`.claude/skills/*/SKILL.md`) run **in the main thread** and can dialog with you via
`AskUserQuestion`:

- `/product-review` — challenge what to build (founder mode)
- `/eng-review` — interactive mid-implementation tech-lead review. For gating pre-implementation
  *plans* off-thread, use the `eng-reviewer` **agent** instead
- `/pre-land` — structural audit before shipping (paranoid reviewer mode)
- `/commit` — review-gated commit (code review → tests → commit)
- `/ship` — automated sync → test → review → commit → push → PR
- `/retro` — weekly velocity tracking
- `/context-audit` — periodic `.claude/` cleanup
- `/adversarial` — 3-agent verification (finder → adversary → referee)

Superpowers plugin skills cover brainstorming, TDD, debugging, writing plans, frontend design.

Reference-knowledge skills used throughout: `/supabase` (auth, RLS, Storage patterns) and
`/supabase-postgres-best-practices` (Postgres conventions).

## Agents

Subagents in `.claude/agents/` run **off-thread**, isolated, returning one structured report:

- `implementer` — writes production code (sole source of code changes besides `test-writer`)
- `test-writer` — writes tests
- `code-reviewer` — reviews implemented diffs
- `eng-reviewer` — reviews pre-implementation **plans** in `docs/plans/<slug>.md` or
  `docs/harness/<nnn>-<slug>.md`; returns `APPROVED` / `CHANGES_REQUESTED` with ranked blockers
- `security-reviewer` — security audit (secret handling, read-only guarantee, RLS, auth)
- `researcher` — deep codebase + external-docs exploration
- `triage` — read-only bug diagnosis, hands off to `implementer`
- `bug-finder` / `bug-adversary` / `bug-referee` — adversarial verification (via `/adversarial`)

## Key references

- `docs/plans/0001-dashboard-spec.md` — the canonical build spec (data model, metrics, equity
  reconstruction, schema, API, UI).
- Verified Polymarket integration to pattern on: `/home/elvern/predictionMarket/lib/exchanges/polymarket/`
  and its pinned API notes in `/home/elvern/predictionMarket/docs/research/polymarket-*.md`.
- Polymarket API docs: https://docs.polymarket.com/

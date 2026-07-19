# ElvDiscretionaryPM

A personal, enterprise-grade **analytics dashboard for a discretionary Polymarket trading account**.
It connects (read-only) to the owner's Polymarket account, reconstructs the full equity curve from
trade history, and surfaces a world-class catalog of performance and risk metrics — Sharpe, Sortino,
Calmar, max drawdown, win rate, profit factor, expectancy, VaR/CVaR, Kelly sizing, exposure &
concentration, and prediction-market-specific forecasting skill (Brier score + calibration).

> **Read-only by design.** This dashboard observes and analyzes the owner's own trading. It never
> places, modifies, or cancels orders, and never moves funds.

The developer harness (the `.claude/` agent system, CI, monorepo layout, and docs conventions) was
lifted from the `openfans` project and re-contextualized for this domain.

---

## Architecture

```
┌──────────────┐      ┌────────────────────┐      ┌─────────────────┐
│  Browser     │──────│  FastAPI backend   │──────│  Supabase       │
│  Next.js 14  │ HTTP │  (backend/)        │ RLS  │  Postgres+Auth  │
│  dashboard   │      │  connector+metrics │      │                 │
└──────────────┘      └─────────┬──────────┘      └────────┬────────┘
       (web/)                   │                          │ upsert
                                │ read-only                │
                                ▼                          │
                     ┌────────────────────┐      ┌─────────┴──────────┐
                     │  Polymarket APIs   │      │  Ingestion worker  │
                     │  data-api / clob / │◀─────│  (worker/) sync    │
                     │  gamma             │      │  on a schedule     │
                     └────────────────────┘      └────────────────────┘
```

- **`backend/`** — Python 3.12 + FastAPI. Polymarket connector (read endpoints only, L2-HMAC auth),
  equity-curve reconstruction, the metrics engine (numpy/pandas), and the analytics REST API.
- **`worker/`** — Python 3.12 scheduled job that pulls Polymarket activity/positions/prices into
  Supabase and refreshes computed metrics. Idempotent upserts.
- **`web/`** — Next.js 14 (App Router) + TypeScript + Tailwind + shadcn/ui dashboard. Charts, KPI
  cards, positions table, trade log, risk + calibration panels.
- **`supabase/`** — Postgres schema (migrations) with RLS, the local stack config.

See **`docs/plans/0001-dashboard-spec.md`** for the canonical build spec (data model, metric
formulas, equity reconstruction algorithm, schema, API contract, UI IA).

---

## Prerequisites

- Node 20+, pnpm 9+ (`corepack enable && corepack prepare pnpm@9 --activate`)
- Python 3.12+ via [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- Docker + the [Supabase CLI](https://supabase.com/docs/guides/cli) (for the local Postgres stack)
- A Polymarket account and its credentials (see **Environment variables** + `SETUP.md`)

## Install

```bash
cd backend && uv sync --extra dev && cd ..
cd worker  && uv sync --extra dev && cd ..
cd web     && pnpm install        && cd ..
```

## Environment variables

Each subsystem reads a **gitignored** `.env` / `.env.local`. The Polymarket credentials are the
same ones used by the existing `predictionMarket` project (`/home/elvern/predictionMarket/.env.local`).

```
# backend/.env and worker/.env (server-side only — NEVER shipped to the browser)
POLYMARKET_API_KEY=...            # UUID (CLOB L2)
POLYMARKET_API_SECRET=...         # base64 (CLOB L2)
POLYMARKET_PASSPHRASE=...         # CLOB L2
POLYMARKET_PRIVATE_KEY=0x...      # EOA key — HIGHEST sensitivity, read-only use, never logged
POLYMARKET_FUNDER_ADDRESS=0x...   # the on-chain Safe/proxy address — data-api query key
POLYMARKET_SIGNATURE_TYPE=1       # 0=EOA, 1=POLY_PROXY, 2=POLY_GNOSIS_SAFE
POLYMARKET_WALLET_ADDRESS=0x...   # signer EOA address (public)
SUPABASE_URL=http://localhost:54321
SUPABASE_SERVICE_ROLE_KEY=...     # backend/worker only

# web/.env.local (browser-safe only)
NEXT_PUBLIC_SUPABASE_URL=http://localhost:54321
NEXT_PUBLIC_SUPABASE_ANON_KEY=...
NEXT_PUBLIC_BACKEND_URL=http://localhost:8000
```

> The private key and CLOB secret are **never** placed in `web/` or any `NEXT_PUBLIC_*` var.

## Run locally

```bash
# 1) Supabase local stack
cd supabase && supabase start && supabase db reset   # applies migrations

# 2) Backend API
cd backend && uv run uvicorn elvpm_backend.main:app --reload --port 8000

# 3) Ingestion (one-shot sync, or run the worker loop)
cd worker && uv run elvpm-worker sync

# 4) Dashboard
cd web && pnpm dev    # http://localhost:3000
```

## Testing

```bash
cd backend && uv run pytest -v          # connector + metrics (respx, no live calls)
cd worker  && uv run pytest -v
cd web     && pnpm test && pnpm typecheck && pnpm lint
```

## Hard rules

See `.claude/CLAUDE.md`. In brief: read-only always; never log/commit/return the Polymarket private
key, CLOB secret/passphrase, or Supabase service-role key; RLS on every table; money math in exact
decimals; tests with every change.

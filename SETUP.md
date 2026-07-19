# Setup — ElvDiscretionaryPM

A read-only analytics dashboard over your discretionary Polymarket account. This guide gets it
running locally. Nothing here ever places orders or loads your wallet private key.

## 0. Prerequisites

- **Node 20+** and **pnpm 9** (`corepack enable && corepack prepare pnpm@9 --activate`)
- **Python 3.12+** via [uv](https://docs.astral.sh/uv/) (`uv python install 3.12`)
- **Docker** (running) + the **Supabase CLI** — only needed for the local Postgres stack / the
  worker's persistence + the web dashboard's data. The connector and the live smoke (§5) work
  without Docker.

## 1. Credentials (read-only)

The backend + worker need your Polymarket **CLOB read credentials** and the **public** wallet
addresses. They do **not** need — and must never be given — your wallet private key.

Copy the templates and fill them in (both are gitignored):

```bash
cp backend/.env.example backend/.env
cp worker/.env.example  worker/.env
```

Fill in, in **both** files:

| var | what | sensitivity |
|-----|------|-------------|
| `POLYMARKET_API_KEY` | CLOB L2 api key (UUID) | secret |
| `POLYMARKET_API_SECRET` | CLOB L2 secret (base64) | secret |
| `POLYMARKET_PASSPHRASE` | CLOB L2 passphrase | secret |
| `POLYMARKET_FUNDER_ADDRESS` | your on-chain Safe/proxy address (the data-api `?user=` key) | public |
| `POLYMARKET_WALLET_ADDRESS` | your signer EOA address (`POLY_ADDRESS` for L2 auth) | public |
| `POLYMARKET_SIGNATURE_TYPE` | `1` for a proxy/Safe account | — |
| `POLYGONSCAN_API_KEY` | *(optional)* enables external USDC deposit/withdrawal ingestion | low |

> The dashboard reads positions/activity via the **public funder address** and authenticates CLOB
> reads with the L2 key/secret/passphrase. **`POLYMARKET_PRIVATE_KEY` is intentionally not used.**

`SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` are filled from `supabase start` output (§2).

## 2. Supabase (local) — needs Docker

```bash
cd supabase
supabase start          # prints API URL + anon key + service_role key + JWT secret
supabase db reset       # applies migrations/0001_init.sql + seed.sql (13 tables, RLS forced)
```

Put the printed values into:
- `backend/.env` + `worker/.env`: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (and optionally
  `SUPABASE_JWT_SECRET` to enforce API auth)
- `web/.env.local` (copy from `web/.env.local.example`): `NEXT_PUBLIC_SUPABASE_URL`,
  `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_BACKEND_URL=http://localhost:8000`

**Single-owner setup:** create your login user in Supabase (Studio → Authentication, or the local
GoTrue admin API), then set `app_settings.owner_id` to that user's UUID and the public funder/signer
addresses (see `supabase/seed.sql`). RLS scopes every table to `owner_id`.

> No Docker handy? You can still verify the account connection + all metrics with the in-memory live
> smoke in §5 — it needs no database.

## 3. Install

```bash
cd backend && uv sync --extra dev && cd ..
cd worker  && uv sync --extra dev && cd ..   # path-depends on ../backend
cd web     && pnpm install              && cd ..
```

## 4. Run

```bash
# 1) backend API
cd backend && uv run uvicorn elvpm_backend.api.main:app --reload --port 8000
# 2) ingest once (or `run` for the 15-min loop) — pulls Polymarket → Supabase, recomputes metrics
cd worker  && uv run elvpm-worker sync
# 3) dashboard
cd web     && pnpm dev        # http://localhost:3000
```

## 5. Live read-only smoke (no database)

Proves the account connection + the full recon→metrics pipeline against real data, in memory:

```bash
cd backend && uv run python ../scripts/live_smoke.py
```

It prints your portfolio value (reconciled against the live `/value`), PnL, win rate, Sharpe, max
drawdown, Brier/calibration, exposure, and the R1–R6 reconciliation gates.

## 6. Tests

```bash
cd backend && uv run pytest -q     # connector, recon (golden), metrics, ingest, API
cd worker  && uv run pytest -q
cd web     && pnpm typecheck && pnpm lint && pnpm test && pnpm build
```

## Hard rules (see `.claude/CLAUDE.md`)

Read-only always; never log/commit/return the CLOB secret/passphrase or the (unused) private key or
the Supabase service-role key; RLS on every table; money math in exact `Decimal`.

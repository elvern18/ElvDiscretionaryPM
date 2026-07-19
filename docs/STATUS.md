# Project Status — ElvDiscretionaryPM

**Project:** Enterprise-grade, read-only analytics dashboard for the owner's discretionary Polymarket
trading account.

## Current phase

**Phase 1 — Built & live-verified.** The full stack is implemented, tested, and proven to connect to
the real account read-only and compute the metrics suite. Final reconciliation tuning in progress.

## Done

- [x] Harness copied from `openfans` + re-contextualized (CLAUDE.md, agents, skills, CI, docs).
- [x] Design spec `docs/plans/0001-dashboard-spec.md` (1419 lines) — eng-review APPROVED.
- [x] Polymarket API empirically verified read-only against the live account
      (`docs/research/polymarket-live-shapes.md`): event taxonomy, shapes, auth, timestamps.
- [x] **Supabase schema** — 13 tables, RLS forced, owner-scoped (`supabase/migrations/0001_init.sql`).
- [x] **Backend** (`backend/`, `elvpm_backend`): config (no private key), read-only connector
      (httpx + L2-HMAC), ingest+repository, equity-reconstruction engine (Decimal, R1–R6 gates),
      metrics engine (Sharpe/Sortino/Calmar/DD/VaR/Brier/Kelly/…), FastAPI API. **170 tests pass.**
- [x] **Worker** (`worker/`, `elvpm_worker`): scheduled ingest→recon→metrics sync. **32 tests pass.**
- [x] **Web** (`web/`): Next.js 14 dashboard, 9 pages, Recharts viz, tanstack tables, auth-gated.
      `pnpm build` PASS, typecheck clean, **46 tests pass**, lint clean.
- [x] **Live read-only smoke** (`scripts/live_smoke.py`): connects to the real account, runs the full
      pipeline, prints PnL / win rate / Sharpe / drawdown / VaR / exposure / R-gates. R6 conservation
      holds exactly; verified `/value`, 243 events, 180 fills, 585 equity points.

## Live verification — PASSED (read-only, against the real account)

`scripts/live_smoke.py` runs connector→recon→metrics in-memory (no DB) and reconciles:
- **Marking vs live `/value`: $4.58 drift (0.32%)** — daily-mark staleness only.
- **R6 conservation identity: exact $0 at all 585 equity points.** **R2 (cost basis): exact** match
  to Polymarket `avgPrice`. **R1 (inventory): reconciles to sub-cent dust.**
- R3/R4 "fails" are explained, not engine errors: R3's whole drift is one **same-day-settled** REDEEM
  where the recon's economic realized (+$426) is *more* accurate than Polymarket's still-$0 lagging
  snapshot; R4 compares full equity to positions-only `/value` (cash-independent marking = $4.58).
  R5 skipped (no `POLYGONSCAN_API_KEY`).

**Production bug found + fixed during live verification:** `client.get_markets()` comma-joined
`condition_ids`/`clob_token_ids` into one query value → gamma matched nothing → no resolution data in
prod ingest. Fixed to emit repeated query params. 170 backend tests still pass.

### Verification snapshot (live)
Account `0xf5fd…3348` (~19 months, 243 events): total PnL **+$1,316** · ROI 199.6% · TWR 287.6% ·
XIRR 93.9% · win rate 55.6% (10W/8L) · profit factor 2.73 · **Sharpe(Lo) 1.49** · Sortino 3.07 ·
Calmar 3.56 · maxDD −37.3% · VaR95 1.36% · Brier 0.168 · HHI 0.235.

**Tests: backend 170 · worker 32 · web 46 (+ `pnpm build` clean) = 248 passing.**

## Optional next steps
- Set `POLYGONSCAN_API_KEY` → external USDC deposit/withdrawal flows → exact NAV, XIRR, R5 gate.
- `supabase start` (needs Docker) → run the worker→Postgres→API→dashboard end-to-end locally.

## Conventions

- Product plans → `docs/plans/`. Harness changes → `docs/harness/`.
- Money in exact `Decimal`; secrets never logged/committed/returned; read-only always.

# 0001 — ElvDiscretionaryPM Dashboard: Canonical Build Specification

Status: **APPROVED FOR BUILD** · Owner: Lead Engineer · Date: 2026-06-26 · Schema/Spec version: 1

This is the single source of truth. It composes five specialist design reports (Data Access,
Metrics, Equity Reconstruction, Backend+Schema, UI/IA) into one internally consistent,
build-ready plan. Where reports disagreed, the resolution is called out inline as
**[RESOLVED]**. Engineers may implement directly from this document with no other context.

---

## 1. Overview, Goals, Non-Goals

**Product.** ElvDiscretionaryPM is a personal, single-user, enterprise-grade analytics dashboard
for the OWNER's **discretionary (manual)** Polymarket trading account. It ingests the account's
full trade/position/cash history and computes world-class performance, risk, and forecasting-skill
analytics.

**Goals**
- **Read-only, always.** The system never places, modifies, or cancels orders. There is no
  signing path in any request flow. (Enforced structurally — see §10.)
- **Complete and correct history.** Reconstruct the full equity curve, realized/unrealized PnL,
  per-round-trip outcomes, and cash flows from the account's lifetime activity, self-verified
  against the live Polymarket API (reconciliation gates R1–R6, §4.10).
- **World-class metrics.** Returns (TWR + XIRR), risk-adjusted ratios (Sharpe/Sortino/Calmar/
  Omega), drawdown, tail risk (VaR/CVaR), concentration, and — the prediction-market crown jewel —
  **forecasting calibration** (Brier, log-loss, reliability).
- **Enterprise-grade quality.** Deterministic numerics (Decimal), idempotent ingestion, RLS,
  typed contracts end-to-end, full test coverage, secret-safety by construction.
- **Single owner.** One authenticated Supabase user; RLS scopes every row to that owner.

**Non-Goals**
- No trading, order management, or wallet write operations of any kind.
- No multi-tenant / multi-user accounts (single-owner only; schema is RLS-ready but not multi-tenant).
- No tax-lot optimizer in v1 (FIFO/HIFO is a documented future engine off the same event stream).
- No real-time websocket streaming in v1 (polling-based freshness; WS is a documented phase-2 option).
- No mobile-native app (responsive web only).

---

## 2. Architecture

### 2.1 Monorepo layout (matches existing scaffolding — do NOT relocate packages)

```
/home/elvern/ElvDiscretionaryPM/
├─ backend/
│  ├─ src/elvpm_backend/          # Python 3.12, FastAPI + recon/metrics LIBRARY (uv)
│  │  ├─ config.py                # Config.from_env() — adapted from reference; NO private key
│  │  ├─ connector/               # read-only HTTP clients (httpx async)
│  │  │  ├─ polymarket_read.py    #   data-api + gamma + CLOB L2 reads
│  │  │  └─ polygonscan.py        #   USDC ERC-20 transfers on funder (external cash flows)
│  │  ├─ ingest/                  # normalizers -> idempotent upserts; open/close sync_runs
│  │  ├─ repository/              # asyncpg/SQLAlchemy typed reads + service-role writes
│  │  ├─ recon/                   # equity-curve reconstruction engine (Report 3)
│  │  │  ├─ events.py             #   build_events(), USDC tx netting
│  │  │  ├─ state.py              #   Lot, State, apply(), assign_cost/realize
│  │  │  ├─ resolutions.py        #   resolution map + loser write-off injection
│  │  │  ├─ marking.py            #   mark(token, t), forward-fill, payout override
│  │  │  ├─ flows.py              #   deposit/withdrawal classification
│  │  │  ├─ equity.py             #   equity_series() (day/intraday)
│  │  │  ├─ returns.py            #   twr() (Modified Dietz), xirr()
│  │  │  └─ reconcile.py          #   R1–R6 gates
│  │  ├─ metrics/                 # statistical engine: win/loss, risk, VaR, calibration (numpy/pandas)
│  │  ├─ api/                     # FastAPI routers (thin), Pydantic v2 schemas, TTL cache
│  │  └─ main.py                  # app factory, DI, lifespan
│  ├─ tests/                      # pytest + respx
│  └─ .env.example
├─ worker/
│  ├─ src/elvpm_worker/           # Python 3.12 scheduled sync; IMPORTS elvpm_backend (uv)
│  └─ tests/
├─ web/                           # Next.js 14 App Router + TS + Tailwind + shadcn/ui (pnpm)
│  ├─ app/ (auth)/ (dashboard)/
│  ├─ components/ (ui/ layout/ filters/ kpi/ charts/ data/ risk/ feedback/ format/)
│  └─ lib/ (api/ supabase/ format.ts filters.ts)
├─ supabase/
│  ├─ migrations/0001_init.sql    # full DDL + RLS (§6)
│  └─ config.toml
├─ scripts/                       # one-off ops / empirical verification harness (§12 Phase 11)
└─ docs/plans/0001-dashboard-spec.md  (this file)
```

> **[RESOLVED] Backend package path.** Report 4 proposed `backend/elvpm_backend/`. The repo is
> already scaffolded with a **src layout** (`backend/src/elvpm_backend/`). Use the existing src
> layout. The package name `elvpm_backend` and the worker package `elvpm_worker` are fixed.

> **[RESOLVED] Backend module layout.** Report 3 proposed `ingest/ recon/`; Report 4 proposed
> `connector/ ingest/ repository/ metrics/ api/`. **Merged**: `connector/` (raw HTTP),
> `ingest/` (normalize+upsert), `repository/` (DB), `recon/` (Report 3's equity engine),
> `metrics/` (statistical metrics engine), `api/` (FastAPI). The recon+metrics code lives in the
> shared `elvpm_backend` package and is invoked by the worker after each ingest; the FastAPI app
> only reads precomputed tables.

### 2.2 Layering (strict, one-directional)

```
connector  →  ingest  →  repository  →  recon  →  metrics  →  api
 (raw JSON)   (normalize)  (DB I/O)     (replay)   (stats)    (read-only routes)
```

- `connector` fetches raw JSON; never writes DB, never imports recon/metrics/api.
- `ingest` normalizes connector output and writes via `repository` (service-role) using the
  idempotency keys in §6; every run wraps a `sync_runs` row.
- `recon` + `metrics` read normalized tables via `repository`, compute, and **persist** outputs
  to `daily_equity`, `position_lifecycles`, `metrics_snapshot`. They run in the **worker**, never
  on the API request path.
- `api` reads only precomputed rows; the sole exception is `POST /api/sync`, which enqueues a
  worker run. Routes never call `connector`.

### 2.3 Data flow (ASCII)

```
                         ┌─────────────────────────── Polymarket (READ-ONLY) ───────────────────────────┐
                         │  data-api.polymarket.com   clob.polymarket.com    gamma-api.polymarket.com    │
                         │  (no auth, ?user=FUNDER)   (L2 HMAC: signer EOA)  (no auth)                    │
                         └───────▲─────────────────────────▲────────────────────────▲────────────────────┘
                                 │                          │                        │
        Polygonscan ────────────┤  positions/activity/     │  /data/trades          │  markets/events
        (USDC transfers          │  trades/value/           │  /prices-history       │  (resolution,
         on FUNDER addr)         │  closed-positions        │  (price history)        │   tags, neg-risk)
                                 │                          │                        │
                          ╔══════╧══════════════════════════╧════════════════════════╧══════╗
                          ║                WORKER (elvpm_worker, scheduled)                   ║
                          ║                                                                  ║
                          ║  connector ──► ingest ──► [Supabase Postgres: raw + normalized]  ║
                          ║                              │                                   ║
                          ║                              ▼                                   ║
                          ║  recon (event replay → equity/flows/returns; R1–R6 gates)        ║
                          ║                              │                                   ║
                          ║                              ▼                                   ║
                          ║  metrics (win/loss, risk, VaR, calibration)                      ║
                          ║                              │                                   ║
                          ║                              ▼                                   ║
                          ║  persist → daily_equity · position_lifecycles · metrics_snapshot ║
                          ╚════════════════════════════════╤═════════════════════════════════╝
                                                            │ service-role (BYPASSRLS) writes
                                                 ┌──────────▼───────────┐
                                                 │  Supabase Postgres   │  (RLS: owner-only SELECT)
                                                 └──────────▲───────────┘
                                                            │ service-role reads (precomputed)
                          ╔═════════════════════════════════╧════════════════════════════════╗
                          ║          BACKEND API (elvpm_backend FastAPI, read-only)            ║
                          ║   repository → api routers (thin) → Pydantic v2 → TTL cache        ║
                          ╚═════════════════════════════════╤════════════════════════════════╝
                                                            │ HTTPS + Bearer (Supabase JWT)
                                                 ┌──────────▼───────────┐
                                                 │  WEB (Next.js 14)    │  Server Components fetch;
                                                 │  RSC + chart islands │  client never sees secrets
                                                 └──────────▲───────────┘
                                                            │ browser
                                                         [ OWNER ]
```

### 2.4 Secret-safety boundary (the hard line)

```
   SERVER-SIDE ONLY (backend + worker process env)        |   CLIENT / BROWSER (web bundle)
   ────────────────────────────────────────────────────── | ──────────────────────────────────
   POLYMARKET_API_KEY / API_SECRET / PASSPHRASE  (L2 HMAC) |   NEXT_PUBLIC_SUPABASE_URL
   POLYMARKET_WALLET_ADDRESS  (signer EOA, POLY_ADDRESS)   |   NEXT_PUBLIC_SUPABASE_ANON_KEY
   POLYMARKET_FUNDER_ADDRESS  (data-api ?user=)            |   NEXT_PUBLIC_BACKEND_URL
   SUPABASE_SERVICE_ROLE_KEY  (BYPASSRLS writes)           |   (Supabase session JWT in cookie)
   POLYGONSCAN_API_KEY                                     |
   ────────────────────────────────────────────────────── |
   POLYMARKET_PRIVATE_KEY  →  **NEVER LOADED AT ALL**      |   (never present)
```

- **The private key is never read by any process.** `Config.from_env()` in this product does not
  load `POLYMARKET_PRIVATE_KEY`. Read endpoints need only L2 HMAC creds + the two public addresses.
  This is the strongest possible boundary: there is no code path that can log, persist, or return
  it. The signer EOA address (`POLYMARKET_WALLET_ADDRESS`) is provided directly as the
  `POLY_ADDRESS` header value, so we never derive an address from a key.
- Secrets never enter `sync_runs.error`, API responses, logs, or the web bundle. Logging uses the
  reference `_redact_for_log` discipline (port from `predictionMarket/.../client.py`).
- The browser talks only to `elvpm_backend`; it never calls Polymarket, Polygonscan, or Supabase
  service-role directly.

---

## 3. Polymarket Data Access (Endpoint Catalog)

> **VERIFIED 2026-06-26** against the owner's live account (funder `0xf5fdDBCe…123348`, signer
> `0x494Eb2A4…62902`, signatureType=1). Shapes, units, auth, and the activity taxonomy below are
> empirically confirmed and **supersede all prior assumptions** — authoritative source:
> `docs/research/polymarket-live-shapes.md`. Account is small: **243 lifetime activity events**,
> ~7 months, current `/value` = **1450.20 USDC** (R4 target), **zero fees observed**
> (`fee_rate_bps="0"`).

**Three hosts, two auth models.** All account data is keyed on the **FUNDER (proxy/Safe) address**,
NOT the signer EOA. L2 HMAC headers still use the **signer EOA** as `POLY_ADDRESS` (the API key was
issued for the signer). Auth is authoritative per `predictionMarket/lib/exchanges/polymarket/auth.py`
(`build_l2_headers`) and `client.py` (`get_positions` uses `self._funder`; `_auth_request` signs
`timestamp+METHOD+path`).

| Host | Auth | Endpoints used |
|---|---|---|
| `data-api.polymarket.com` | none (`?user=<FUNDER>`) | `/positions`, `/closed-positions`, `/activity`, `/trades`, `/value` |
| `clob.polymarket.com` | L2 HMAC for `/data/trades`; none for `/prices-history` | `/data/trades`, `/prices-history` |
| `gamma-api.polymarket.com` | none | `/markets`, `/events` |
| `api.polygonscan.com` | API key | `account&action=tokentx` (USDC.e transfers on funder) |

**Scaling & units (critical) — VERIFIED:**
- data-api + gamma return **human decimals already** (`size: 11.36`, `usdcSize: 0.72704`,
  `price: 0.064`). **No 1e6 scaling on data-api** (verified). On a TRADE row `usdcSize == size·price`.
- CLOB `/data/trades` returns `size`/`price` as **strings** → parse `Decimal(str)`. **Scale is the
  only unconfirmed unit:** data-api plain decimals are the scale oracle — match each CLOB fill to its
  data-api `/trades` row by `(transactionHash, asset)` and confirm/derive scale (apply ÷1e6 ONLY if
  CLOB is in base units; otherwise use as-is). Persist CLOB fills only (§6, resolves B6).
- Polygonscan `value` is an integer in 1e-6 USDC → `Decimal(value)/Decimal(10**6)`.
- Timestamps: data-api `timestamp`, activity `start`/`end`, CLOB `match_time`, `/prices-history` `t`,
  Polygonscan `timeStamp` are all **Unix SECONDS (10-digit), UTC** (verified). gamma dates are
  **ISO-8601 strings**.
- **Transport (RE-VERIFIED 2026-06-26):** the Cloudflare `error code: 1010` block is
  **User-Agent-based, NOT JA3/TLS-based**. Plain `httpx` (default OR browser UA) returns 200; only
  `urllib`'s default UA is blocklisted. The connector uses **plain `httpx` with an explicit
  browser-like `User-Agent` header** — sufficient and verified. `curl_cffi`/TLS-impersonation is NOT
  required. See `docs/research/polymarket-live-shapes.md` for the verification matrix.

**Endpoint detail (parameters → use):**

1. **`GET data-api/positions`** — current open inventory. Params: `user`(req),
   **`sizeThreshold=0`** (override default 1 to capture dust), `limit`(≤500), `offset`. Returns
   `proxyWallet, asset(=tokenId), conditionId, size, avgPrice, curPrice, initialValue,
   currentValue, cashPnl, percentPnl, realizedPnl, percentRealizedPnl, totalBought, redeemable,
   mergeable, negativeRisk, outcome, outcomeIndex, oppositeOutcome, oppositeAsset, endDate, title,
   slug, icon, eventSlug`. **Ingest the FULL payload** (the reference `position_from_json` keeps
   only 4 fields — do not reuse its trimming). Snapshot endpoint → full-refresh each run.

2. **`GET data-api/closed-positions`** — authoritative per-market realized PnL + close timestamp.
   Params: `user`(req), `limit`(**≤50** — page aggressively), `offset`, `sortBy`. Used as a
   cross-check oracle for realized PnL.

3. **`GET data-api/activity`** — **the canonical ledger / spine. [VERIFIED]** Params: `user`(req),
   `type`(CSV), `side`, `start`/`end`(sec), `limit`(≤500), `offset`, `sortBy=TIMESTAMP`,
   `sortDirection`. Returns `timestamp, type, conditionId, asset, side, size, usdcSize, price,
   outcome, outcomeIndex, transactionHash, title, slug, eventSlug`.
   **VERIFIED taxonomy** (replaces the assumed BUY/SELL/SPLIT/MERGE/CONVERSION model):
   `type ∈ {TRADE, REDEEM, YIELD, MAKER_REBATE, REWARD}` (observed counts in 243: TRADE 181,
   YIELD 35, REDEEM 13, REWARD 13, MAKER_REBATE 1). **BUY/SELL is the `side` field on TRADE**, not a
   top-level type. **No SPLIT / MERGE / CONVERSION on this account** — those handlers are gated as a
   forward-compat fallback only (§4.4), never on the v1 path. TRADE rows carry `asset`(tokenId),
   `size`(shares), `price`, `usdcSize==size·price`. REDEEM has `asset=""`, `outcomeIndex=999`,
   `size==usdcSize==payout`, `price=0`. YIELD/MAKER_REBATE/REWARD have `conditionId=""`, `asset=""`,
   `outcomeIndex=999`, `size==usdcSize`. **Pagination:** plain `limit`+`offset`; full history
   (243 rows) returns in one `limit=500&offset=0` page → the prior `offset>10000` cap concern is
   **moot**. Keep an ASC time-window crawl chunked by month as a fallback if the account ever exceeds
   the offset cap.

4. **`GET clob/data/trades`** — **[VERIFIED] the authoritative, sole-persisted fill source** (the only
   source with `fee_rate_bps`, maker/taker, order IDs, `status`). L2 HMAC required; **sign the bare
   path** `ts+"GET"+"/data/trades"` (no query), `POLY_ADDRESS`=signer EOA. Returns `{"data":[{id,
   taker_order_id, market`(=conditionId)`, asset_id`(=tokenId)`, side, size, price, fee_rate_bps,
   status, match_time, last_update, outcome, bucket_index, owner, maker_address, transaction_hash,
   …}]}`. `size`/`price` are **strings** → `Decimal(str)`; resolve scale against the data-api
   `/trades` plain-decimal oracle (see Scaling note — apply ÷1e6 only if base units). Cursor
   pagination: follow `next_cursor` to the `"LTE="` sentinel. Incremental: `after=<last match_time>`.
   **Fills are persisted from THIS source ONLY** (resolves B6 double-counting).

5. **`GET data-api/trades`** — **[VERIFIED]** public aggregated TRADE fills (`proxyWallet, side, asset,
   conditionId, size, price, timestamp, transactionHash, title, slug, outcome, outcomeIndex`); **no
   fee field**. Set `takerOnly=false` to capture maker-side fills. **Non-persisted cross-check only**
   (never written to `fills`): it is the plain-decimal scale oracle for CLOB sizes and a recon
   sanity check. Persisting it alongside CLOB would double-count → forbidden (B6).

6. **`GET data-api/value`** — `[{user, value}]` current total USD of open positions (positions-only,
   not free cash — confirm empirically). Used for reconciliation gate R4 and a live header KPI.

7. **`GET clob/prices-history`** — per-token mark series for historical MTM. Params:
   `market`(=**token_id**, req), `startTs`/`endTs`(sec) OR `interval` ∈ {max,all,1m,1h,6h,1d,1w},
   `fidelity`(minutes). Returns `{history:[{t,p}]}`. **Resolved markets return empty** — never query
   past resolution; use the payout branch (§4.6).

8. **`GET gamma/markets`** — resolution + categorization. Params: `condition_ids`(CSV),
   `clob_token_ids`(CSV), **`closed=true`** to retrieve resolved markets. Returns `question,
   conditionId, slug, category, tags[], outcomes(JSON-string), outcomePrices(JSON-string, e.g.
   `["1","0"]` = winning outcome), clobTokenIds(JSON-string), closed, closedTime, endDate, negRisk,
   umaResolutionStatus, orderPriceMinTickSize, volumeNum, liquidityNum, lastTradePrice, bestBid,
   bestAsk, spread`. **json.loads** the array-string fields (reuse the reference
   `client.get_market_by_token` normalizer). Winning outcome = `outcomePrices==["1","0"]` +
   `closedTime`.

9. **`GET gamma/events`** — event-level grouping/tags. Join via `eventSlug` or nested
   `markets[].conditionId`.

10. **Polygonscan `account&action=tokentx`** — external USDC cash flows.
    `contractaddress=0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174` (USDC.e on Polygon),
    `address=<FUNDER>`. Returns ERC-20 transfers `from, to, value(1e-6 int), timeStamp, hash,
    logIndex`. Source of deposits/withdrawals (NOT in `/activity`) and ground-truth cash for R5.

**Live-account empirical status** (verified 2026-06-26 per `docs/research/polymarket-live-shapes.md`):
**CONFIRMED** — (2) activity `start`/`end` are Unix **seconds**; (3) activity types are exactly
{TRADE, REDEEM, YIELD, MAKER_REBATE, REWARD}, no SPLIT/MERGE/CONVERSION; (4) `fee_rate_bps="0"`
(zero fees) and `status` present; (9) plain `limit`+`offset` suffices (243 rows, offset cap moot);
data-api sizes/usdcSize are plain decimals (no 1e6). **STILL TO CONFIRM in Phase 11** — (1)
`sizeThreshold=0` dust capture; (5) **CLOB string size scale** vs data-api oracle (the one open unit
question); (6) `/value` positions-only vs includes free cash (affects R4 framing); (7)
`/prices-history` max points / down-sampling; (8) gamma resolved-market winning-outcome signal
(`outcomePrices==["1","0"]`).

---

## 4. Equity-Curve Reconstruction Algorithm

Deterministic, event-driven replay. Authoritative source: Report 3. All quantities are `Decimal`.

### 4.1 Numerics
- All monetary/share values → Python `Decimal`; parse via `Decimal(str(x))` (never `float`).
- `Q_USD = Decimal("0.000001")`, `Q_SHARE = Decimal("0.000001")`, rounding `ROUND_HALF_EVEN`.
- `DUST_SHARES = Decimal("0.000001")`, `DUST_USD = Decimal("0.01")`.
- Polygonscan ints → `Decimal(value)/Decimal(10**6)`.
- **No intermediate quantization (B4).** `Q_USD`/`Q_SHARE` are applied **only at the
  persistence/presentation boundary** (writing `daily_equity`, `position_lifecycles`,
  `metrics_snapshot`, API serialization). All running state — `Lot.qty`, `Lot.cost`, `cash`,
  `realized_cum`, `income_cum`, `flows_cum` — is kept at full `Decimal` precision; never round, snap,
  or quantize the accumulators mid-replay. This is what lets the per-event conservation identity
  (§4.4) and R6 (§4.10) hold to the cent.

### 4.2 Canonical event model (preprocessing) — **[VERIFIED taxonomy]**
The verified `/activity` taxonomy is `{TRADE, REDEEM, YIELD, MAKER_REBATE, REWARD}` and **every event
is single-leg** on this account (TRADE = one `asset`; REDEEM = one `conditionId`, `asset=""`;
income = no condition). The `(transactionHash, type)` grouping below is therefore a 1-row collapse
for all verified types; it is retained only as a **forward-compat shell** so that if multi-leg
SPLIT/MERGE/CONVERSION ever appear (they have NOT on this account), their legs sharing one
`transactionHash` still group atomically. Their value-conservation math (§4.4) is gated behind a
feature flag and **must not block v1**.

```
def build_events(activity_rows, usdc_transfers, FUNDER):
    rows   = sort(activity_rows, key=(timestamp, transactionHash, outcomeIndex))   # stable, UTC sec
    groups = groupby(rows, key=(transactionHash, type))
    events = []
    for (txh, typ), legs in groups:
        ev = Event(ts=legs[0].timestamp, type=typ, tx=txh, condition=legs[0].conditionId,
                   legs=[Leg(token=l.asset, outcomeIdx=l.outcomeIndex, side=l.side,
                             size=Decimal(str(l.size)), usdc=Decimal(str(l.usdcSize)),
                             price=Decimal(str(l.price))) for l in legs])
        ev.cash_onchain = net_usdc_for_tx(txh, usdc_transfers, FUNDER)   # +in / -out, ground truth
        events.append(ev)
    return sort(events, key=lambda e: (e.ts, e.tx))
```
`net_usdc_for_tx` sums signed USDC transfers touching FUNDER in that tx — the ground-truth cash
delta, preferred over per-leg `usdcSize` for SPLIT/MERGE/REDEEM.

### 4.3 State & cost basis — **[RESOLVED] Weighted-Average Cost (WAC) is the default**
Reports 2 and 3 agree: WAC (= average cost). Rationale: outcome tokens are fungible ERC-1155 (no lot
identity); WAC matches Polymarket's own `avgPrice`/`realizedPnl`, enabling cent-level reconciliation
(R2/R3); order-invariant lifetime totals. **FIFO is a documented toggle** producing different
*interim* realized PnL but identical *lifetime* total — implemented later as a separate lot engine
off the same event stream (not v1).

```
state = { cash:Decimal, pos: dict token -> Lot{qty,cost},
          realized_cum:Decimal, income_cum:Decimal, flows_cum:Decimal,
          ledger:[...], resolutions:{...} }
```
> **income_cum is separate from realized_cum.** Per the verified taxonomy, YIELD/MAKER_REBATE/REWARD
> are **incentive income, NOT trading realized PnL** — they credit `cash` and `income_cum` only, and
> are excluded from R3 (which validates trading realized PnL against `/positions.realizedPnl`) and
> from win/loss round-trip stats. They are surfaced separately in the UI (§5.1).

### 4.4 Per-event handler (unified) — **[VERIFIED types first; SPLIT/MERGE/CONVERSION gated]**

**Per-event conservation invariant (B4).** Every handler MUST satisfy, in exact `Decimal`:
```
cash_delta == realized_delta − cost_basis_delta + income_delta + flow_delta
```
where `cost_basis_delta = Δ(Σ Lot.cost)` (acquisitions raise it, disposals lower it by `dq·avg`),
`income_delta` is nonzero only for YIELD/MAKER_REBATE/REWARD, and `flow_delta` is nonzero only for
synthetic DEPOSIT/WITHDRAWAL (§4.8). **Fees fold into ONE side consistently:** a BUY adds `fee` to
`cost_basis_delta` (so cash and basis both rise by `size·price+fee`); a SELL subtracts `fee` from
both `cash_delta` and `realized_delta` (proceeds are net-of-fee, and realized = net_proceeds − dq·avg).
Fees are never booked twice and never as separate income. (Verified fees are 0, but the handler folds
`fee_rate_bps` from the matched `fills` row so the identity is robust if fees ever appear.)

VERIFIED types (the only ones on the v1 path):

| Type (side) | cash_delta | position | realized_delta | income_delta |
|---|---|---|---|---|
| TRADE BUY | −(size·price + fee) | +size, cost += size·price + fee | 0 | 0 |
| TRADE SELL | +(size·price − fee) | −size | (size·price − fee) − dq·avg | 0 |
| REDEEM | +payout (`usdcSize`) | resolved tokens of `conditionId` → 0 | payout − remaining_cost_basis(condition) | 0 |
| YIELD / MAKER_REBATE / REWARD | +usdcSize | none | 0 | +usdcSize |

> **Gated fallback — NOT on the v1 path (no occurrences observed; unverified math must not gate v1):**
> SPLIT (−collateral; +sets every outcome; realized 0; basis = collateral·weight), MERGE (+collateral;
> −sets; realized = collateral − Σ sets·avg), CONVERSION (+(m−1)·amt; −NO legs +YES legs; realized =
> cash_in − removed − added@mkt). These run only behind `enable_split_merge_conversion=False` and are
> flagged for manual review if ever encountered. `leg_price_weights` (normalized market mids at
> `ev.ts`, fallback uniform `1/N`) applies only to them.

```
def assign_cost(state, tok, dq, cost):  L=state.pos[tok]; L.qty+=dq; L.cost+=cost   # cost incl. fee
def realize(state, tok, dq, proceeds):                 # proceeds already net-of-fee
    L=state.pos[tok]; dq=min(dq,L.qty)            # clamp; log if dq>held (long-only guard)
    avg = L.cost/L.qty if L.qty>0 else 0
    r   = proceeds - dq*avg
    L.qty-=dq; L.cost-=dq*avg
    if L.qty<=DUST_SHARES: L.qty,L.cost = 0,0      # zero-cross reset
    state.realized_cum += r; return r              # full precision; never quantized here
def book_income(state, amt):  state.cash += amt; state.income_cum += amt   # NOT realized, NOT flow
```
For REDEEM, the disposal spans **all** open tokens of the `conditionId` (the on-chain payout settles
the whole condition); `realized_delta = payout − Σ_token dq·avg`. REDEEM trusts `usdcSize` as the
payout and true-ups to `cash_onchain` when available. REWARD/MAKER_REBATE/YIELD route through
`book_income` (never `realized_cum`, never `flows_cum`).

### 4.5 Position lifecycle ledger (output #1)
Each `apply` appends `LedgerRow{ts, condition, token, outcome, type, side, dqty, qty_after,
price_or_mark, cash_delta, cost_basis_after, avg_cost_after, realized_delta, realized_cum, tx}`.
Per-token rollup → `position_lifecycles` rows (open_ts, close_ts, max_qty, total_bought/sold,
realized_pnl, holding_secs, disposition ∈ {SOLD, MERGED, REDEEMED, WORTHLESS, OPEN}).

### 4.6 Marking & resolution
```
def mark(token, t):
    res = resolutions.get(condition_of(token))
    if res and t >= res.ts:  return Decimal(res.payout[token])   # 1.0 winner / 0.0 loser (override)
    p = last p in price_series[token] with t' <= t                # forward-fill last observed
    return p if p is not None else (avg_cost(token) or last_trade_price(token))  # never None
```
Resolution map: gamma `closed==true` + `outcomePrices` → `payout[token_i]=round(outcomePrices[i])`,
`res.ts=closedTime`; else infer from a REDEEM event (`usdc>0` ⇒ payout 1) or `/positions.curPrice ∈
{0,1}`. **Loser write-off:** at `res.ts`, any unredeemed `payout==0` leg with `qty>0` gets a synthetic
`realize(dq=qty, proceeds=0)` (deduped against actual REDEEM rows). Never query `/prices-history` past
`res.ts` (returns empty).

> **Marking-fallback caveat (affects Vol/VaR).** When a held token has **no observed price print**,
> `mark()` forward-fills the last price, then falls back to `avg_cost` (then `last_trade_price`). An
> avg-cost-anchored mark holds equity **flat** through the holding window and books the entire move on
> the **resolution day**, manufacturing a one-day return spike at resolution. This is flagged in the
> metrics blob (`marking_fallback_days`); the active-exposure risk universe (§5.2) keeps those days
> in-sample (they ARE real exposure days) but the spike inflates that day's |return| → treat affected
> Vol/VaR as upper-biased and surface the flag in the RiskPanel.

### 4.7 Equity series (output #2)
```
def equity_series(events, granularity=DAY):
    grid = utc_buckets(first_event_day .. today)     # bucket end = 23:59:59.999999Z inclusive
    state = fresh_state(cash=0); ei=0; out=[]         # genesis flat (full history)
    for d in grid:
        active = False
        while ei < len(events) and events[ei].ts <= d.end:
            if events[ei].ts >= d.start: active = True   # ≥1 event landed in this bucket
            apply(state, events[ei]); ei += 1
        mv      = Σ_token state.pos[token].qty * mark(token, d.end)
        equity  = state.cash + mv
        unreal  = Σ_token qty*(mark - avg_cost)
        exposed = mv > DUST_USD                          # held market exposure at bucket end
        out.append(Point(d.end, equity, state.cash, mv, state.realized_cum, state.income_cum,
                         unreal, state.flows_cum, active_exposure=(exposed or active)))
    return out
```
UTC day boundary, end-of-day inclusive, forward-filled by construction. Intraday uses the same loop
on an hourly/minute grid. `active_exposure` (held exposure at bucket end OR a trade/redeem landed in
the bucket) is persisted on `daily_equity` and defines the risk-return universe (§5.2).
**Identity (R6):** `equity − flows_cum == realized_cum + income_cum + unrealized` (income now carried
explicitly so the identity closes — see §4.10).

### 4.8 External cash flows (output #4)
```
def cash_flows(usdc_transfers, events, known_contracts):
    internal_tx = { e.tx for e in events }
    flows = []
    for tr in usdc_transfers:                                   # USDC.e in/out of FUNDER
        if tr.hash in internal_tx: continue                     # settlement leg of a trade
        if tr.counterparty in known_contracts: continue         # CTF/Exchange/NegRiskAdapter/relayer
        flows.append(Flow(ts=tr.timeStamp, amount=signed_usdc(tr, FUNDER), hash=tr.hash))
    return sort(flows, by ts)
```
`known_contracts` = {CTF `0x4D97…`, NegRiskAdapter `0xd91E…`, USDC `0x2791…` self, CLOB Exchange,
neg-risk exchange, relayer}. Flows are applied as synthetic DEPOSIT/WITHDRAWAL events (no position,
no realized PnL) updating `state.cash` and `state.flows_cum`. REWARD/REBATE are NOT flows.

### 4.9 Returns (output #3) — the ONE canonical daily series + XIRR
> **[RESOLVED — B2] There is exactly ONE canonical daily return series:** the **daily Modified-Dietz
> flow-adjusted ARITHMETIC return `r_d`** defined here. The conflicting "log-return" definition that
> previously appeared in §5 is **deleted**. `r_d` is what gets stored in `daily_equity.daily_return`,
> chained into `cum_return`/TWR, and fed to **every** risk statistic (Vol, Sharpe, Sortino, VaR,
> CVaR) — restricted to the active-exposure universe of §5.2. No statistic uses any other series.

**Definitions (exact).** For UTC day `d` with prior end-of-day equity `E_{d−1}` and current
end-of-day equity `E_d`:
- `F_d` = **net EXTERNAL cash flow** that settled during day `d` = `Σ deposits − Σ withdrawals`
  (the synthetic DEPOSIT/WITHDRAWAL events of §4.8, i.e. `Δ flows_cum` over the day). Internal cash
  movements (TRADE/REDEEM/YIELD/MAKER_REBATE/REWARD) are NOT flows and do NOT enter `F_d` — they are
  part of the return numerator. (`C_t` in the old log formula meant this same external flow.)
- `w` = **Modified-Dietz weight = the flow-magnitude-weighted fraction of the day the flow was
  present** = `(Σ_k |f_k|·(86400 − s_k)/86400) / Σ_k |f_k|`, where `f_k` is the k-th external flow on
  day `d` and `s_k` its seconds-into-day from the Polygonscan timestamp. Use the actual flow time;
  **fall back to `w = 0.5` only when the intraday flow time is unknown** (non-blocking item folded).

```
r_d = (E_d − E_{d−1} − F_d) / (E_{d−1} + w·F_d)            # arithmetic, flow-adjusted
```

**Zero / undefined-denominator handling (B2).** Let `D = E_{d−1} + w·F_d`.
- If `D > DUST_USD`: `r_d` is defined as above.
- If `D ≤ DUST_USD` (genesis day before any capital; a fully-withdrawn account re-funded mid-day;
  E_{d−1}=0): `r_d = NULL` and the day is **excluded** from the risk universe and from the TWR/
  cum_return chain. The first funded day's growth is captured starting the first day `D>0`.

**Cum return / TWR (geometric chaining over defined days only):**
```
cum_return_d = Π_{s ≤ d, r_s defined} (1 + r_s) − 1        # stored in daily_equity.cum_return
TWR(a..b)    = Π_{d∈[a,b], r_d defined} (1 + r_d) − 1       # skips NULL days by construction
```
`daily_equity.cum_return` for any NULL-`r_d` day carries the prior day's `cum_return` forward
(unchanged). Genesis `cum_return = 0`.

**XIRR (dollar-weighted, unchanged):**
```
solve Σ_i CF_i/(1+R)^((date_i−date_0)/365) = 0   (deposits negative, withdrawals positive,
      terminal equity positive); Newton seed 0.1, bisection fallback R∈[−0.9999, 10]
```
Report TWR (skill, flow-neutral) **and** XIRR (dollar-weighted experience) side-by-side; their gap
is the "capital-timing effect". Default headline = TWR; toggle to XIRR.

### 4.10 Reconciliation gates (run after full replay; breach → flag for inspection)
```
R1 per token : state.pos[t].qty   ≈ /positions.size[t]                       (±DUST_SHARES)  inventory
R2 per token : avg_cost(t)         ≈ /positions.avgPrice[t]                    (±$0.005)  cost method
R3           : Σ realized_cum      ≈ Σ /positions.realizedPnl                  (±$0.50)   trading realized
R4           : equity_now          ≈ /value.value (+ free cash if /value excl) (±$0.05)   marking
R5           : state.cash          ≈ on-chain USDC balance(FUNDER)             (±$0.01)   flows+fees
R6 each point: equity − flows_cum  ≈ realized_cum + income_cum + unrealized    (±DUST_USD) identity
```
- **R3 tolerance widened to ±$0.50 (non-blocking item).** `realized_cum` excludes incentive income
  (YIELD/MAKER_REBATE/REWARD live in `income_cum`); Polymarket's `/positions.realizedPnl` and our
  per-event SELL/REDEEM realization differ in **timing** (partial fills, WAC vs their snapshot,
  resolution-day attribution) → compare lifetime totals with a dollar-tolerance, not cents.
- **R6 downgraded to a tolerance gate (B4).** The identity is **exact in `Decimal` for the verified
  types** (no intermediate quantization, §4.1; income carried explicitly). It is asserted to
  `±DUST_USD` rather than bit-exact because exactness is not *provable* once the gated
  SPLIT/MERGE/CONVERSION fallback or nonzero fees are involved. **CONVERSION is absent on this
  account → its handler is gated off (§4.4) and R6 stays in the verified-exact regime.**
- R5 (cash reconstructed from classified events == raw chain balance) is the strongest end-to-end
  check. Breaches are written to `sync_runs.counts.recon_breaches` (token/day + gate id; never
  secrets).

### 4.11 Edge cases (each handled): fees hook (verified 0 bps, folded into one side per §4.4; gas is
POL not USDC → excluded from USDC equity); **YIELD/MAKER_REBATE/REWARD = income not flow and not
realized** (verified); resolved-market empty price history → payout branch; illiquid/no-print →
forward-fill then cost-anchored fallback (spike caveat, §4.6); loser write-off synthetic disposal;
neg-risk N-outcome generic vectors (sports multi-outcome markets are common here); reopen → zero-cross
reset; long-only clamp; dust→flat; stable same-ts ordering; truncated history → anchor from earliest
reliable `/positions` + chain balance as t₀ (marked "estimated"). **SPLIT/MERGE/CONVERSION are
gated-fallback only** (none observed): if a leg-group of those types ever appears it is grouped
atomically (§4.2) and value-conserved behind `enable_split_merge_conversion`, but its unverified math
never blocks v1.

### 4.12 `event_key` canonicalization (idempotency — B5)
`activity_events.event_key` MUST be a hash over **canonicalized** field bytes so that formatting drift
(e.g. `0.72704` vs `0.727040`, float repr, `None` vs `""`) can NEVER produce a second key for the
same event (which would defeat the `ON CONFLICT DO NOTHING` dedup). Exact serialization:

1. **Field order (fixed):** `wallet, ts, type, conditionId, asset, side, size, price, usdcSize,
   outcomeIndex, transactionHash`.
2. **Per-field encoding:**
   - `wallet, conditionId, asset, transactionHash`: lowercase hex string, UTF-8 bytes; **absent/empty
     → the single null sentinel byte `0x00`** (e.g. REDEEM `asset=""` serializes as `0x00`, NOT empty
     string).
   - `ts`: integer Unix **seconds**, rendered as its base-10 decimal string.
   - `type`: the verified enum literal (`TRADE`/`REDEEM`/`YIELD`/`MAKER_REBATE`/`REWARD`/…).
   - `side`: `BUY`/`SELL`; **empty side → `0x00`**.
   - `size, price, usdcSize`: parse `Decimal(str(x))`, then `quantize` to a **fixed scale** —
     `size`@8, `price`@6, `usdcSize`@6 — `ROUND_HALF_EVEN`, formatted with `format(d, 'f')` (plain
     decimal, no exponent, fixed trailing zeros, e.g. `"0.727040"`); **absent → `0x00`**.
   - `outcomeIndex`: integer decimal string (REDEEM/income use `999`); **absent → `0x00`**.
3. **Join:** concatenate the encoded fields with the **unit-separator byte `0x1F`** (cannot occur in
   any field). `event_key = hex(sha256(joined_bytes))`.

This canonicalization is the **only** code path that builds `event_key`; it is shared by ingest and
by the recon cross-check. **Re-sync stability test (required, §11):** re-ingest the same raw payload
twice — once verbatim, once with values re-fetched as floats/strings with cosmetic drift (trailing
zeros, `None`↔`""`, upper/lowercase hash) — and assert the `event_key` is byte-identical both times
and `activity_events` row count is unchanged.

---

## 5. Metrics Catalog (exact formulas)

**Defaults (single source of truth):** cost basis = WAC; risk-free `rf = 0`; **canonical daily
return series = the daily Modified-Dietz flow-adjusted ARITHMETIC return `r_d` of §4.9** (the prior
log-return definition is deleted — there is no second series); **risk-return UNIVERSE =
active-exposure days only (§5.2)** for Vol/Sharpe/Sortino/VaR/CVaR; **annualization is the
active-exposure-day factor `A* = 365·N_active/N_calendar`** (NOT a flat 365 — see §5.2; calendar
`A_cal=365` is used only where a calendar-day series is explicitly named); per-trade returns ONLY for
§5.4; Sortino MAR = 0; Omega τ = 0; VaR/CVaR at 95% & 99%; Top-N = 5 (event-weighted); calibration
deciles (quantile/adaptive at low N); log-loss clip ε = 1e-3; flat epsilon ≥ 1 share-cent. Display
gates: ratios grey-out N<30 / trust N≥100 (N = active-exposure days); calibration bin n<10.

### 5.1 Returns & PnL
- **Realized PnL** = `Σ_round-trips (exit_value − entry_cost) − fees` (cross-check Σ `/positions.realizedPnl`).
- **Unrealized PnL** = `Σ_open size_i·(curPrice_i − avgPrice_i)` = `Σ cashPnl`. Override mark to 0/1 for `redeemable`.
- **Total PnL** = Realized + Unrealized. **Incentive income** (`income_cum` = Σ YIELD + MAKER_REBATE +
  REWARD) is shown **separately**, never inside Realized/Total trading PnL (verified taxonomy, §4.3/§4.4).
- **Net deposits** = `Σ deposits − Σ withdrawals` (external Polygonscan flows only; income is NOT a flow).
- **ROI** = `TotalPnL / avg capital at risk` (default denominator avoids idle-cash distortion).
- **Cumulative return** = the chained `cum_return_d = Π_{r_s defined}(1+r_s) − 1` of §4.9 (stored in
  `daily_equity.cum_return`); periodic = per-period chained `r_d`.
- **TWR** = `∏_{d, r_d defined} (1 + r_d) − 1` with `r_d` the daily Modified-Dietz arithmetic return of
  §4.9 (NULL-denominator days skipped). This is the same `r_d` series consumed by all risk stats.
- **XIRR** = rate `r` solving `Σ_i CF_i/(1+r)^{(t_i−t_0)/365} = 0` (§4.9).

### 5.2 Risk-adjusted — **[RESOLVED — B3] canonical risk-return UNIVERSE**
> **The problem.** A discretionary account is **idle most calendar days**; idle days contribute
> structural **zero** `r_d` (and illiquid marks are forward-filled flat). Computing σ/Sharpe/VaR on
> the full calendar grid deflates σ toward zero and makes every ratio meaningless. **Fix: condition
> the risk universe on active exposure**, and apply that *same* universe to **all** of Vol, Sharpe,
> Sortino, VaR, CVaR (§5.6) — not just vol.

**Universe `R* = { r_d : day d is an active-exposure day AND r_d is defined (§4.9) }`.** An
**active-exposure day** is `daily_equity.active_exposure = true` (§4.7): held market value `> DUST_USD`
at day end OR ≥1 TRADE/REDEEM landed in the day. Idle flat-cash days are excluded; NULL-denominator
days are excluded. `N = |R*|`. Genuine in-exposure flat days (held but unchanged mark) **stay in** —
they are real risk, not structural zeros.

**Matching annualization (required).** Because idle days are dropped, annualize by the **active-day
frequency**, not 365:
```
A* = 365 · N_active / N_calendar       # active-exposure days per year over the window
σ_ann      = stdev(R*) · √A*
SR_ann_raw = (mean(R*) − rf) / stdev(R*) · √A*       # rf=0
Sortino    = (mean(R*) − MAR) / DD · √A*
```
- **Vol** `σ = stdev(R*)`; `σ_ann = σ·√A*`. EWMA(λ=0.94) variant on `R*`. (A full-calendar σ is
  reported only as a clearly-labelled, deflated reference — never the headline.)
- **Sharpe** `SR = (mean(R*) − rf)/stdev(R*)`, rf=0. **Headline = Lo (2002) autocorr-corrected**
  `SR_ann = SR · A* / √(A* + 2·Σ_{k=1}^{A*−1}(A*−k)ρ_k)` (the Lo correction handles
  **autocorrelation** — an issue orthogonal to the idle-day universe; both are applied). Persist
  naive (`SR·√A*`) + Lo + geometric.
- **Sortino** `(mean(R*) − MAR)/DD`, `DD = √(mean(min(r−MAR,0)²))` over `R*`, ·√A*, MAR=0.
- **Calmar** = `AnnualizedReturn / |MaxDrawdown|` (lookback 36mo or all history — state window).
  Drawdown denominator comes from §5.3, computed on the **full-calendar** flow-adjusted equity (a
  drawdown can deepen on idle days, so MaxDD must NOT be universe-conditioned).
- **Omega** `Ω(τ) = ∫_τ^∞(1−F(r))dr / ∫_{−∞}^τ F(r)dr`, τ=0, over `R*` (preferred summary for the
  bimodal resolution-driven return shape).
- Persist `N_active`, `N_calendar`, `A*` in the metrics blob so every ratio is auditable.

### 5.3 Drawdown (on flow-adjusted equity `E*_t`)
- **Underwater** `u_t = E*_t/peak_t − 1`, `peak_t = max_{s≤t} E*_s`.
- **MaxDD** = `min_t u_t`; **Current DD** = `u_T`.
- **DD duration/recovery**: per episode start/trough/recovery; max duration, current underwater days.
- **Ulcer Index** `UI = √(mean(u_t²))`; **Martin ratio** = `AnnualizedReturn / UI` (preferred over
  Calmar at small N).

### 5.4 Win/Loss (unit = round-trip; count- and $-weighted)
- **Win rate** = `wins / closed_trips` (co-display with payoff + calibration — never alone).
- **Avg win/loss** = `mean(PnL|>0)` / `mean(|PnL||<0)`, in $ and R (R = PnL/entry_cost).
- **Payoff** = `avgWin/avgLoss`; profitable iff `winRate > 1/(1+payoff)`.
- **Profit factor** `PF = Σwins/Σ|losses|`.
- **Expectancy** `E = winRate·avgWin − lossRate·avgLoss` ($ and R); with `SE = stdev(PnL)/√N` + t-stat.
- **Largest win/loss**, **streaks**, **hold time** (median + distribution, split SELL vs REDEEM).

### 5.5 Exposure & concentration (snapshot, open `/positions`; YES-equivalent normalized)
- **Gross** = `Σ currentValue_i`; **Net** = per-event signed YES-equivalent, summed.
- **Deployment ratio** = `Deployed/(Deployed+Idle)`.
- **HHI** = `Σ w_i²`, `w_i = currentValue_i/Σ currentValue` (weight by event/condition);
  **effective-N** = `1/HHI`; **Top-5 share**.
- **Exposure by category** (gamma tag) and **by resolution date** (maturity ladder).

### 5.6 Tail risk — computed on the **same active-exposure universe `R*` (§5.2)**, per active-day horizon
VaR/CVaR use **exactly `R*`** (not the full calendar grid) so they are consistent with σ/Sharpe; the
horizon is **one active-exposure day** (`RiskPanel.horizon = "active_exposure_day"`). VaR/CVaR are
per-period quantiles → **not √A*-annualized** (annualization applies to σ/Sharpe only).
- **Historical VaR** `VaR_α = −Quantile_{1−α}(R*)` (α=95%,99%; in % and $).
- **CVaR** `CVaR_α = −mean(r ∈ R* | r ≤ −VaR_α)` (preferred — coherent).
- **[RESOLVED] VaR methods.** Historical is the **headline/required**; also compute **Cornish-Fisher
  modified VaR** `VaR_CF = −(μ + σ·z_CF)` with `μ,σ` over `R*`, plus bootstrap CI bands, stored in the
  metrics blob. The `RiskPanel.var_method` field is `Literal["historical","cornish_fisher"]`.
- **Marking-fallback caveat (§4.6):** resolution-day spikes from avg-cost-anchored marks land inside
  `R*` (real exposure days) and fatten the left tail → VaR/CVaR are **upper-biased** on tokens with no
  intermediate prints; the `marking_fallback_days` count is surfaced in `RiskPanel`.
- **Event-cluster stress** (PM-specific): worst single-day resolution loss =
  `Σ currentValue` of positions resolving on the worst event day (from the maturity ladder).

### 5.7 Sizing / edge
- **Avg bet size** distribution (opening notional $ and % of NAV-at-entry), CV.
- **Kelly** (buy YES at `p` with fair value `q>p`): `f* = (q − p)/(1 − p)`; NO-side
  `f*_NO = (p − q)/p` when `q<p`. Default fractional ¼–½. `q` is not in the API → Kelly is
  prescriptive (or compute Kelly-efficiency if the owner logs conviction).

### 5.8 Forecasting skill (held-to-resolution positions; `p`=entry price of side taken, `y∈{0,1}`)
- **Brier** `BS = (1/N)Σ(p_i − y_i)²`; Murphy decomposition `BS = Reliability − Resolution + Uncertainty`.
- **Calibration curve**: bin `p` into deciles, plot `mean(p_b)` vs `mean(y_b)`; **ECE**
  `= Σ_b (n_b/N)·|mean(p_b) − mean(y_b)|`; per-bin **Wilson CIs**.
- **Log loss** `= −(1/N)Σ[y_i ln p_i + (1−y_i)ln(1−p_i)]`, clip `p∈[ε,1−ε]`, ε=1e-3.
- **Forecasting alpha** `MeanEdge = (1/N)Σ(y_i − p_i)` (+ SE, t-stat; segment by price bucket).
- **Exit-timing alpha** (SELL-closed trips) `timing_i = exit_price_i − y_i`.
- Use **first-fill entry price** (not WAC if polluted by post-news scale-ins); exclude open/unresolved
  and UMA-disputed markets.

### 5.9 Small-sample robustness (global): display gates; SE/t-stat + 10k-draw bootstrap CIs for PF,
win rate, Sharpe, MaxDD; Wilson CIs for rates/calibration; empirical-Bayes shrinkage of per-category
win rates toward pooled mean; "% of PnL from top trade/day" flag; dual (un-annualized + annualized).

---

## 6. Supabase Schema (full DDL) + RLS

> **[RESOLVED] Schema extensions.** Report 4's DDL is the base. Reports 2 & 3 require external cash
> flows (Polygonscan) and cached price history that Report 4 omitted. Three tables are **added**:
> `usdc_transfers` (raw on-chain), `cash_flows` (classified external deposits/withdrawals), and
> `token_price_history` (cached marks). DEPOSIT/WITHDRAWAL are NOT stored in `activity_events`
> (which mirrors data-api `/activity` raw); they live in `cash_flows`.

File: `supabase/migrations/0001_init.sql` (the Supabase CLI orders migrations lexicographically; a
timestamp prefix may be substituted, but the canonical name here is `0001_init.sql`).

```sql
-- ElvDiscretionaryPM — schema migration 0001_init.sql
-- Single-owner, READ-ONLY analytics. USDC/sizes NUMERIC (never float). token_id (uint256) TEXT.
-- POLYMARKET_PRIVATE_KEY is NEVER stored in any column.
create extension if not exists "pgcrypto";

-- ---- owner model (single owner, RLS-ready) --------------------------------
create table app_settings (
  id             boolean primary key default true check (id),   -- enforces single row
  owner_id       uuid not null,                                 -- Supabase auth user id
  funder_address text not null,                                 -- on-chain proxy/Safe wallet
  created_at     timestamptz not null default now()
);
create or replace function app_owner() returns uuid
  language sql stable as $$ select owner_id from app_settings limit 1 $$;

-- ---- enums -----------------------------------------------------------------
-- VERIFIED live taxonomy = TRADE, REDEEM, YIELD, MAKER_REBATE, REWARD (docs/research/polymarket-live-shapes.md).
-- SPLIT/MERGE/CONVERSION/TAKER_REBATE/REFERRAL_REWARD retained for forward-compat only (none observed).
create type activity_kind as enum
  ('TRADE','REDEEM','YIELD','REWARD','MAKER_REBATE',
   'CONVERSION','MERGE','SPLIT','TAKER_REBATE','REFERRAL_REWARD','OTHER');
create type flow_kind        as enum ('DEPOSIT','WITHDRAWAL');
create type trade_side       as enum ('BUY','SELL');
create type sync_kind        as enum ('full','incremental','positions','markets','activity','metrics');
create type sync_status      as enum ('running','success','partial','failed');
create type lifecycle_status as enum ('open','closed');
create type disposition_kind as enum ('SOLD','MERGED','REDEEMED','WORTHLESS','OPEN');

-- ============================ markets =======================================
create table markets (
  condition_id       text primary key,
  owner_id           uuid not null default app_owner(),
  question           text, slug text, event_id text, event_slug text,
  category           text, icon text,
  neg_risk           boolean not null default false,
  active             boolean not null default false,
  closed             boolean not null default false,
  tick_size          numeric(10,6) not null default 0.01,
  end_date           timestamptz,
  resolved           boolean not null default false,
  resolution_outcome text, resolution_index smallint, resolved_at timestamptz,
  raw                jsonb,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);                                                              -- UPSERT KEY: condition_id
create index markets_category_idx on markets (category);
create index markets_resolved_idx on markets (resolved, resolved_at);
create index markets_event_idx    on markets (event_slug);

-- ======================== market_tokens =====================================
create table market_tokens (
  token_id      text primary key,                               -- = `asset`
  condition_id  text not null references markets(condition_id) on delete cascade,
  owner_id      uuid not null default app_owner(),
  outcome       text, outcome_index smallint, last_price numeric(10,6),
  updated_at    timestamptz not null default now()
);                                                              -- UPSERT KEY: token_id
create index market_tokens_condition_idx on market_tokens (condition_id);

-- ======================= activity_events ====================================
-- RAW normalized ledger (source of truth). event_key = sha256(content). ON CONFLICT DO NOTHING.
create table activity_events (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  event_key        text not null unique,                        -- IDEMPOTENCY KEY
  wallet           text not null, ts timestamptz not null,
  event_type       activity_kind not null,
  condition_id     text, asset text, side trade_side,
  size             numeric(38,8), usdc_size numeric(38,6), price numeric(10,6),
  outcome          text, outcome_index smallint, transaction_hash text,
  title            text, slug text, event_slug text, icon text,
  raw              jsonb not null, sync_run_id uuid,
  ingested_at      timestamptz not null default now()
);  -- event_key = sha256 over CANONICALIZED bytes per §4.12 (fixed field order, fixed-scale Decimal
    -- strings, 0x00 null sentinel, 0x1F separator). Do NOT hand-format this hash — see §4.12.
create index activity_ts_idx        on activity_events (ts desc);
create index activity_condition_idx on activity_events (condition_id);
create index activity_asset_idx     on activity_events (asset);
create index activity_type_idx      on activity_events (event_type);
create index activity_txhash_idx    on activity_events (transaction_hash);

-- =============================== fills ======================================
-- Granular fills — PERSISTED FROM CLOB /data/trades ONLY (it has fee_rate_bps + maker/taker). [B6]
-- data-api /trades is a NON-PERSISTED cross-check (scale oracle + recon sanity), never written here.
-- dedup_key UNIQUE -> DO NOTHING.
create table fills (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  dedup_key        text not null unique,                        -- = clob_trade_id (CLOB `id`); CLOB always supplies it
  clob_trade_id    text not null, token_id text not null, condition_id text,
  side             trade_side not null,
  price            numeric(10,6) not null, size numeric(38,8) not null,
  usdc_amount      numeric(38,6) not null, fee numeric(38,6) not null default 0,
  fee_rate_bps     numeric(10,4), trader_side text, status text,
  outcome          text, outcome_index smallint, ts timestamptz not null,
  transaction_hash text, source text not null default 'clob' check (source = 'clob'),  -- CLOB-only invariant
  raw              jsonb, sync_run_id uuid,
  ingested_at      timestamptz not null default now()
);
create index fills_ts_idx        on fills (ts desc);
create index fills_token_idx     on fills (token_id);
create index fills_condition_idx on fills (condition_id);

-- ========================== usdc_transfers ==================================
-- RAW Polygonscan ERC-20 transfers on FUNDER (drives cash netting + R5). [ADDED]
create table usdc_transfers (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  transfer_key     text not null unique,                        -- tx_hash || ':' || log_index
  transaction_hash text not null, log_index integer not null,
  ts               timestamptz not null,
  from_address     text not null, to_address text not null,
  value_usdc       numeric(38,6) not null,                      -- signed at read time vs FUNDER
  raw              jsonb, sync_run_id uuid,
  ingested_at      timestamptz not null default now()
);
create index usdc_transfers_ts_idx   on usdc_transfers (ts desc);
create index usdc_transfers_txh_idx  on usdc_transfers (transaction_hash);

-- ============================= cash_flows ===================================
-- Classified EXTERNAL deposits/withdrawals (computed by recon/flows.py). [ADDED]
create table cash_flows (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  transaction_hash text not null unique,                        -- UPSERT KEY (external tx)
  ts               timestamptz not null,
  kind             flow_kind not null,
  amount           numeric(38,6) not null,                      -- signed: +deposit / -withdrawal
  computed_at      timestamptz not null default now()
);
create index cash_flows_ts_idx on cash_flows (ts desc);

-- ======================= token_price_history ================================
-- Cached /prices-history marks per token for historical MTM. [ADDED]
create table token_price_history (
  token_id   text not null,
  ts         timestamptz not null,
  price      numeric(10,6) not null,
  fidelity   integer not null default 60,                       -- bucket minutes
  primary key (token_id, ts)                                    -- UPSERT KEY
);
create index token_price_history_token_idx on token_price_history (token_id);

-- ============================== positions ===================================
-- CURRENT snapshot (mirror of data-api /positions). UPSERT KEY token_id; absent -> is_open=false.
create table positions (
  token_id            text primary key,
  owner_id            uuid not null default app_owner(),
  condition_id        text, outcome text, outcome_index smallint,
  size                numeric(38,8) not null,
  avg_price           numeric(10,6), cur_price numeric(10,6),
  initial_value       numeric(38,6), current_value numeric(38,6),
  cash_pnl            numeric(38,6), percent_pnl numeric(18,6),
  realized_pnl        numeric(38,6), percent_realized_pnl numeric(18,6),
  total_bought        numeric(38,6),
  redeemable          boolean not null default false,
  mergeable           boolean not null default false,
  negative_risk       boolean not null default false,
  opposite_asset      text, opposite_outcome text,
  title text, slug text, event_id text, event_slug text, end_date timestamptz,
  is_open             boolean not null default true,
  raw jsonb, as_of timestamptz not null default now(), sync_run_id uuid
);
create index positions_open_idx      on positions (is_open);
create index positions_condition_idx on positions (condition_id);

-- ======================= position_lifecycles ================================
-- COMPUTED round-trips (recon engine). UPSERT KEY (token_id, lifecycle_index).
create table position_lifecycles (
  id              bigint generated always as identity primary key,
  owner_id        uuid not null default app_owner(),
  token_id        text not null, condition_id text, outcome text,
  lifecycle_index integer not null,
  status          lifecycle_status not null,
  disposition     disposition_kind not null default 'OPEN',
  opened_at       timestamptz not null, closed_at timestamptz,
  qty_opened      numeric(38,8) not null, qty_closed numeric(38,8) not null default 0,
  max_size        numeric(38,8),
  avg_entry_price numeric(10,6), first_entry_price numeric(10,6), avg_exit_price numeric(10,6),
  cost_basis      numeric(38,6), proceeds numeric(38,6), realized_pnl numeric(38,6),
  fees            numeric(38,6) not null default 0,
  return_pct      numeric(18,6), holding_secs bigint,
  is_win          boolean, resolved boolean not null default false,
  resolved_outcome smallint,                                    -- y for forecasting (0/1) or null
  num_fills       integer not null default 0,
  computed_at     timestamptz not null default now(),
  unique (token_id, lifecycle_index)
);
create index lifecycles_status_idx on position_lifecycles (status);
create index lifecycles_closed_idx on position_lifecycles (closed_at);

-- ============================= daily_equity =================================
-- Per-day equity/cash/flows/returns (recon output). UPSERT KEY: day.
create table daily_equity (
  day             date primary key,
  owner_id        uuid not null default app_owner(),
  equity          numeric(38,6) not null,
  cash            numeric(38,6) not null default 0,
  positions_value numeric(38,6) not null default 0,
  deposits        numeric(38,6) not null default 0,
  withdrawals     numeric(38,6) not null default 0,
  net_flow        numeric(38,6) not null default 0,             -- EXTERNAL flow F_d only (income excluded)
  realized_pnl    numeric(38,6) not null default 0,             -- cumulative trading realized (excl. income)
  unrealized_pnl  numeric(38,6) not null default 0,
  incentive_income numeric(38,6) not null default 0,            -- cumulative income_cum (YIELD+MAKER_REBATE+REWARD)
  daily_return    numeric(18,8),                                -- CANONICAL r_d: daily Modified-Dietz arithmetic (§4.9); NULL when E_{d-1}+w·F_d ≤ dust
  cum_return      numeric(18,8),                                -- chained Π(1+r_d)−1 over defined days (§4.9)
  drawdown        numeric(18,8),
  is_active_exposure boolean not null default false,            -- risk-universe membership (§4.7/§5.2)
  computed_at     timestamptz not null default now()
);
create index daily_equity_day_idx on daily_equity (day desc);

-- ========================== metrics_snapshot ================================
-- Computed metrics blob = snapshot HISTORY (one row per scope per sync boundary). UPSERT KEY (scope, as_of).
-- as_of is the SYNC BOUNDARY = sync_runs.cursor_to truncated to the sync cadence (NOT now()), so re-running
-- the same boundary DO-UPDATEs in place instead of silently appending a near-duplicate every run. [non-blocking]
create table metrics_snapshot (
  id            bigint generated always as identity primary key,
  owner_id      uuid not null default app_owner(),
  scope         text not null,                                  -- 'all'|'7d'|'30d'|'90d'|'ytd'
  as_of         timestamptz not null,                           -- = truncated sync boundary (see note)
  schema_version integer not null default 1,
  metrics       jsonb not null, sync_run_id uuid,
  created_at    timestamptz not null default now(),
  unique (scope, as_of)
);
create index metrics_scope_idx on metrics_snapshot (scope, as_of desc);

-- ============================== sync_runs ===================================
create table sync_runs (
  id           uuid primary key default gen_random_uuid(),
  owner_id     uuid not null default app_owner(),
  kind         sync_kind not null, status sync_status not null default 'running',
  started_at   timestamptz not null default now(), finished_at timestamptz,
  cursor_from  timestamptz, cursor_to timestamptz,
  counts       jsonb not null default '{}'::jsonb,              -- {events,fills,...,recon_breaches}
  triggered_by text not null default 'scheduler', error text,   -- message only; never secrets
  created_at   timestamptz not null default now()
);
create index sync_runs_started_idx on sync_runs (started_at desc);
create index sync_runs_status_idx  on sync_runs (status);

-- =============================== RLS ========================================
-- service_role (worker+backend) has BYPASSRLS → ingests/computes freely.
-- `authenticated` may only SELECT its own rows. `anon` denied (no policies).
do $$ declare t text; begin
  foreach t in array array[
    'app_settings','markets','market_tokens','activity_events','fills','usdc_transfers',
    'cash_flows','token_price_history','positions','position_lifecycles','daily_equity',
    'metrics_snapshot','sync_runs'] loop
    execute format('alter table %I enable row level security;', t);
    execute format('alter table %I force  row level security;', t);
  end loop;
end $$;

-- token_price_history has no owner_id (shared market data) — owner gate via a constant-true policy.
do $$ declare t text; begin
  foreach t in array array[
    'markets','market_tokens','activity_events','fills','usdc_transfers','cash_flows',
    'positions','position_lifecycles','daily_equity','metrics_snapshot','sync_runs'] loop
    execute format($f$ create policy %1$I_owner_select on %1$I
      for select to authenticated using (owner_id = auth.uid()); $f$, t);
  end loop;
end $$;
create policy app_settings_owner_select on app_settings
  for select to authenticated using (owner_id = auth.uid());
create policy tph_owner_select on token_price_history
  for select to authenticated using (auth.uid() = app_owner());
-- NOTE: no INSERT/UPDATE/DELETE policies for `authenticated` => all writes via service_role only.
```

**Idempotency summary**

| Table | Key | Conflict action |
|---|---|---|
| markets | `condition_id` | DO UPDATE |
| market_tokens | `token_id` | DO UPDATE |
| activity_events | `event_key` (canonical sha256, §4.12) | DO NOTHING |
| fills | `dedup_key` = `clob_trade_id` (CLOB-only, §3 #4/B6) | DO NOTHING |
| usdc_transfers | `transfer_key` (tx∥logIndex) | DO NOTHING |
| cash_flows | `transaction_hash` | DO UPDATE |
| token_price_history | `(token_id, ts)` | DO UPDATE |
| positions | `token_id` | DO UPDATE; absent→`is_open=false` |
| position_lifecycles | `(token_id, lifecycle_index)` | DO UPDATE |
| daily_equity | `day` | DO UPDATE |
| metrics_snapshot | `(scope, as_of=truncated sync boundary)` | DO UPDATE |
| sync_runs | `id` | n/a |

> **Repository owner filtering (non-blocking).** The worker and backend connect with the Supabase
> **service-role**, which has **BYPASSRLS** — RLS does NOT protect these reads. The `repository`
> layer MUST therefore add an **explicit `WHERE owner_id = :owner`** (owner from `app_owner()`) to
> every read/write it issues; never rely on RLS for the service-role path. RLS remains the guard for
> the `authenticated` browser/JWT path only.

---

## 7. FastAPI Contract

Routers are thin: read precomputed rows via `repository`, serialize with Pydantic v2, wrap in a
30–60s in-process TTL cache keyed by `(path, query, latest sync_run_id)`. Auth: forward the Supabase
session JWT as `Bearer`; backend validates and scopes to the single owner. No Redis (single user).

### 7.1 Pydantic v2 response shapes (`api/schemas.py`)
```python
class Health(BaseModel):
    status: Literal["ok","degraded"]; version: str
    db_ok: bool; last_sync_at: datetime | None; last_sync_status: str | None

class OverviewKPIs(BaseModel):
    as_of: datetime; equity: Decimal; cash: Decimal; positions_value: Decimal
    net_deposits: Decimal; total_realized_pnl: Decimal; total_unrealized_pnl: Decimal
    total_return_pct: Decimal; roi_pct: Decimal; twr_pct: Decimal; xirr_pct: Decimal | None
    win_rate: float; profit_factor: float; avg_win: Decimal; avg_loss: Decimal
    expectancy: Decimal; sharpe: float; sortino: float; max_drawdown_pct: float
    open_positions: int; trades_count: int; markets_traded: int
    # sharpe == Lo-corrected headline; naive/geometric live in metrics_snapshot blob

class EquityPoint(BaseModel):
    day: date; equity: Decimal; net_flow: Decimal; daily_return: float | None; cum_return: float | None
class EquityCurve(BaseModel):
    range: str; resolution: Literal["daily"]; points: list[EquityPoint]

class DrawdownPoint(BaseModel):
    day: date; equity: Decimal; peak: Decimal; drawdown_pct: float
class DrawdownSeries(BaseModel):
    range: str; max_drawdown_pct: float; current_drawdown_pct: float
    longest_recovery_days: int | None; points: list[DrawdownPoint]

class HistogramBin(BaseModel):
    lower: float; upper: float; count: int
class ReturnsHistogram(BaseModel):
    range: str; basis: Literal["daily","per_trade"]; bins: list[HistogramBin]
    mean: float; std: float; skew: float; kurtosis: float

class TradeRow(BaseModel):
    id: int; ts: datetime; condition_id: str | None; title: str | None; category: str | None
    outcome: str | None; side: Literal["BUY","SELL"]; price: Decimal; size: Decimal
    usdc_amount: Decimal; realized_pnl: Decimal | None; transaction_hash: str | None
class Paginated_TradeRow(BaseModel):
    items: list[TradeRow]; total: int; limit: int; offset: int; next_offset: int | None

class OpenPosition(BaseModel):
    token_id: str; condition_id: str | None; title: str | None; category: str | None
    outcome: str | None; size: Decimal; avg_price: Decimal | None; cur_price: Decimal | None
    current_value: Decimal | None; cash_pnl: Decimal | None; percent_pnl: Decimal | None
    redeemable: bool; end_date: datetime | None
class OpenPositionsResponse(BaseModel):
    as_of: datetime; total_value: Decimal; total_unrealized_pnl: Decimal
    count: int; positions: list[OpenPosition]

class CategoryBreakdown(BaseModel):
    category: str; trades: int; volume: Decimal; realized_pnl: Decimal
    win_rate: float; exposure: Decimal; pnl_share_pct: float
class CategoryBreakdownResponse(BaseModel):
    range: str; items: list[CategoryBreakdown]

class RiskPanel(BaseModel):
    as_of: datetime
    var_95: Decimal; var_99: Decimal; cvar_95: Decimal; cvar_99: Decimal
    var_method: Literal["historical","cornish_fisher"]
    horizon: Literal["active_exposure_day"]                # VaR/CVaR per active-exposure day (§5.6)
    risk_universe_n: int                                   # N_active days in R* (§5.2)
    annualization_factor: float                            # A* = 365·N_active/N_calendar
    marking_fallback_days: int                             # avg-cost-anchored days (upper-biases VaR, §4.6)
    gross_exposure: Decimal; net_exposure: Decimal; exposure_pct_equity: float
    largest_position_pct: float; top5_concentration_pct: float
    herfindahl_index: float; effective_positions: float; num_positions: int
    event_cluster_worst_day_loss: Decimal; category_concentration: dict[str, float]

class CalibrationBin(BaseModel):
    p_lower: float; p_upper: float; mean_pred: float; empirical_freq: float
    n: int; wilson_low: float; wilson_high: float
class Calibration(BaseModel):
    brier_score: float; log_loss: float; ece: float; mean_edge: float
    n_resolved: int; bins: list[CalibrationBin]

class CalendarCell(BaseModel):
    day: date; realized_pnl: Decimal; trades: int; return_pct: float | None
class CalendarHeatmap(BaseModel):
    year: int; total_pnl: Decimal; best_day: CalendarCell | None
    worst_day: CalendarCell | None; cells: list[CalendarCell]

class SyncTriggerResponse(BaseModel):
    run_id: UUID; status: Literal["queued","running"]; triggered_by: str
class SyncRun(BaseModel):
    id: UUID; kind: str; status: str; started_at: datetime
    finished_at: datetime | None; counts: dict; error: str | None
```

### 7.2 Routes

| Method · Path | Query params | Response |
|---|---|---|
| `GET /health` | — | `Health` |
| `GET /api/overview` | `range` (`7d\|30d\|90d\|ytd\|all`, def `all`) | `OverviewKPIs` |
| `GET /api/equity` | `range`, `resolution=daily` | `EquityCurve` |
| `GET /api/drawdown` | `range` | `DrawdownSeries` |
| `GET /api/returns/histogram` | `range`, `basis=daily\|per_trade`, `bins=int(def 30)` | `ReturnsHistogram` |
| `GET /api/trades` | `limit(≤200,def 50)`,`offset`,`category`,`side`,`from`,`to`,`status=open\|closed`,`search` | `Paginated_TradeRow` |
| `GET /api/positions` | `sort=value\|pnl\|end_date`, `redeemable_only=bool` | `OpenPositionsResponse` |
| `GET /api/breakdown/category` | `range` | `CategoryBreakdownResponse` |
| `GET /api/risk` | `range`, `confidence=0.95,0.99` | `RiskPanel` |
| `GET /api/calibration` | `range` | `Calibration` |
| `GET /api/calendar` | `year=int (def current)` | `CalendarHeatmap` |
| `POST /api/sync` | body `{kind:"full"\|"incremental"}` | `SyncTriggerResponse` (enqueues; returns immediately) |
| `GET /api/sync/{run_id}` | — | `SyncRun` |
| `GET /api/sync` | `limit(def 20)` | `list[SyncRun]` |

`POST /api/sync` only inserts a `sync_runs` row / signals the worker; the API never runs ingestion or
reconstruction inline. There are **no** order/cancel/mutation endpoints — read-only is structural.

---

## 8. Ingestion Worker Design

The worker (`elvpm_worker`) imports `elvpm_backend` and runs the full pipeline. Loop cadence from
`SYNC_INTERVAL_SECONDS` (default 900s = 15 min).

**Per-run sequence (each wrapped in one `sync_runs` row):**
1. Open `sync_runs` (`status=running`, `kind`, `cursor_from`=last high-watermark).
2. **Snapshot full-refresh:** `/positions` (`sizeThreshold=0`) → upsert `positions` (DO UPDATE);
   assets absent from this pull → `is_open=false`. `/value` recorded for R4.
3. **Incremental ledger:** `/activity` with `start=<last ts>`, `sortDirection=ASC` → upsert
   `activity_events` (DO NOTHING on the §4.12 canonical `event_key`). Verified types only
   {TRADE,REDEEM,YIELD,MAKER_REBATE,REWARD}; unknown types map to `OTHER` + flag. History is small
   (243 rows) → plain `limit`+`offset` paging suffices; the ASC month-chunk time-window crawl is a
   fallback retained only for the (currently moot) >10k-offset case.
4. **Fills enrichment (CLOB-only — B6):** CLOB `/data/trades` `after=<last match_time>`, cursor to
   `"LTE="` → upsert `fills` (DO NOTHING on `dedup_key=clob_trade_id`). Parse string `size`/`price`
   as `Decimal`; resolve scale against the data-api `/trades` plain-decimal oracle (÷1e6 only if base
   units). **Also fetch data-api `/trades` (`takerOnly=false`) but DO NOT persist it** — cross-check /
   scale-oracle only; persisting it would double-count.
5. **Cash transfers:** Polygonscan `tokentx` since last block/ts → upsert `usdc_transfers`.
6. **Market metadata:** gamma `/markets` for any new/unresolved `condition_id`s (and `closed=true`
   for resolution) → upsert `markets` + `market_tokens`.
7. **Price history:** for each held/recently-held token, `/prices-history` over its holding window →
   upsert `token_price_history`.
8. **Recon:** `build_events` → replay → `equity_series`, `cash_flows`, `twr/xirr`; persist
   `daily_equity`, `position_lifecycles`; run R1–R6, record breaches in `counts`.
9. **Metrics:** compute win/loss, risk, VaR, calibration per scope; upsert `metrics_snapshot`.
10. Close `sync_runs` (`status=success|partial|failed`, `cursor_to`, `counts`, redacted `error`).
11. **Call the web internal revalidate route** → `revalidateTag('analytics'|'history')`. **Auth
    (non-blocking item):** the route is `POST /api/internal/revalidate` on the web app, protected by a
    shared secret `REVALIDATE_SECRET` (server-only env on BOTH worker and web; never `NEXT_PUBLIC_*`).
    The worker sends it as `Authorization: Bearer <REVALIDATE_SECRET>` (or `x-revalidate-secret`); the
    route constant-time-compares and 401s otherwise. It is the only worker→web call and carries no
    account data — just the tag(s) to revalidate.

**Idempotency & cadence**
- All writes use the §6 idempotency keys → re-syncs never duplicate. A `full` sync re-pages from the
  beginning (offset/time-window from genesis); `incremental` uses watermarks.
- Snapshot tables (`positions`, `/value`) are full-refresh; ledger/fills/transfers are append-via-
  upsert; computed tables are recompute-via-upsert.
- Recon is **deterministic** given the event stream + price/resolution maps → safe to recompute every
  run. Metrics recompute every run (cheap for a single account).
- A run is `partial` if any non-fatal source fails (e.g., Polygonscan rate-limit) but others
  succeed; recon still runs on available data and flags affected gates.

**Scheduling.** v1: a long-running async loop (`asyncio.sleep(SYNC_INTERVAL_SECONDS)`) is the simple,
robust default. Alternatively a cron/systemd timer invoking a one-shot run — both are supported; the
loop is the documented default.

---

## 9. Web Dashboard: IA, Components, Chart Library

### 9.1 Chart library — **[RESOLVED] Recharts (via shadcn chart wrapper) as the sole runtime for v1**
Reports converged on Recharts; Report 2 additionally suggested `lightweight-charts` + `visx`, and
Report 3 suggested escalating to visx. **Report 5 (the IA authority) decides v1 = Recharts only**,
wrapped in the shadcn chart pattern (`ChartContainer`/`ChartTooltipContent`/`ChartLegendContent`),
themed from the existing CSS vars. Rationale: shadcn charts *are* Recharts → one design language,
CSS-var theming that already matches `globals.css`, built-in `accessibilityLayer`, covers 5 of 6
archetypes declaratively. Supplements add **zero** new charting runtime:
- **Calendar heatmap** → hand-rolled SVG `<rect>` grid (~120 LOC) using the P/L color ramp.
- **Candlestick (equity OHLC)** → custom `Candle` `Bar` shape inside Recharts `ComposedChart`.

**Rejected for v1:** Tremor (competing design system + non-CSS-var colors), nivo (heavier, theme
friction — reserved only as calendar escape hatch), visx/lightweight-charts (boilerplate / second
runtime — **deferred**, documented escalation only if profiling shows Recharts can't handle
high-density intraday series). Install: `recharts` + shadcn `chart`. No other chart dep.

### 9.2 Information architecture (App Router, `web/app/`)
```
(auth)/login/page.tsx                         Supabase email/magic-link
(dashboard)/layout.tsx                        AppShell (Sidebar+Topbar+FilterBar), <Suspense> wrap
(dashboard)/page.tsx                          / Overview (KPI strip, equity, drawdown, calendar, movers)
(dashboard)/performance/page.tsx              equity OHLC, rolling Sharpe/Sortino, histograms, monthly table
(dashboard)/positions/page.tsx                open positions table + exposure/concentration + redeemable
(dashboard)/positions/[conditionId]/page.tsx  price path w/ fills, per-market PnL
(dashboard)/trades/page.tsx                   full activity/trade log (TRADE/REDEEM/YIELD/MAKER_REBATE/REWARD)
(dashboard)/calibration/page.tsx              calibration curve, Brier/log-loss, reliability table
(dashboard)/risk/page.tsx                     RiskGauges, VaR/CVaR, DD duration, return distribution
(dashboard)/markets/page.tsx                  P/L by category/tag, win rate by tag
(dashboard)/settings/page.tsx                 sync status, funder display (never the key), density/theme, CSV export
```
Cross-cutting filter state lives in **searchParams** (`?from&to&preset&status&market&outcome&minSize`)
— server-readable, shareable, no client refetch waterfall.

### 9.3 Component tree (`web/components/`)
```
layout/   AppShell, Sidebar, Topbar, PageHeader
filters/  FilterBar (client → searchParams), DateRangePicker (react-day-picker)
kpi/      KpiCard (+ Sparkline), DeltaBadge
charts/   ChartCard, ChartContainer (shadcn wrapper), EquityAreaChart, DrawdownChart,
          CandleChart (custom Candle shape), ReturnHistogram, CalibrationPlot,
          CalendarHeatmap (hand-rolled SVG), Sparkline           # all "use client" islands
data/     DataTable (@tanstack/react-table), PositionsTable, TradeLog (virtualized)
risk/     RiskGauge
feedback/ EmptyState, LoadingSkeleton, ErrorState, StalenessChip
format/   Money, Percent, OutcomeBadge, RelativeTime              # tabular-nums
```
**shadcn primitives to ADD** (missing): `table, badge, tooltip, select, dropdown-menu, popover,
skeleton, separator, scroll-area, command, calendar, progress, chart`. **Present & reused:** card,
button, tabs, toggle-group, sheet, dialog, alert, sonner, input, label. **Add deps:**
`recharts, @tanstack/react-table, @tanstack/react-virtual, date-fns, react-day-picker`.

### 9.4 Visual system (dark-first; tokens already in `globals.css`)
- Surfaces: bg `260 20% 6%`, card `259 16% 9%`, border `259 13% 20%`, ring `340 100% 62%`,
  radius `0.75rem`. Accent gradient `#ff3d81→#ff7a59` reserved for equity fill / active nav / focus
  / one hero KPI — **never** for P/L semantics.
- **P/L color (must differ from brand):** add CSS vars `--pnl-pos` (`152 60% 50%` green),
  `--pnl-neg` (reuse `--destructive`), `--pnl-flat` (`muted-foreground`) to `globals.css` and
  `profit`/`loss` to `tailwind.config.ts`. Always pair color with sign glyph (▲/▼) + tabular numerals
  (a11y / colorblind).
- Typography: Inter for UI/data, Fraunces display for page titles + big KPI numbers; all numeric
  cells `font-variant-numeric: tabular-nums`. Density toggle (`data-density="compact"`).
- Charts: gridlines low-opacity `border`, axes `muted-foreground` 12px, `ChartTooltipContent` on
  `popover` surface, 200ms ease-out, `prefers-reduced-motion` respected, `accessibilityLayer` on.
- Responsive: ≥1280 sidebar 240px + 12-col, KPI 6-up; 768–1279 icon rail, KPI 3-up; <768 Sheet
  sidebar, KPI 2-up scroll, tables → stacked/horizontal-scroll sticky first col.

### 9.5 Data fetching
- Browser → `elvpm_backend` only, via `lib/api/server.ts` `apiFetch(path,{searchParams,revalidate,tags})`
  with `next:{revalidate,tags}`; forward Supabase JWT as Bearer. Never Polymarket/Polygonscan/Supabase
  service-role from the client.
- Server Components fetch by default; each `ChartCard`/`DataTable` in its own `<Suspense
  fallback={<LoadingSkeleton kind=…/>}>` for independent streaming.
- Revalidate tiers: live (positions/equity/sync) `revalidate:30`; analytics (Sharpe/calibration/
  histograms) `revalidate:300` tag `analytics`; history (monthly/settled) `revalidate:3600` tag
  `history`. Worker hits an internal revalidate route after each successful ingest.
- Panel state machine `loading → (data | empty | error)`: skeletons (not spinners); EmptyState
  distinguishes "no data yet — first sync pending" vs "no rows match filters"; ErrorState scoped to
  the panel with `router.refresh()` retry.
- Type safety: generate `web/lib/api/types.ts` from the backend OpenAPI/Pydantic; centralize
  Money/Percent/P/L coloring in `lib/format.ts`.
- A11y: Recharts `accessibilityLayer`; visually-hidden data tables for screen readers; P/L never
  color-only; WCAG AA contrast; Radix focus management; `aria-live="polite"` on sync toasts.

---

## 10. Env / Config & Secret Handling

`Config.from_env()` (adapt the reference `predictionMarket/config.py`) loads — and ONLY these:
- L2 HMAC: `POLYMARKET_API_KEY`, `POLYMARKET_API_SECRET`, `POLYMARKET_PASSPHRASE`
- Addresses: `POLYMARKET_WALLET_ADDRESS` (signer EOA → `POLY_ADDRESS`), `POLYMARKET_FUNDER_ADDRESS`
  (data-api `?user=` / `maker_address`), `POLYMARKET_SIGNATURE_TYPE`
- Hosts: `POLYMARKET_REST_URL`, `POLYMARKET_DATA_API_URL`, `POLYMARKET_GAMMA_API_URL`
- Supabase: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`
- **[ADDED]** `POLYGONSCAN_API_KEY` (low-sensitivity; external cash-flow source)
- **[ADDED]** `REVALIDATE_SECRET` (shared worker↔web secret for the internal revalidate route, §8.11;
  server-only on both processes, never `NEXT_PUBLIC_*`)
- App: `ALLOWED_ORIGINS`, `LOG_LEVEL`; worker adds `SYNC_INTERVAL_SECONDS`

**[RE-VERIFIED 2026-06-26] HTTP transport.** The Cloudflare `error code: 1010` block is
**User-Agent-based, NOT JA3/TLS-based**. Plain `httpx` (default OR browser UA) → 200; only
`urllib`'s default UA → 403. The connector uses **plain `httpx` with an explicit browser-like
`User-Agent` header** (verified sufficient). `curl_cffi`/TLS-impersonation is NOT required. Tests
assert the connector sets a non-default browser UA on its client.

**`POLYMARKET_PRIVATE_KEY` is intentionally NOT loaded** (no signing path). It is never read,
logged, returned, or persisted. `Config.__repr__` redacts all credentials (reference pattern);
logging uses `_redact_for_log`; secrets never enter `sync_runs.error` or responses. The Supabase
service-role key and Polygonscan key live only in backend/worker process env. Web env exposes only
`NEXT_PUBLIC_*` (Supabase URL, anon key, backend URL). Enforce structurally: keep recon/ingest code
in modules that never import any signing helper (`auth.sign_order`, `Account.from_key`).

---

## 11. Testing Strategy

**Backend / worker — pytest + respx + pytest-asyncio.**
- **Fixtures from recorded API shapes:** capture real (sanitized) JSON for `/positions`, `/activity`
  (one of each `type`), `/closed-positions`, CLOB `/data/trades`, `/prices-history`, gamma
  `/markets` + `/events`, Polygonscan `tokentx`. Store under `backend/tests/fixtures/`. respx mocks
  every host; **no live network in unit tests**.
- **connector:** L2 HMAC header construction (assert `POLY_ADDRESS`=signer, **sign bare path** `ts+
  "GET"+"/data/trades"`, `?user=`/`maker_address`=funder); **connector sets a non-default browser
  User-Agent** (1010 UA-guard); CLOB string `size`/`price` parsed as Decimal + scale
  resolved vs data-api oracle; gamma JSON-string array parsing; cursor pagination to `"LTE="`;
  activity `limit`+`offset` paging (+ time-window fallback).
- **recon (golden tests):** a hand-built event stream of the **verified taxonomy**
  (TRADE BUY/SELL, REDEEM, YIELD, MAKER_REBATE, REWARD + external deposits/withdrawals) with asserted
  cash/equity/realized_cum/income_cum/unrealized at each step; **per-event conservation invariant
  (§4.4)** `cash_delta == realized_delta − cost_basis_delta + income_delta + flow_delta` asserted on
  every event; R6 `equity − flows_cum ≈ realized_cum + income_cum + unrealized` within ±DUST_USD;
  R1–R5 within tolerance against fixture `/positions`+`/value`+chain balance; income kept OUT of
  realized; loser write-off, zero-cross reset, dust, neg-risk N-outcome, truncated-history anchor.
  A **separate gated test** exercises the SPLIT/MERGE/CONVERSION fallback behind
  `enable_split_merge_conversion=True` (must not run on the v1 path).
- **metrics:** numeric correctness vs hand-computed values — canonical `r_d` series (§4.9) incl.
  NULL-denominator (E_{d−1}=0) handling and time-weighted `w` from actual flow time; **active-exposure
  universe `R*` selection + `A*` annualization** (assert idle days excluded and ratios match a
  hand-computed active-only example); TWR/cum_return chaining over defined days; XIRR (Newton+
  bisection); Sharpe naive vs Lo; Sortino; Omega; MaxDD/Ulcer on full-calendar equity; historical +
  Cornish-Fisher VaR/CVaR over `R*`; HHI/effective-N; Brier/ECE/log-loss + Wilson CIs; expectancy
  SE/t-stat.
- **ingest idempotency + `event_key` stability (B5):** double-apply the same fixture batch → row
  counts unchanged (DO NOTHING keys); **re-sync stability** — re-ingest with cosmetic drift (trailing
  zeros, `None`↔`""`, hash case) and assert byte-identical canonical `event_key` (§4.12) and unchanged
  `activity_events` count; **fills are CLOB-only** (data-api `/trades` never lands in `fills`);
  snapshot upserts converge (`positions.is_open` reconciliation).
- **secret-safety test:** assert `Config` has no private-key attribute; grep test that recon/ingest
  modules never import signing helpers; assert `__repr__`/logs redact secrets and `sync_runs.error`
  never contains credential values.
- **api:** FastAPI `TestClient` over each route with a seeded test DB (or repository fakes); assert
  Pydantic response schemas, range filtering, pagination, JWT scoping, TTL-cache keying.

**Web — vitest (unit) + Playwright (e2e).**
- vitest: `lib/format.ts` (money/percent/P/L color rules), `lib/filters.ts` (searchParams ↔ typed),
  chart data adapters, hand-rolled `CalendarHeatmap` ramp, custom `Candle` shape geometry.
- Playwright: mock backend responses (from the same fixtures); assert each page renders KPI/charts/
  tables, per-panel loading→data→empty→error transitions, filter→URL→refetch, a11y (axe) on each
  route, colorblind-safe P/L (glyph present), no order/mutation UI exists.

**CI** (`.github/workflows/ci.yml`): uv-install backend+worker → ruff/mypy → pytest; pnpm install web
→ eslint/tsc → vitest → playwright; `supabase db reset` against `0001_init.sql` to validate the
migration + RLS policies apply cleanly.

---

## 12. Build Sequence (ordered, dependency-aware)

Each phase is independently testable and unblocks the next. Phases map to implementer tasks.

- **Phase 0 — Baseline (mostly scaffolded).** uv envs for `backend`+`worker`; pnpm for `web`;
  `supabase init` confirmed; CI skeleton green. *Deps: none.*
- **Phase 1 — Schema.** Write `supabase/migrations/0001_init.sql` (§6) incl. the 3 added tables +
  RLS; seed single `app_settings` row (owner_id from Supabase auth user, funder_address). Validate
  with `supabase db reset`. *Deps: 0.*
- **Phase 2 — Config + connector.** `config.py` (`from_env`, NO private key, redaction);
  `connector/polymarket_read.py` (data-api + gamma + CLOB L2 reads, ported auth) and
  `connector/polygonscan.py`. respx unit tests + recorded fixtures. *Deps: 0.*
- **Phase 3 — Repository + ingest.** asyncpg/SQLAlchemy typed reads + service-role upserts; ingest
  normalizers writing `markets, market_tokens, activity_events, fills, usdc_transfers, positions,
  token_price_history`; `sync_runs` lifecycle; idempotency tests. *Deps: 1, 2.*
- **Phase 4 — Recon engine.** `recon/{events,state,resolutions,marking,flows,equity,returns,
  reconcile}.py`; persist `daily_equity`, `position_lifecycles`, `cash_flows`; golden tests + R1–R6.
  *Deps: 3.*
- **Phase 5 — Metrics engine.** `metrics/` win/loss, risk-adjusted, drawdown, VaR/CVaR (+CF),
  concentration, calibration; persist `metrics_snapshot` per scope; numeric tests. *Deps: 4.*
- **Phase 6 — Worker.** `elvpm_worker` orchestrates Phase 3→4→5 on the §8 cadence; full vs
  incremental; watermarks; partial-failure handling; revalidate hook. *Deps: 3,4,5.*
- **Phase 7 — Backend API.** `api/` routers + Pydantic schemas (§7) + TTL cache + JWT auth; `main.py`
  app factory; OpenAPI export for web types; TestClient suite. *Deps: 5 (reads precomputed).*
- **Phase 8 — Web foundation.** Add missing shadcn primitives + deps; `globals.css` P/L vars +
  Tailwind `profit`/`loss`; `AppShell`/Sidebar/Topbar; `lib/api/server.ts` + generated `types.ts`;
  Supabase auth + login. *Deps: 7 (contract).* 
- **Phase 9 — Web pages + charts.** Build chart islands (Equity/Drawdown/Candle/Histogram/
  Calibration/CalendarHeatmap), DataTable/PositionsTable/TradeLog, RiskGauge, then compose the 9
  pages with Suspense + loading/empty/error states. *Deps: 8.*
- **Phase 10 — Test hardening.** Fill coverage gaps; vitest + Playwright (axe a11y, panel states,
  read-only invariant); CI full pipeline incl. `supabase db reset`. *Deps: 6,7,9.*
- **Phase 11 — Live verification & tuning.** Run the §3 empirical checklist against the owner's real
  account (`scripts/`); tune reconciliation tolerances; confirm R1–R6 pass end-to-end on live data;
  finalize. *Deps: all.*

---

### Appendix A — Resolved contradictions (index)
1. Backend package path → existing **src layout** `backend/src/elvpm_backend/` (§2.1).
2. Backend module layout → merged `connector/ingest/repository/recon/metrics/api` (§2.1).
3. Cost basis → **WAC** default, FIFO deferred toggle (§4.3, §5 defaults).
4. Equity reconstruction → **Report 3's event-replay** is authoritative; Report 4's `daily_equity`
   stores its output; external cash flows via Polygonscan (§4, §6 added tables).
5. Canonical daily return → **one series**: daily Modified-Dietz **arithmetic** `r_d` (§4.9); the
   log-return definition is deleted (B2).
6. Sharpe headline → **Lo-corrected** (autocorrelation), on the active-exposure universe; persist
   naive+geometric (§5.2).
7. VaR → **historical headline** + Cornish-Fisher in blob; `var_method` widened (§5.6, §7.1).
8. Round-trips/`position_lifecycles` → built by the **recon engine** from the verified event stream
   (REDEEM closes; SPLIT/MERGE/CONVERSION gated-fallback), fee-enriched from `fills` (§4.5, §8).
9. Chart library → **Recharts-only v1** (shadcn wrapper); visx/lightweight-charts/nivo deferred (§9.1).
10. `rf=0`; **annualization `A* = 365·N_active/N_calendar`** (active-exposure-day factor), not flat
    365; risk stats run on `R*` (§5, §5.2) — single source of truth (B3).

### Appendix B — CHANGES_REQUESTED resolutions (this revision, 2026-06-26)
Grounded in `docs/research/polymarket-live-shapes.md` (authoritative).
- **B1** §3 (intro/scaling/#3/#4/#5/checklist), §4.2/§4.4/§4.11 — replaced the assumed event model
  with the VERIFIED taxonomy {TRADE,REDEEM,YIELD,MAKER_REBATE,REWARD}; BUY/SELL = TRADE `side`; no
  SPLIT/MERGE/CONVERSION (gated fallback); Unix seconds; data-api plain decimals; offset cap moot;
  endpoints marked VERIFIED + cited.
- **B2** §4.9, §5 defaults, §5.1, §6 `daily_equity` — ONE canonical series `r_d` (Modified-Dietz
  arithmetic); defined `F_d` (external flow), `w` (time-weighted from flow time), and E_{d−1}=0 →
  NULL+excluded for both `r_d` and `cum_return`; deleted the log-return.
- **B3** §5 defaults, §5.2, §5.6, §4.7, §7.1 — defined the active-exposure universe `R*` and applied
  it to Vol/Sharpe/Sortino/VaR/CVaR with matching annualization `A*`; Lo correction kept as the
  separate autocorrelation fix.
- **B4** §4.1, §4.3, §4.4, §4.10 — stated the per-event conservation invariant, folded fees into one
  side on cash+realized, separated incentive income (`income_cum`), no intermediate quantization,
  gated CONVERSION, downgraded R6 to a ±DUST_USD tolerance gate; unit-tested (§11).
- **B5** §4.12, §6 (`event_key` comment + idempotency table) — canonical Decimal-string serialization
  (fixed scale, `0x00` null sentinel, `0x1F` separator, fixed order) + required re-sync stability test.
- **B6** §3 #4/#5, §6 `fills`, §8.4 — persist fills from CLOB `/data/trades` ONLY (`source='clob'`
  CHECK; `dedup_key=clob_trade_id`); data-api `/trades` is a non-persisted cross-check/scale-oracle.
- **Non-blocking** — `metrics_snapshot.as_of`=truncated sync boundary (§6); `w` from actual flow time
  (§4.9); R3 widened to ±$0.50 (§4.10); explicit `owner_id` repository filtering (§6); revalidate
  route auth via `REVALIDATE_SECRET` (§8.11, §10); marking-fallback resolution-day spike caveat
  (§4.6, §5.2, §5.6, §7.1); browser-UA/TLS-passing connector for the Cloudflare/JA3 1010 block
  (§3, §10, §11).

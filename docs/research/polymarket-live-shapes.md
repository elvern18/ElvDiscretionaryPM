# Polymarket live API shapes — EMPIRICALLY VERIFIED against the owner's account

**Verified:** 2026-06-26, read-only, against funder `0xf5fdDBCe…123348` (signer
`0x494Eb2A4…62902`, signatureType=1, proxy/Safe).

**HTTP client (EMPIRICALLY RE-VERIFIED 2026-06-26):** the Cloudflare `error code: 1010` block is
**User-Agent-based, NOT JA3/TLS-based**. Confirmed: `curl` default → 200; UA `Python-urllib/3.11`
→ 403; UA `python-httpx/0.27.0` → 200; browser UA → 200; and **plain `httpx.get()` (default and
browser UA) → 200**. Only `urllib`'s default UA is on Cloudflare's blocklist. So the backend
connector uses **plain `httpx` with an explicit browser-like `User-Agent` header** — this is
sufficient and verified. `curl_cffi` / Chrome-TLS-impersonation is **NOT required** (the
`predictionMarket` project's impersonation note was for SofaScore, not Polymarket). Set the UA
defensively against intermittent challenges.

This document is AUTHORITATIVE for endpoint shapes and supersedes any assumption in the design
reports. Raw samples captured under `scratchpad/live/*.json` during verification.

## Account characteristics (drive test fixtures + scale decisions)

- **243 total activity events**, ~7 months (first ts `1732024219` = 2024‑11‑19 → latest recent).
- **Small dataset** → the `offset > 10000` pagination-cap concern is moot here; `limit=500&offset=0`
  returned all 243. Pagination is `limit` + `offset`.
- All **timestamps are UNIX SECONDS** (10 digits), UTC.
- **Zero fees** observed (`fee_rate_bps="0"`).
- Markets are **sports** (Ballon d'Or, World Cup) — many multi-outcome / **negRisk** events.
- Current portfolio **`/value` = 1450.20 USDC** (R-gate reconciliation target).

## Activity event taxonomy — VERIFIED (replaces the assumed BUY/SELL/SPLIT/MERGE/CONVERSION model)

`GET data-api/activity?user=<funder>&limit=&offset=` →
`type` ∈ **{ TRADE, REDEEM, YIELD, MAKER_REBATE, TAKER_REBATE, REWARD }**.
**No SPLIT / MERGE / CONVERSION on this account.**
BUY/SELL is the `side` field on TRADE (not a top-level type).

Observed counts (re-verified **2026-07-18**, 417 events): TRADE 306, YIELD 54, REDEEM 33,
REWARD 19, MAKER_REBATE 4, **TAKER_REBATE 1**. (First pass 2026-06-26, 243 events: TRADE 181,
YIELD 35, REDEEM 13, REWARD 13, MAKER_REBATE 1, no TAKER_REBATE.)

> **TAKER_REBATE appeared 2026-07-18** and hard-failed the activity parse (the enum predated it).
> **Verified as incentive income, identical to MAKER_REBATE** — see the evidence block below.
> Unknown `type`s are a deliberate hard failure (`models.parse_activity_event`): an unclassified
> type has no defined cash/PnL effect, so skipping or defaulting one would silently corrupt the
> money math. When a new type appears, verify the real payload before classifying it.

Per-event cash & position effect (USDC, `usdcSize`/`size` are plain decimals, NOT 1e6-scaled here):

| type | key fields | cash Δ | position Δ | realized-PnL effect |
|------|-----------|--------|-----------|---------------------|
| TRADE side=BUY | `asset`(tokenId), `conditionId`, `size`(shares), `price`, `usdcSize`=size·price | −usdcSize | +size on `asset` | adds to WAC cost basis |
| TRADE side=SELL | same | +usdcSize | −size on `asset` | realized += usdcSize − size·avg_cost |
| REDEEM | `conditionId` set, `asset=""`, `size`=`usdcSize`=payout, `outcomeIndex`=999 | +usdcSize | the resolved tokens of `conditionId` → 0 | realized += payout − remaining_cost_basis(conditionId) |
| YIELD | no conditionId, `usdcSize` | +usdcSize | — | incentive income (track separately, NOT trading PnL) |
| MAKER_REBATE | `usdcSize` | +usdcSize | — | incentive income |
| TAKER_REBATE | `usdcSize` | +usdcSize | — | incentive income (verified 2026-07-18, see below) |
| REWARD | `usdcSize` | +usdcSize | — | incentive income |

These are all **internal** cash movements. **External deposits/withdrawals** (USDC in/out of the
Safe) are NOT in `/activity` → fetch via Polygonscan `tokentx` for the funder + USDC contract to
build the `cash_flows`/`usdc_transfers` series (needed so returns aren't polluted by capital flows).

### Verified example events
```
TRADE:  {timestamp:1782465278, type:"TRADE", side:"BUY", conditionId:"0x26f4…521b",
         asset:"98995…1883", size:11.36, price:0.064, usdcSize:0.72704, outcomeIndex:0,
         transactionHash:"0x248d…c83d", title:"Will Ousmane Dembélé win the 2026 Ballon d'Or?",
         outcome:"Yes", slug, eventSlug}
REDEEM: {timestamp:1782447043, type:"REDEEM", conditionId:"0x9ad7…0669", asset:"", side:"",
         size:925.925923, usdcSize:925.925923, price:0, outcomeIndex:999, transactionHash}
YIELD/MAKER_REBATE/TAKER_REBATE/REWARD: {type, timestamp, size==usdcSize, conditionId:"", asset:"", outcomeIndex:999, transactionHash}
```

### TAKER_REBATE — classification evidence (verified 2026-07-18, read-only)

Classified as **incentive income** (cash + `income_cum` only; never realized PnL, never cost
basis) on two independent lines of evidence:

**1. The wire payload.** The sole TAKER_REBATE row is structurally identical to MAKER_REBATE:
```
{type:"TAKER_REBATE", timestamp:1783633330, size:10, usdcSize:10, price:0,
 conditionId:"", asset:"", side:"", outcomeIndex:999,
 transactionHash:"0xb507be365803c5e00ee3bb1602e99acd4c3ced5fcfb0bb73a8a2ee49e343dfde"}
```
`usdcSize` is **positive** (a cash INFLOW, *not* a negative fee), `size == usdcSize`, and there is
**no `asset` and no `conditionId`** — so it cannot be attributed to a position or market and has no
position/cost-basis effect. Across all rows, every non-TRADE income type shares this exact shape
(`asset=""`, `conditionId=""`, `outcomeIndex=999`, `side=""`, `price=0`, `size==usdcSize`), and all
MAKER_REBATE/TAKER_REBATE/REWARD/YIELD `usdcSize` values are strictly positive.

**2. On-chain settlement.** Decoding the tx receipts (public Polygon RPC) shows TAKER_REBATE settles
through the **same disburser** `0xd152f549545093347a162dce210e7293f1452150` and the **same token**
`0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb` (**pUSD**, "Polymarket USD", 6 decimals) as the
already-verified income types, and each row's `usdcSize` matches its inbound transfer exactly:

| type | tx | on-chain leg to funder | activity `usdcSize` |
|------|----|------------------------|---------------------|
| TAKER_REBATE | `0xb507be36…` | **+10 pUSD** | 10 |
| MAKER_REBATE | `0xd17cb1e6…` | +1.4959 pUSD | 1.4959 |
| REWARD | `0x3a872874…` | +1.1249 pUSD | 1.1249 |
| YIELD | `0x6bc8bba4…` | +0.0296 pUSD | 0.0296 |

Single inbound leg, exact amount match, positive sign → a genuine cash inflow. Handled by
`recon.ledger.book_income` via `replay._INCOME_TYPES`, exactly like MAKER_REBATE.

## Endpoint catalog (all returned HTTP 200)

### data-api (public, `?user=<funder>`, no auth)
- **`/positions?user=&sizeThreshold=0&limit=`** → list. Fields: `proxyWallet, asset`(tokenId),
  `conditionId, size, avgPrice, initialValue, currentValue, cashPnl, percentPnl, totalBought,
  realizedPnl, percentRealizedPnl, curPrice, redeemable, mergeable, title, slug, icon, eventId,
  eventSlug, outcome, outcomeIndex, oppositeOutcome, oppositeAsset, endDate, negativeRisk`.
  → current OPEN positions + Polymarket's own avgPrice/unrealized (cross-check for recon R-gates).
- **`/closed-positions?user=&limit=`** → list. Fields: `proxyWallet, asset, conditionId, avgPrice,
  totalBought, realizedPnl, curPrice, title, slug, icon, eventSlug, outcome, outcomeIndex,
  oppositeOutcome, oppositeAsset, endDate, timestamp`. → historical closed positions w/ realizedPnl.
- **`/activity?user=&limit=&offset=`** → list (taxonomy above). Canonical ledger spine.
- **`/value?user=`** → `[{user, value}]` single current portfolio value (USDC). R-gate target.
- **`/trades?user=&limit=`** → list of TRADE fills (public): `proxyWallet, side, asset, conditionId,
  size, price, timestamp, transactionHash, title, slug, outcome, outcomeIndex`. (No fee field —
  use CLOB `/data/trades` for fees.)

### CLOB (authenticated L2-HMAC; sign **bare path**, no query, verified 200)
- **`/data/trades`** (POLY_* headers; `POLY_ADDRESS`=signer EOA, sign `ts+"GET"+"/data/trades"`)
  → `{"data":[{id, taker_order_id, market`(conditionId)`, asset_id`(tokenId)`, side, size, price,
  fee_rate_bps, status, match_time, last_update, outcome, bucket_index, owner, maker_address,
  transaction_hash, ...}]}`. → AUTHORITATIVE fills incl. `fee_rate_bps` + maker/taker. **Persist
  fills from THIS source only** (data-api `/trades` is a non-persisted cross-check) → resolves B6.
- **`/prices-history?market=<tokenId>&interval=max&fidelity=1440`** (public) →
  `{"history":[{t:<sec>, p:<float>}]}`. → daily mark-to-market series per token. `interval` ∈
  {1h,6h,1d,1w,1m,max}; `fidelity` = resolution in minutes.

### gamma (public)
- **`/markets?condition_ids=<cid>`** (or `?clob_token_ids=<tokenId>`) → list of market objects:
  `id, question, conditionId, slug, endDate, startDate, closed, active, outcomes`(JSON-string array),
  `outcomePrices`(JSON-string array — resolution payouts when `closed`), `umaResolutionStatus`,
  `negRisk, clobTokenIds`(JSON-string array), `volume, liquidity, resolutionSource, …`. → market
  metadata + resolution outcome (`outcomePrices` like `["1","0"]` on a closed market). Lookups by
  conditionId can occasionally return empty for archived markets → fall back to `clob_token_ids`,
  else derive resolution from `/positions.curPrice`∈{0,1} or the winning REDEEM.

## Implications for the spec (blocker fixes grounded here)
- **B1 RESOLVED:** every spine endpoint confirmed live with shapes above. Recon event model is now
  the verified 6-type taxonomy (TRADE/REDEEM/YIELD/MAKER_REBATE/TAKER_REBATE/REWARD), not the
  assumed one. The taxonomy is **closed**: an unrecognized type hard-fails the parse by design.
- **B4 de-risked:** no CONVERSION/SPLIT/MERGE on this account — gate those handlers behind
  "if such an event ever appears" and don't let their unverified math block v1. Fees are 0 but fold
  `fee_rate_bps` consistently into both cash and realized so the conservation identity holds.
- **B6 RESOLVED:** persist fills from CLOB `/data/trades` only.
- External flows: add Polygonscan `tokentx` ingestion (USDC contract
  `0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174` on Polygon) for the funder address.

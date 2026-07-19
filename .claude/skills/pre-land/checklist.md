# Pre-Landing Checklist — ElvDiscretionaryPM

## Pass 1: CRITICAL (must fix before landing)

### Secret safety
- [ ] No private key, CLOB API secret / passphrase / key, or service-role key in source or logs
- [ ] Secrets loaded from env vars / a secrets manager — never hardcoded
- [ ] `POLYMARKET_PRIVATE_KEY` and the CLOB secret never enter Postgres or any HTTP response; the funder/wallet address is a public on-chain identifier (safe to store/show)
- [ ] Error messages and error responses don't include credential material
- [ ] `.env*`, `*.pem`, `*.key` files are in `.gitignore`
- [ ] No secrets committed to git history — if a secret was committed, it must be rotated (the private key especially)

### Read-only guarantee + money math
- [ ] No code path places, modifies, or cancels an order or moves funds — the Polymarket connector implements only GET/read endpoints (no order signing, no POST/DELETE to order endpoints)
- [ ] All Polymarket access goes through the typed read-only connector — no direct `httpx` calls against `data-api.polymarket.com` / `clob.polymarket.com` / `gamma-api.polymarket.com` scattered through the code
- [ ] No buy/sell/cancel control or affordance anywhere in the frontend or API surface
- [ ] Cost basis and realized PnL accumulate as **exact decimals** (USDC has 6 decimals) — never float
- [ ] Timestamp units are normalized explicitly (Polymarket mixes seconds and ms) before any time-windowed metric
- [ ] Equity-curve reconstruction and metric formulas are verified against the real account / hand-checked fixtures — the math is the product
- [ ] Ingestion is idempotent — re-syncing an overlapping window upserts on a stable key and never double-counts trades or positions
- [ ] Paginated fetches walk every page — no fill is silently dropped (a missing fill corrupts every downstream metric)

### Connector + ingestion robustness
- [ ] Polymarket connector errors (401 / 403 / 429 / 5xx, empty / truncated pages, schema drift) map to typed errors — never swallowed into a partial-but-looks-complete sync
- [ ] L2-HMAC signing handles clock-skew and signature-type (1 vs 2) correctly; a rejected signature fails loudly, not silently
- [ ] A failed or partial sync never renders as a complete equity curve in the dashboard — the UI distinguishes "stale / partial" from "current"

### API usage + rate-limit safety
- [ ] Ingestion against rate-limited Polymarket endpoints uses bounded pagination + backoff on 429 — no unbounded fetch loops
- [ ] Sync cadence is scheduled / bounded — no retry storm hammering data-api / CLOB on failure
- [ ] A partial / interrupted sync is resumable (incremental cursor), not a full re-fetch from scratch every run
- [ ] Connector / ingestion failures are surfaced (logged with IDs / public addresses only) and visible in the dashboard — never a silent stall on a spinner
- [ ] All Polymarket calls go through the connector — no direct provider URLs scattered through the codebase

### Data integrity
- [ ] External Polymarket data is treated as untrusted input — validated / parsed at the boundary (Pydantic), never assumed well-formed
- [ ] The worker computes metrics from the owner's data only; nothing cross-account is possible (single-owner, enforced by `owner_id` scoping)
- [ ] Worker logs use IDs / public wallet addresses only — never the private key or CLOB secret
- [ ] No unbounded fetch / retry loops: explicit page and retry caps exist

### Auth and authorization
- [ ] Every protected route checks the Supabase session
- [ ] Every query involving the owner's data filters by `owner_id` / `auth.uid()` (Supabase RLS + server-side guard)
- [ ] Cross-owner access is impossible (single-owner today, but RLS written as if multi-tenant; tested)
- [ ] OAuth state parameter is validated on callback (CSRF protection)
- [ ] Refresh tokens / session tokens are not logged or written to error payloads

### Error swallowing
- [ ] No bare `except:` / empty `catch {}` blocks
- [ ] No `except Exception: pass` equivalents
- [ ] Errors in async handlers are handled, logged with context, or propagated — never silently dropped

### External calls
- [ ] All external HTTP calls (Polymarket data-api / CLOB / gamma, Supabase) have explicit timeouts
- [ ] Retry + backoff on transient errors
- [ ] HTTP clients are closed / reused correctly

## Pass 2: INFORMATIONAL (note but don't block)

### Test coverage
- [ ] New codepaths have at least one happy-path test
- [ ] New error branches have at least one negative test
- [ ] Tenant-isolation tests (owner-scoping) for any new data path
- [ ] No new `@pytest.mark.skip` introduced in this diff without a tracked unskip ticket or env-gated execution path

### Logging
- [ ] New codepaths log enough to debug a production failure
- [ ] Log levels are correct (errors at error, not warn)
- [ ] Logs use IDs / public wallet addresses, not secrets (never the private key or CLOB secret)

### Types
- [ ] Python functions have type annotations on parameters and return values
- [ ] TypeScript has no `any` where a specific type is known
- [ ] Pydantic models validate at system boundaries

### Config coupling
- [ ] No hardcoded URLs, ports, or hostnames that should be in env
- [ ] Magic numbers have named constants

### Dead code
- [ ] No unused imports, unreachable branches, or commented-out code blocks

## Suppressions (do NOT flag)

- Style-only issues (formatting, naming) — the formatter handles these
- Existing code not touched in the diff
- Test file organization preferences
- Import ordering
- Docstring presence / absence on unchanged functions

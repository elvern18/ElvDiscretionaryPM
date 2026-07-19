-- ElvDiscretionaryPM — schema migration 0001_init.sql
-- Single-owner, READ-ONLY analytics over the owner's discretionary Polymarket account.
-- Money/sizes are NUMERIC (NEVER float). token_id (uint256) and condition_id are TEXT.
-- POLYMARKET_PRIVATE_KEY / API secrets are NEVER stored in any column here.
-- Canonical source: docs/plans/0001-dashboard-spec.md §6 (DDL/RLS), §4.12 (event_key), §10.
-- Verified API taxonomy: docs/research/polymarket-live-shapes.md.

create extension if not exists "pgcrypto";

-- ============================================================================
--  owner model (single owner today, RLS-ready / multi-tenant-safe)
-- ============================================================================
create table app_settings (
  id             boolean primary key default true check (id),   -- enforces single row
  owner_id       uuid not null,                                 -- Supabase auth user id (auth.uid())
  funder_address text not null,                                 -- on-chain proxy/Safe wallet (data-api ?user=)
  signer_address text,                                          -- signer EOA (POLY_ADDRESS for L2-HMAC); PUBLIC
  created_at     timestamptz not null default now()
);

comment on table  app_settings is 'Single-row owner configuration. Holds only PUBLIC identifiers — never secrets/keys.';
comment on column app_settings.id is 'Always true; primary-key CHECK enforces exactly one row.';
comment on column app_settings.owner_id is 'Supabase auth user id; every owner-scoped row defaults to this via app_owner().';
comment on column app_settings.funder_address is 'POLYMARKET_FUNDER_ADDRESS — proxy/Safe wallet, public on-chain query key for data-api.';
comment on column app_settings.signer_address is 'POLYMARKET_WALLET_ADDRESS — signer EOA used as POLY_ADDRESS for read HMAC. Public; NOT derived from any private key.';

-- Resolves the single owner id for default-scoping of every owner-keyed table.
create or replace function app_owner() returns uuid
  language sql stable security definer set search_path = public
  as $$ select owner_id from app_settings limit 1 $$;

comment on function app_owner() is 'Returns the single owner_id from app_settings; used as the column default on owner-scoped tables.';

-- ============================================================================
--  enums
-- ============================================================================
-- VERIFIED live taxonomy = TRADE, REDEEM, YIELD, MAKER_REBATE, REWARD
-- (docs/research/polymarket-live-shapes.md). SPLIT/MERGE/CONVERSION/TAKER_REBATE/
-- REFERRAL_REWARD/OTHER retained for forward-compat only (none observed on this account).
create type activity_kind as enum
  ('TRADE','REDEEM','YIELD','REWARD','MAKER_REBATE',
   'CONVERSION','MERGE','SPLIT','TAKER_REBATE','REFERRAL_REWARD','OTHER');
create type flow_kind        as enum ('DEPOSIT','WITHDRAWAL');
create type trade_side       as enum ('BUY','SELL');
create type sync_kind        as enum ('full','incremental','positions','markets','activity','metrics');
create type sync_status      as enum ('running','success','partial','failed');
create type lifecycle_status as enum ('open','closed');
create type disposition_kind as enum ('SOLD','MERGED','REDEEMED','WORTHLESS','OPEN');

-- ============================================================================
--  markets — UPSERT KEY: condition_id
-- ============================================================================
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
);
create index markets_category_idx on markets (category);
create index markets_resolved_idx on markets (resolved, resolved_at);
create index markets_event_idx    on markets (event_slug);

comment on table  markets is 'Market metadata mirrored from gamma /markets. UPSERT on condition_id (DO UPDATE).';
comment on column markets.condition_id is 'Polymarket conditionId — natural primary key.';
comment on column markets.neg_risk is 'negRisk multi-outcome market flag (common for the sports markets on this account).';
comment on column markets.tick_size is 'Price tick (default 0.01). NUMERIC, never float.';
comment on column markets.resolution_outcome is 'Winning outcome label once resolved (from gamma outcomePrices / inferred REDEEM).';
comment on column markets.raw is 'Verbatim gamma market payload for audit/replay.';

-- ============================================================================
--  market_tokens — UPSERT KEY: token_id
-- ============================================================================
create table market_tokens (
  token_id      text primary key,                               -- = `asset` (ERC1155 tokenId, uint256)
  condition_id  text not null references markets(condition_id) on delete cascade,
  owner_id      uuid not null default app_owner(),
  outcome       text, outcome_index smallint, last_price numeric(10,6),
  updated_at    timestamptz not null default now()
);
create index market_tokens_condition_idx on market_tokens (condition_id);

comment on table  market_tokens is 'Outcome tokens per market (data-api `asset`). UPSERT on token_id (DO UPDATE).';
comment on column market_tokens.token_id is 'ERC1155 tokenId (uint256) as TEXT — also the data-api `asset` field.';
comment on column market_tokens.condition_id is 'FK to markets.condition_id (cascade delete with parent market).';

-- ============================================================================
--  activity_events — RAW normalized ledger (source of truth). UPSERT KEY: event_key
-- ============================================================================
-- event_key = sha256 over CANONICALIZED bytes per §4.12 (fixed field order, fixed-scale
-- Decimal strings, 0x00 null sentinel, 0x1F separator). ON CONFLICT (event_key) DO NOTHING.
create table activity_events (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  event_key        text not null unique,                        -- IDEMPOTENCY KEY (§4.12)
  wallet           text not null, ts timestamptz not null,
  event_type       activity_kind not null,
  condition_id     text, asset text, side trade_side,
  size             numeric(38,8), usdc_size numeric(38,6), price numeric(10,6),
  outcome          text, outcome_index smallint, transaction_hash text,
  title            text, slug text, event_slug text, icon text,
  raw              jsonb not null, sync_run_id uuid,
  ingested_at      timestamptz not null default now()
);
create index activity_ts_idx        on activity_events (ts desc);
create index activity_condition_idx on activity_events (condition_id);
create index activity_asset_idx     on activity_events (asset);
create index activity_type_idx      on activity_events (event_type);
create index activity_txhash_idx    on activity_events (transaction_hash);

comment on table  activity_events is 'RAW normalized activity ledger mirroring data-api /activity (the reconstruction spine). Idempotent on event_key.';
comment on column activity_events.event_key is 'sha256 over canonicalized field bytes (§4.12). The ONLY dedup key; built solely by the shared canonicalizer.';
comment on column activity_events.ts is 'Event time (data-api timestamps are UNIX SECONDS UTC — converted to timestamptz on ingest).';
comment on column activity_events.size is 'Shares (NUMERIC(38,8)). For REDEEM/income equals usdc payout per verified shapes.';
comment on column activity_events.usdc_size is 'USDC cash magnitude (NUMERIC(38,6) = 6 USDC decimals). Never float.';
comment on column activity_events.outcome_index is 'Outcome index; REDEEM and income events use 999 per verified shapes.';
comment on column activity_events.raw is 'Verbatim data-api /activity payload for audit/replay.';

-- ============================================================================
--  fills — granular fills, PERSISTED FROM CLOB /data/trades ONLY [B6]. UPSERT KEY: dedup_key
-- ============================================================================
-- CLOB /data/trades has fee_rate_bps + maker/taker. data-api /trades is a NON-PERSISTED
-- cross-check (scale oracle + recon sanity) and never lands here. dedup_key UNIQUE -> DO NOTHING.
create table fills (
  id               bigint generated always as identity primary key,
  owner_id         uuid not null default app_owner(),
  dedup_key        text not null unique,                        -- = clob_trade_id (CLOB `id`)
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

comment on table  fills is 'Granular CLOB fills (authoritative, fee-bearing). PERSISTED FROM CLOB /data/trades ONLY (B6).';
comment on column fills.dedup_key is 'Idempotency key = clob_trade_id (CLOB always supplies `id`). UNIQUE -> ON CONFLICT DO NOTHING.';
comment on column fills.source is 'CHECK(source = ''clob'') enforces the CLOB-only invariant — data-api /trades must never be written here.';
comment on column fills.fee_rate_bps is 'Fee rate in basis points from CLOB (verified 0 on this account; folded consistently into cash + realized).';

-- ============================================================================
--  usdc_transfers — RAW Polygonscan ERC-20 transfers on FUNDER [ADDED]. UPSERT KEY: transfer_key
-- ============================================================================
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

comment on table  usdc_transfers is 'RAW on-chain USDC ERC-20 transfers touching the FUNDER (Polygonscan tokentx). Drives external-flow netting + R5. Idempotent on transfer_key.';
comment on column usdc_transfers.transfer_key is 'Idempotency key = transaction_hash || '':'' || log_index. UNIQUE -> DO NOTHING.';
comment on column usdc_transfers.value_usdc is 'Transfer amount in USDC (NUMERIC(38,6)); sign vs FUNDER resolved at read/classify time.';

-- ============================================================================
--  cash_flows — classified EXTERNAL deposits/withdrawals [ADDED]. UPSERT KEY: transaction_hash
-- ============================================================================
-- Computed by recon/flows.py from usdc_transfers minus internal settlement legs / known contracts.
-- DEPOSIT/WITHDRAWAL are NOT stored in activity_events; they live here.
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

comment on table  cash_flows is 'Classified EXTERNAL deposits/withdrawals (capital flows) so returns are not polluted by capital movement. UPSERT on transaction_hash.';
comment on column cash_flows.amount is 'Signed USDC flow: +deposit / -withdrawal (NUMERIC(38,6)). Feeds Modified-Dietz F_d (§4.9).';

-- ============================================================================
--  token_price_history — cached /prices-history marks [ADDED]. UPSERT KEY: (token_id, ts)
-- ============================================================================
-- Shared market data (no owner_id); owner gate is a constant-true RLS policy below.
create table token_price_history (
  token_id   text not null,
  ts         timestamptz not null,
  price      numeric(10,6) not null,
  fidelity   integer not null default 60,                       -- bucket minutes
  primary key (token_id, ts)
);
create index token_price_history_token_idx on token_price_history (token_id);

comment on table  token_price_history is 'Cached per-token marks from CLOB /prices-history for historical mark-to-market. UPSERT on (token_id, ts).';
comment on column token_price_history.fidelity is 'Bucket resolution in minutes (the /prices-history `fidelity` param).';

-- ============================================================================
--  positions — CURRENT snapshot (mirror of data-api /positions). UPSERT KEY: token_id
-- ============================================================================
-- Tokens absent from the latest snapshot are reconciled to is_open = false.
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

comment on table  positions is 'CURRENT position snapshot mirrored from data-api /positions (cross-check oracle for recon R1-R4). UPSERT on token_id.';
comment on column positions.size is 'Current share quantity (NUMERIC(38,8)).';
comment on column positions.avg_price is 'Polymarket-reported average cost; cross-checked against our WAC (R2).';
comment on column positions.is_open is 'Snapshot reconciliation flag; tokens missing from the latest /positions pull are set false.';

-- ============================================================================
--  position_lifecycles — COMPUTED round-trips (recon engine). UPSERT KEY: (token_id, lifecycle_index)
-- ============================================================================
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

comment on table  position_lifecycles is 'COMPUTED round-trip lifecycles per token (recon output #1); the win/loss unit for §5.4. UPSERT on (token_id, lifecycle_index).';
comment on column position_lifecycles.lifecycle_index is 'Monotonic per-token index; a new lifecycle opens after a zero-cross (flat) reset.';
comment on column position_lifecycles.disposition is 'How the lifecycle ended: SOLD/MERGED/REDEEMED/WORTHLESS/OPEN.';
comment on column position_lifecycles.resolved_outcome is 'y ∈ {0,1} for held-to-resolution forecasting skill (§5.8); NULL if not resolution-settled.';

-- ============================================================================
--  daily_equity — per-day equity/cash/flows/returns (recon output). UPSERT KEY: (owner_id, day)
-- ============================================================================
create table daily_equity (
  owner_id        uuid not null default app_owner(),
  day             date not null,
  equity          numeric(38,6) not null,
  cash            numeric(38,6) not null default 0,
  positions_value numeric(38,6) not null default 0,
  deposits        numeric(38,6) not null default 0,
  withdrawals     numeric(38,6) not null default 0,
  net_flow        numeric(38,6) not null default 0,             -- EXTERNAL flow F_d only (income excluded)
  realized_pnl    numeric(38,6) not null default 0,             -- cumulative trading realized (excl. income)
  unrealized_pnl  numeric(38,6) not null default 0,
  incentive_income numeric(38,6) not null default 0,            -- cumulative income_cum (YIELD+MAKER_REBATE+REWARD)
  daily_return    numeric(18,8),                                -- CANONICAL r_d: daily Modified-Dietz arithmetic (§4.9)
  cum_return      numeric(18,8),                                -- chained Π(1+r_d)−1 over defined days (§4.9)
  drawdown        numeric(18,8),
  is_active_exposure boolean not null default false,            -- risk-universe membership (§4.7/§5.2)
  computed_at     timestamptz not null default now(),
  primary key (owner_id, day)
);
create index daily_equity_day_idx on daily_equity (day desc);

comment on table  daily_equity is 'Per-UTC-day equity / cash / external-flow / return series (recon output #2/#3). UPSERT on (owner_id, day).';
comment on column daily_equity.net_flow is 'EXTERNAL net flow F_d only (deposits−withdrawals); internal trade/redeem/income cash is NOT a flow (§4.9).';
comment on column daily_equity.realized_pnl is 'Cumulative TRADING realized PnL; excludes incentive income (which lives in incentive_income).';
comment on column daily_equity.daily_return is 'CANONICAL daily return r_d (Modified-Dietz, flow-adjusted, arithmetic, §4.9). NULL when E_{d−1}+w·F_d ≤ DUST (day excluded from risk universe + chain).';
comment on column daily_equity.cum_return is 'Geometric chain Π(1+r_d)−1 over defined days only; carries prior value forward on NULL-r_d days (§4.9).';
comment on column daily_equity.is_active_exposure is 'True if held exposure at day end OR a trade/redeem landed that day; defines the risk-return universe (§5.2).';

-- ============================================================================
--  metrics_snapshot — computed metrics blobs (snapshot history). UPSERT KEY: (scope, as_of)
-- ============================================================================
-- as_of = sync_runs.cursor_to truncated to the sync cadence (NOT now()), so re-running the same
-- boundary DO-UPDATEs in place instead of appending a near-duplicate every run.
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

comment on table  metrics_snapshot is 'History of computed metrics blobs, one row per (scope, as_of). UPSERT on (scope, as_of) -> DO UPDATE.';
comment on column metrics_snapshot.scope is 'Window scope: all | 7d | 30d | 90d | ytd.';
comment on column metrics_snapshot.as_of is 'Truncated sync boundary (sync_runs.cursor_to to cadence), NOT now(); makes re-runs upsert in place.';
comment on column metrics_snapshot.metrics is 'Full computed metrics catalog (§5) as JSONB; versioned by schema_version.';

-- ============================================================================
--  sync_runs — ingestion/compute run log
-- ============================================================================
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

comment on table  sync_runs is 'Log of ingestion/compute runs with cursors, counts, and recon breaches.';
comment on column sync_runs.counts is 'Per-run tallies incl. recon_breaches (token/day + gate id). NEVER contains secrets.';
comment on column sync_runs.error is 'Error MESSAGE only — credential values must never be written here.';

-- ============================================================================
--  Row-Level Security
-- ============================================================================
-- service_role (worker + backend) has BYPASSRLS -> ingests/computes freely.
-- `authenticated` may only SELECT its own rows. `anon` is denied (no policies).
-- NO INSERT/UPDATE/DELETE policies for `authenticated` => all writes via service_role only.
do $$ declare t text; begin
  foreach t in array array[
    'app_settings','markets','market_tokens','activity_events','fills','usdc_transfers',
    'cash_flows','token_price_history','positions','position_lifecycles','daily_equity',
    'metrics_snapshot','sync_runs'] loop
    execute format('alter table %I enable row level security;', t);
    execute format('alter table %I force  row level security;', t);
  end loop;
end $$;

-- Owner-scoped SELECT for every owner-keyed table.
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

-- token_price_history has no owner_id (shared market data) — gate via constant-true owner check.
create policy tph_owner_select on token_price_history
  for select to authenticated using (auth.uid() = app_owner());

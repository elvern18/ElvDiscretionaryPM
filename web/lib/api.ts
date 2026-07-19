// Static real-data snapshot client (replaces the FastAPI backend fetch).
//
// The dashboard ships a REAL-data snapshot baked at build time by
// scripts/export_snapshot.py, which runs the verified money-math engine
// (PolymarketReadClient -> recon -> compute_metrics) and dumps the EXACT
// FastAPI wire JSON. Every function below returns those precomputed numbers,
// filtered / sorted / paginated in memory — no network, no backend, no secrets.
//
// Kept `server-only` so the bundled snapshot never ships in a client chunk and
// the module boundary matches the previous backend client. Every exported
// function keeps its original signature + return type, so page code is unchanged.
import "server-only";

import type {
  Calibration,
  CalendarHeatmap,
  CategoryBreakdownResponse,
  DateTimeString,
  Decimal,
  DrawdownSeries,
  EquityCurve,
  Health,
  HistogramBasis,
  OpenPosition,
  OpenPositionsResponse,
  OverviewKPIs,
  Paginated_TradeRow,
  PositionSort,
  RangeParam,
  ReturnsHistogram,
  RiskPanel,
  SyncKind,
  SyncRun,
  SyncTriggerResponse,
  TradeRow,
  TradeSide,
  TradeStatus,
} from "@/lib/types";

import calendarSnapshot from "@/lib/snapshot/calendar.json";
import calibrationSnapshot from "@/lib/snapshot/calibration.json";
import categorySnapshot from "@/lib/snapshot/category.json";
import drawdownSnapshot from "@/lib/snapshot/drawdown.json";
import equitySnapshot from "@/lib/snapshot/equity.json";
import histogramSnapshot from "@/lib/snapshot/histogram.json";
import metaSnapshot from "@/lib/snapshot/meta.json";
import overviewSnapshot from "@/lib/snapshot/overview.json";
import positionsSnapshot from "@/lib/snapshot/positions.json";
import riskSnapshot from "@/lib/snapshot/risk.json";
import tradesSnapshot from "@/lib/snapshot/trades.json";

// --- snapshot-only wrapper shapes ------------------------------------------

interface TradesSnapshot {
  items: TradeRow[];
  total: number;
  // Market-level filter inputs (title/category/settled), keyed on condition_id —
  // mirrors Repository._trade_condition_filter so getTrades filters identically.
  markets_meta: Record<string, { title: string | null; category: string | null; settled: boolean }>;
}

interface PositionsSnapshot {
  default: OpenPositionsResponse; // all open positions, value-desc, exact totals
  redeemable: OpenPositionsResponse; // redeemable-only, exact totals
}

interface CalendarSnapshot {
  years: Record<string, CalendarHeatmap>;
  defaultYear: number;
}

export interface SnapshotMeta {
  generated_at: DateTimeString;
  as_of: DateTimeString;
  funder_masked: string;
}

// Cast the JSON (Decimal money serialized as JSON number, per the backend
// Money serializer) to the typed contract. `unknown` bridges the number↔string
// nominal gap; lib/format.ts parses both at the display layer.
const OVERVIEW = overviewSnapshot as unknown as Record<RangeParam, OverviewKPIs>;
const EQUITY = equitySnapshot as unknown as Record<RangeParam, EquityCurve>;
const DRAWDOWN = drawdownSnapshot as unknown as Record<RangeParam, DrawdownSeries>;
const HISTOGRAM = histogramSnapshot as unknown as Record<RangeParam, ReturnsHistogram>;
const CATEGORY = categorySnapshot as unknown as Record<RangeParam, CategoryBreakdownResponse>;
const RISK = riskSnapshot as unknown as Record<RangeParam, RiskPanel>;
const CALIBRATION = calibrationSnapshot as unknown as Record<RangeParam, Calibration>;
const TRADES = tradesSnapshot as unknown as TradesSnapshot;
const POSITIONS = positionsSnapshot as unknown as PositionsSnapshot;
const CALENDAR = calendarSnapshot as unknown as CalendarSnapshot;

/** Provenance for the Settings page ("Static snapshot — generated …"). */
export const SNAPSHOT_META = metaSnapshot as unknown as SnapshotMeta;

function resolve<T>(value: T): Promise<T> {
  return Promise.resolve(value);
}

// ---- Range-scoped endpoints (default "all") -------------------------------

export function getHealth(): Promise<Health> {
  return resolve({
    status: "ok",
    version: "snapshot",
    db_ok: true,
    last_sync_at: SNAPSHOT_META.generated_at,
    last_sync_status: "success",
  });
}

export function getOverview(range: RangeParam = "all"): Promise<OverviewKPIs> {
  return resolve(OVERVIEW[range] ?? OVERVIEW.all);
}

export function getEquity(range: RangeParam = "all"): Promise<EquityCurve> {
  return resolve(EQUITY[range] ?? EQUITY.all);
}

export function getDrawdown(range: RangeParam = "all"): Promise<DrawdownSeries> {
  return resolve(DRAWDOWN[range] ?? DRAWDOWN.all);
}

export function getReturnsHistogram(
  opts: { range?: RangeParam; basis?: HistogramBasis; bins?: number } = {}
): Promise<ReturnsHistogram> {
  // The snapshot materializes the UI's only request: basis "daily", 30 bins.
  const { range = "all" } = opts;
  return resolve(HISTOGRAM[range] ?? HISTOGRAM.all);
}

export function getCategoryBreakdown(
  range: RangeParam = "all"
): Promise<CategoryBreakdownResponse> {
  return resolve(CATEGORY[range] ?? CATEGORY.all);
}

export function getRisk(
  opts: { range?: RangeParam; confidence?: number } = {}
): Promise<RiskPanel> {
  const { range = "all" } = opts; // panel reports 95 + 99; `confidence` is informational
  return resolve(RISK[range] ?? RISK.all);
}

export function getCalibration(range: RangeParam = "all"): Promise<Calibration> {
  return resolve(CALIBRATION[range] ?? CALIBRATION.all);
}

// ---- Trades (filter + sort newest-first + paginate) -----------------------

function matchingConditionIds(f: {
  category?: string;
  status?: TradeStatus;
  search?: string;
}): Set<string> {
  const needle = f.search?.toLowerCase();
  const out = new Set<string>();
  for (const [cid, m] of Object.entries(TRADES.markets_meta)) {
    if (f.category && m.category !== f.category) continue;
    if (f.status === "open" && m.settled) continue;
    if (f.status === "closed" && !m.settled) continue;
    if (needle && !(m.title ?? "").toLowerCase().includes(needle)) continue;
    out.add(cid);
  }
  return out;
}

export function getTrades(
  opts: {
    limit?: number;
    offset?: number;
    category?: string;
    side?: TradeSide;
    from?: string;
    to?: string;
    status?: TradeStatus;
    search?: string;
  } = {}
): Promise<Paginated_TradeRow> {
  const { limit = 50, offset = 0, category, side, from, to, status, search } = opts;

  // TRADES.items is already newest-first (matches ORDER BY ts DESC).
  let items = TRADES.items;
  if (category || status || search) {
    const conditions = matchingConditionIds({ category, status, search });
    items = items.filter((t) => t.condition_id !== null && conditions.has(t.condition_id));
  }
  if (side) items = items.filter((t) => t.side === side);
  // Date bounds are lexicographic on the ISO ts, matching PostgREST gte/lte where
  // a bare date casts to midnight (so an intraday `to`-day fill is excluded).
  if (from) items = items.filter((t) => t.ts >= from);
  if (to) items = items.filter((t) => t.ts <= to);

  const total = items.length;
  const page = items.slice(offset, offset + limit);
  const next_offset = offset + limit < total ? offset + limit : null;
  return resolve({ items: page, total, limit, offset, next_offset });
}

// ---- Positions (sort + optional redeemable filter) ------------------------

function numericValue(value: Decimal | null): number {
  if (value === null) return Number.NEGATIVE_INFINITY;
  const n = Number(value);
  return Number.isFinite(n) ? n : Number.NEGATIVE_INFINITY;
}

function compareEndDate(a: DateTimeString | null, b: DateTimeString | null): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1; // nulls last (ascending)
  if (b === null) return -1;
  return a < b ? -1 : a > b ? 1 : 0;
}

function sortPositions(list: OpenPosition[], sort: PositionSort): OpenPosition[] {
  const sorted = [...list];
  if (sort === "end_date") {
    sorted.sort((a, b) => compareEndDate(a.end_date, b.end_date)); // ascending
    return sorted;
  }
  const pick = sort === "pnl" ? (p: OpenPosition) => p.cash_pnl : (p: OpenPosition) => p.current_value;
  sorted.sort((a, b) => numericValue(pick(b)) - numericValue(pick(a))); // descending
  return sorted;
}

export function getPositions(
  opts: { sort?: PositionSort; redeemable_only?: boolean } = {}
): Promise<OpenPositionsResponse> {
  const { sort = "value", redeemable_only } = opts;
  const base = redeemable_only ? POSITIONS.redeemable : POSITIONS.default;
  return resolve({ ...base, positions: sortPositions(base.positions, sort) });
}

// ---- Calendar -------------------------------------------------------------

export function getCalendar(year?: number): Promise<CalendarHeatmap> {
  const key = String(year ?? CALENDAR.defaultYear);
  return resolve(CALENDAR.years[key] ?? CALENDAR.years[String(CALENDAR.defaultYear)]);
}

// ---- Sync (static stubs — no backend to enqueue against) ------------------

const STATIC_RUN_ID = "00000000-0000-0000-0000-000000000000";

function staticSyncRun(): SyncRun {
  return {
    id: STATIC_RUN_ID,
    kind: "snapshot",
    status: "success",
    started_at: SNAPSHOT_META.generated_at,
    finished_at: SNAPSHOT_META.generated_at,
    counts: {},
    error: null,
  };
}

export function triggerSync(kind: SyncKind): Promise<SyncTriggerResponse> {
  return resolve({ run_id: STATIC_RUN_ID, status: "queued", triggered_by: `snapshot:${kind}` });
}

export function getSyncRun(runId: string): Promise<SyncRun> {
  return resolve({ ...staticSyncRun(), id: runId });
}

export function getSyncRuns(limit = 20): Promise<SyncRun[]> {
  return resolve([staticSyncRun()].slice(0, limit));
}

// TS mirrors of the backend Pydantic v2 response shapes (spec §7.1).
//
// Wire-format conventions (FastAPI + Pydantic v2 JSON mode):
//   - Decimal  → serialized as a STRING (exact money; never parse for math,
//                only for display via lib/format.ts).
//   - datetime → ISO-8601 string.
//   - date     → "YYYY-MM-DD" string.
//   - UUID     → string.
// Keep this file in lockstep with api/schemas.py; it can later be regenerated
// from the backend OpenAPI export (spec §9.5).

export type Decimal = string;
export type DateString = string; // YYYY-MM-DD
export type DateTimeString = string; // ISO-8601
export type UUIDString = string;

export type RangeParam = "7d" | "30d" | "90d" | "ytd" | "all";
export type TradeSide = "BUY" | "SELL";
export type HistogramBasis = "daily" | "per_trade";
export type TradeStatus = "open" | "closed";
export type PositionSort = "value" | "pnl" | "end_date";
export type SyncKind = "full" | "incremental";

export interface Health {
  status: "ok" | "degraded";
  version: string;
  db_ok: boolean;
  last_sync_at: DateTimeString | null;
  last_sync_status: string | null;
}

export interface OverviewKPIs {
  as_of: DateTimeString;
  equity: Decimal;
  cash: Decimal;
  positions_value: Decimal;
  net_deposits: Decimal;
  total_realized_pnl: Decimal;
  total_unrealized_pnl: Decimal;
  total_return_pct: Decimal;
  roi_pct: Decimal;
  twr_pct: Decimal;
  xirr_pct: Decimal | null;
  win_rate: number;
  profit_factor: number;
  avg_win: Decimal;
  avg_loss: Decimal;
  expectancy: Decimal;
  sharpe: number;
  sortino: number;
  max_drawdown_pct: number;
  open_positions: number;
  trades_count: number;
  markets_traded: number;
}

export interface EquityPoint {
  day: DateString;
  equity: Decimal;
  net_flow: Decimal;
  daily_return: number | null;
  cum_return: number | null;
}

export interface EquityCurve {
  range: string;
  resolution: "daily";
  points: EquityPoint[];
}

export interface DrawdownPoint {
  day: DateString;
  equity: Decimal;
  peak: Decimal;
  drawdown_pct: number;
}

export interface DrawdownSeries {
  range: string;
  max_drawdown_pct: number;
  current_drawdown_pct: number;
  longest_recovery_days: number | null;
  points: DrawdownPoint[];
}

export interface HistogramBin {
  lower: number;
  upper: number;
  count: number;
}

export interface ReturnsHistogram {
  range: string;
  basis: HistogramBasis;
  bins: HistogramBin[];
  mean: number;
  std: number;
  skew: number;
  kurtosis: number;
}

export interface TradeRow {
  id: number;
  ts: DateTimeString;
  condition_id: string | null;
  title: string | null;
  category: string | null;
  outcome: string | null;
  side: TradeSide;
  price: Decimal;
  size: Decimal;
  usdc_amount: Decimal;
  realized_pnl: Decimal | null;
  transaction_hash: string | null;
}

export interface Paginated_TradeRow {
  items: TradeRow[];
  total: number;
  limit: number;
  offset: number;
  next_offset: number | null;
}

export interface OpenPosition {
  token_id: string;
  condition_id: string | null;
  title: string | null;
  category: string | null;
  outcome: string | null;
  size: Decimal;
  avg_price: Decimal | null;
  cur_price: Decimal | null;
  current_value: Decimal | null;
  cash_pnl: Decimal | null;
  percent_pnl: Decimal | null;
  redeemable: boolean;
  end_date: DateTimeString | null;
}

export interface OpenPositionsResponse {
  as_of: DateTimeString;
  total_value: Decimal;
  total_unrealized_pnl: Decimal;
  count: number;
  positions: OpenPosition[];
}

export interface CategoryBreakdown {
  category: string;
  trades: number;
  volume: Decimal;
  realized_pnl: Decimal;
  win_rate: number;
  exposure: Decimal;
  pnl_share_pct: number;
}

export interface CategoryBreakdownResponse {
  range: string;
  items: CategoryBreakdown[];
}

export interface RiskPanel {
  as_of: DateTimeString;
  var_95: Decimal;
  var_99: Decimal;
  cvar_95: Decimal;
  cvar_99: Decimal;
  var_method: "historical" | "cornish_fisher";
  horizon: "active_exposure_day";
  risk_universe_n: number;
  annualization_factor: number;
  marking_fallback_days: number;
  gross_exposure: Decimal;
  net_exposure: Decimal;
  exposure_pct_equity: number;
  largest_position_pct: number;
  top5_concentration_pct: number;
  herfindahl_index: number;
  effective_positions: number;
  num_positions: number;
  event_cluster_worst_day_loss: Decimal;
  category_concentration: Record<string, number>;
}

export interface CalibrationBin {
  p_lower: number;
  p_upper: number;
  mean_pred: number;
  empirical_freq: number;
  n: number;
  wilson_low: number;
  wilson_high: number;
}

export interface Calibration {
  brier_score: number;
  log_loss: number;
  ece: number;
  mean_edge: number;
  n_resolved: number;
  bins: CalibrationBin[];
}

export interface CalendarCell {
  day: DateString;
  realized_pnl: Decimal;
  trades: number;
  return_pct: number | null;
}

export interface CalendarHeatmap {
  year: number;
  total_pnl: Decimal;
  best_day: CalendarCell | null;
  worst_day: CalendarCell | null;
  cells: CalendarCell[];
}

export interface SyncTriggerResponse {
  run_id: UUIDString;
  status: "queued" | "running";
  triggered_by: string;
}

export interface SyncRun {
  id: UUIDString;
  kind: string;
  status: string;
  started_at: DateTimeString;
  finished_at: DateTimeString | null;
  counts: Record<string, number>;
  error: string | null;
}

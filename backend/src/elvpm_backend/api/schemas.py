"""Pydantic v2 response models — the FastAPI contract (spec §7.1).

Money fields are typed `Decimal` and stay exact through this layer; FastAPI's
`jsonable_encoder` renders them as JSON numbers at the wire boundary (the only
place a float appears). Statistical ratios are `float` by nature. These shapes
mirror §7.1 EXACTLY — field names, order, and optionality are part of the contract.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, PlainSerializer

# Money stays exact `Decimal` through validation/computation and is rendered as a
# JSON number only at the serialization boundary (spec §7.1: "Decimal→float at the
# boundary"). Quantization/exactness lives upstream in recon/metrics, never here.
Money = Annotated[
    Decimal,
    PlainSerializer(lambda v: float(v), return_type=float, when_used="json"),
]


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    db_ok: bool
    last_sync_at: datetime | None
    last_sync_status: str | None


class OverviewKPIs(BaseModel):
    as_of: datetime
    equity: Money
    cash: Money
    positions_value: Money
    net_deposits: Money
    total_realized_pnl: Money
    total_unrealized_pnl: Money
    total_return_pct: Money
    roi_pct: Money
    twr_pct: Money
    xirr_pct: Money | None
    win_rate: float
    profit_factor: float
    avg_win: Money
    avg_loss: Money
    expectancy: Money
    sharpe: float
    sortino: float
    max_drawdown_pct: float
    open_positions: int
    trades_count: int
    markets_traded: int


class EquityPoint(BaseModel):
    day: date
    equity: Money
    net_flow: Money
    daily_return: float | None
    cum_return: float | None


class EquityCurve(BaseModel):
    range: str
    resolution: Literal["daily"]
    points: list[EquityPoint]


class DrawdownPoint(BaseModel):
    day: date
    equity: Money
    peak: Money
    drawdown_pct: float


class DrawdownSeries(BaseModel):
    range: str
    max_drawdown_pct: float
    current_drawdown_pct: float
    longest_recovery_days: int | None
    points: list[DrawdownPoint]


class HistogramBin(BaseModel):
    lower: float
    upper: float
    count: int


class ReturnsHistogram(BaseModel):
    range: str
    basis: Literal["daily", "per_trade"]
    bins: list[HistogramBin]
    mean: float
    std: float
    skew: float
    kurtosis: float


class TradeRow(BaseModel):
    id: int
    ts: datetime
    condition_id: str | None
    title: str | None
    category: str | None
    outcome: str | None
    side: Literal["BUY", "SELL"]
    price: Money
    size: Money
    usdc_amount: Money
    realized_pnl: Money | None
    transaction_hash: str | None


class Paginated_TradeRow(BaseModel):
    items: list[TradeRow]
    total: int
    limit: int
    offset: int
    next_offset: int | None


class OpenPosition(BaseModel):
    token_id: str
    condition_id: str | None
    title: str | None
    category: str | None
    outcome: str | None
    size: Money
    avg_price: Money | None
    cur_price: Money | None
    current_value: Money | None
    cash_pnl: Money | None
    percent_pnl: Money | None
    redeemable: bool
    end_date: datetime | None


class OpenPositionsResponse(BaseModel):
    as_of: datetime
    total_value: Money
    total_unrealized_pnl: Money
    count: int
    positions: list[OpenPosition]


class CategoryBreakdown(BaseModel):
    category: str
    trades: int
    volume: Money
    realized_pnl: Money
    win_rate: float
    exposure: Money
    pnl_share_pct: float


class CategoryBreakdownResponse(BaseModel):
    range: str
    items: list[CategoryBreakdown]


class RiskPanel(BaseModel):
    as_of: datetime
    var_95: Money
    var_99: Money
    cvar_95: Money
    cvar_99: Money
    var_method: Literal["historical", "cornish_fisher"]
    horizon: Literal["active_exposure_day"]
    risk_universe_n: int
    annualization_factor: float
    marking_fallback_days: int
    gross_exposure: Money
    net_exposure: Money
    exposure_pct_equity: float
    largest_position_pct: float
    top5_concentration_pct: float
    herfindahl_index: float
    effective_positions: float
    num_positions: int
    event_cluster_worst_day_loss: Money
    category_concentration: dict[str, float]


class CalibrationBin(BaseModel):
    p_lower: float
    p_upper: float
    mean_pred: float
    empirical_freq: float
    n: int
    wilson_low: float
    wilson_high: float


class Calibration(BaseModel):
    brier_score: float
    log_loss: float
    ece: float
    mean_edge: float
    n_resolved: int
    bins: list[CalibrationBin]


class CalendarCell(BaseModel):
    day: date
    realized_pnl: Money
    trades: int
    return_pct: float | None


class CalendarHeatmap(BaseModel):
    year: int
    total_pnl: Money
    best_day: CalendarCell | None
    worst_day: CalendarCell | None
    cells: list[CalendarCell]


class SyncTriggerResponse(BaseModel):
    run_id: UUID
    status: Literal["queued", "running"]
    triggered_by: str


class SyncRun(BaseModel):
    id: UUID
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    counts: dict
    error: str | None

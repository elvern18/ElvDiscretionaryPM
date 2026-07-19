"""Pure builders: precomputed rows / metrics blobs -> Pydantic response models.

Routers stay thin by delegating all shaping here. These functions do only light,
deterministic presentation work (coalescing, running-max for the drawdown chart,
fixed-width histogram binning) over ALREADY-computed values — never recon/metrics
recomputation. Money stays `Decimal` until FastAPI serializes it at the boundary.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from elvpm_backend.api.schemas import (
    CalendarCell,
    CalendarHeatmap,
    Calibration,
    CalibrationBin,
    CategoryBreakdown,
    CategoryBreakdownResponse,
    DrawdownPoint,
    DrawdownSeries,
    EquityCurve,
    EquityPoint,
    Health,
    HistogramBin,
    OpenPosition,
    OpenPositionsResponse,
    OverviewKPIs,
    Paginated_TradeRow,
    ReturnsHistogram,
    RiskPanel,
    SyncRun,
    TradeRow,
)
from elvpm_backend.metrics.base import excess_kurtosis, sample_std, skewness

VALID_RANGES = ("7d", "30d", "90d", "ytd", "all")
_ZERO = Decimal("0")


# --- coercion helpers ------------------------------------------------------------


def _dec(value: Any, default: Decimal = _ZERO) -> Decimal:
    """Coerce a stored money value (str/number/None) to Decimal; default on None."""
    if value is None or value == "":
        return default
    return Decimal(str(value))


def _opt_dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


def _flt(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    return float(value)


def _opt_flt(value: Any) -> float | None:
    return None if value is None else float(value)


def _to_date(value: Any) -> date:
    """Coerce a date / datetime / ISO string to a `date`."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()


# --- ranges ----------------------------------------------------------------------


def range_start_day(range_value: str, today: date) -> date | None:
    """Lower-bound day for a `range` query (None = all history)."""
    if range_value == "7d":
        return today - timedelta(days=7)
    if range_value == "30d":
        return today - timedelta(days=30)
    if range_value == "90d":
        return today - timedelta(days=90)
    if range_value == "ytd":
        return date(today.year, 1, 1)
    return None


# --- health ----------------------------------------------------------------------


def build_health(*, db_ok: bool, version: str, sync_row: dict | None) -> Health:
    last_status = sync_row.get("status") if sync_row else None
    last_at_raw = (sync_row.get("finished_at") or sync_row.get("started_at")) if sync_row else None
    status = "ok" if (db_ok and last_status != "failed") else "degraded"
    return Health(
        status=status,
        version=version,
        db_ok=db_ok,
        last_sync_at=last_at_raw,
        last_sync_status=last_status,
    )


# --- overview --------------------------------------------------------------------


def build_overview(blob: dict | None, counts: dict, *, now: datetime) -> OverviewKPIs:
    blob = blob or {}
    pnl = blob.get("pnl") or {}
    ret = blob.get("returns") or {}
    wl = blob.get("winloss") or {}
    risk = blob.get("risk") or {}
    dd = risk.get("drawdown") or {}
    sharpe = risk.get("sharpe") or {}
    return OverviewKPIs(
        as_of=blob.get("as_of") or now,
        equity=_dec(pnl.get("equity")),
        cash=_dec(pnl.get("cash")),
        positions_value=_dec(pnl.get("positions_value")),
        net_deposits=_dec(pnl.get("net_deposits")),
        total_realized_pnl=_dec(pnl.get("realized_pnl")),
        total_unrealized_pnl=_dec(pnl.get("unrealized_pnl")),
        total_return_pct=_dec(pnl.get("total_return_pct")),
        roi_pct=_dec(pnl.get("roi_pct")),
        twr_pct=_dec(ret.get("twr_pct")),
        xirr_pct=_opt_dec(ret.get("xirr_pct")),
        win_rate=_flt(wl.get("win_rate")),
        profit_factor=_flt(wl.get("profit_factor")),
        avg_win=_dec(wl.get("avg_win")),
        avg_loss=_dec(wl.get("avg_loss")),
        expectancy=_dec(wl.get("expectancy")),
        sharpe=_flt(sharpe.get("lo")),
        sortino=_flt(risk.get("sortino")),
        max_drawdown_pct=_flt(dd.get("max_drawdown_pct")),
        open_positions=int(counts.get("open_positions", 0)),
        trades_count=int(counts.get("trades_count", 0)),
        markets_traded=int(counts.get("markets_traded", 0)),
    )


# --- equity / drawdown -----------------------------------------------------------


def build_equity_curve(range_value: str, rows: list[dict]) -> EquityCurve:
    points = [
        EquityPoint(
            day=r["day"],
            equity=_dec(r.get("equity")),
            net_flow=_dec(r.get("net_flow")),
            daily_return=_opt_flt(r.get("daily_return")),
            cum_return=_opt_flt(r.get("cum_return")),
        )
        for r in rows
    ]
    return EquityCurve(range=range_value, resolution="daily", points=points)


def build_drawdown(range_value: str, rows: list[dict]) -> DrawdownSeries:
    points: list[DrawdownPoint] = []
    peak = _ZERO
    peak_idx = 0
    longest_recovery: int | None = None
    underwater = False
    for i, r in enumerate(rows):
        equity = _dec(r.get("equity"))
        if equity > peak:
            if underwater:  # a completed peak-to-recovery episode just closed
                span = i - peak_idx
                longest_recovery = span if longest_recovery is None else max(longest_recovery, span)
            peak, peak_idx, underwater = equity, i, False
        elif equity < peak:
            underwater = True
        dd_pct = float(equity / peak - 1) if peak > _ZERO else 0.0
        points.append(
            DrawdownPoint(day=r["day"], equity=equity, peak=peak, drawdown_pct=dd_pct)
        )
    dd_values = [p.drawdown_pct for p in points]
    return DrawdownSeries(
        range=range_value,
        max_drawdown_pct=min(dd_values) if dd_values else 0.0,
        current_drawdown_pct=dd_values[-1] if dd_values else 0.0,
        longest_recovery_days=longest_recovery,
        points=points,
    )


# --- returns histogram -----------------------------------------------------------


def _histogram_bins(values: list[float], n_bins: int) -> list[HistogramBin]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if lo == hi:  # degenerate spread → a single unit-width bin centred on the value
        lo, hi = lo - 0.5, hi + 0.5
    width = (hi - lo) / n_bins
    counts = [0] * n_bins
    for v in values:
        idx = min(int((v - lo) / width), n_bins - 1)
        counts[idx] += 1
    return [
        HistogramBin(lower=lo + i * width, upper=lo + (i + 1) * width, count=counts[i])
        for i in range(n_bins)
    ]


def build_histogram(
    range_value: str, basis: str, values: list[float], n_bins: int
) -> ReturnsHistogram:
    mean = (sum(values) / len(values)) if values else 0.0
    return ReturnsHistogram(
        range=range_value,
        basis=basis,  # type: ignore[arg-type]
        bins=_histogram_bins(values, n_bins),
        mean=mean,
        std=sample_std(values) or 0.0,
        skew=skewness(values) or 0.0,
        kurtosis=excess_kurtosis(values) or 0.0,
    )


# --- trades / positions ----------------------------------------------------------


def build_trades(
    rows: list[dict], total: int, *, limit: int, offset: int, markets_meta: dict[str, dict]
) -> Paginated_TradeRow:
    items: list[TradeRow] = []
    for r in rows:
        meta = markets_meta.get(r.get("condition_id") or "", {})
        items.append(
            TradeRow(
                id=int(r["id"]),
                ts=r["ts"],
                condition_id=r.get("condition_id"),
                title=r.get("title") or meta.get("title"),
                category=r.get("category") or meta.get("category"),
                outcome=r.get("outcome"),
                side=r["side"],
                price=_dec(r.get("price")),
                size=_dec(r.get("size")),
                usdc_amount=_dec(r.get("usdc_amount")),
                realized_pnl=_opt_dec(r.get("realized_pnl")),
                transaction_hash=r.get("transaction_hash"),
            )
        )
    next_offset = offset + limit if (offset + limit) < total else None
    return Paginated_TradeRow(
        items=items, total=total, limit=limit, offset=offset, next_offset=next_offset
    )


def build_positions(
    rows: list[dict], markets_meta: dict[str, dict], *, now: datetime
) -> OpenPositionsResponse:
    positions: list[OpenPosition] = []
    total_value = _ZERO
    total_unrealized = _ZERO
    as_of = now
    for r in rows:
        meta = markets_meta.get(r.get("condition_id") or "", {})
        value = _opt_dec(r.get("current_value"))
        cash_pnl = _opt_dec(r.get("cash_pnl"))
        if value is not None:
            total_value += value
        if cash_pnl is not None:
            total_unrealized += cash_pnl
        if r.get("as_of"):
            as_of = r["as_of"]
        positions.append(
            OpenPosition(
                token_id=str(r["token_id"]),
                condition_id=r.get("condition_id"),
                title=r.get("title") or meta.get("title"),
                category=r.get("category") or meta.get("category"),
                outcome=r.get("outcome"),
                size=_dec(r.get("size")),
                avg_price=_opt_dec(r.get("avg_price")),
                cur_price=_opt_dec(r.get("cur_price")),
                current_value=value,
                cash_pnl=cash_pnl,
                percent_pnl=_opt_dec(r.get("percent_pnl")),
                redeemable=bool(r.get("redeemable", False)),
                end_date=r.get("end_date"),
            )
        )
    return OpenPositionsResponse(
        as_of=as_of,
        total_value=total_value,
        total_unrealized_pnl=total_unrealized,
        count=len(positions),
        positions=positions,
    )


# --- breakdown / risk / calibration ----------------------------------------------


def _category_of(condition_id: Any, markets_meta: dict[str, dict]) -> str:
    return (markets_meta.get(condition_id or "", {}) or {}).get("category") or "uncategorized"


def build_category_breakdown(
    range_value: str,
    lifecycles: list[dict],
    markets_meta: dict[str, dict],
    positions: list[dict],
) -> CategoryBreakdownResponse:
    """Aggregate closed lifecycles (+ open exposure) by gamma category."""
    agg: dict[str, dict[str, Any]] = {}

    def bucket(cat: str) -> dict[str, Any]:
        return agg.setdefault(
            cat,
            {"trades": 0, "volume": _ZERO, "realized": _ZERO, "wins": 0, "n": 0, "exposure": _ZERO},
        )

    for lc in lifecycles:
        b = bucket(_category_of(lc.get("condition_id"), markets_meta))
        b["trades"] += int(lc.get("num_fills") or 0)
        b["volume"] += _dec(lc.get("cost_basis"))
        b["realized"] += _dec(lc.get("realized_pnl"))
        b["n"] += 1
        if lc.get("is_win"):
            b["wins"] += 1
    for p in positions:
        bucket(_category_of(p.get("condition_id"), markets_meta))["exposure"] += _dec(
            p.get("current_value")
        )

    total_realized = sum((b["realized"] for b in agg.values()), _ZERO)
    items = [
        CategoryBreakdown(
            category=cat,
            trades=b["trades"],
            volume=b["volume"],
            realized_pnl=b["realized"],
            win_rate=(b["wins"] / b["n"]) if b["n"] else 0.0,
            exposure=b["exposure"],
            pnl_share_pct=(
                float(b["realized"] / total_realized) * 100.0 if total_realized != _ZERO else 0.0
            ),
        )
        for cat, b in agg.items()
    ]
    items.sort(key=lambda i: i.realized_pnl, reverse=True)
    return CategoryBreakdownResponse(range=range_value, items=items)


def build_risk(blob: dict | None, *, now: datetime) -> RiskPanel:
    blob = blob or {}
    risk = blob.get("risk") or {}
    var = risk.get("var") or {}
    expo = blob.get("exposure") or {}
    gross = _dec(expo.get("gross_exposure"))
    by_cat = expo.get("by_category") or {}
    concentration = {
        k: (float(_dec(v) / gross) if gross != _ZERO else 0.0) for k, v in by_cat.items()
    }
    return RiskPanel(
        as_of=blob.get("as_of") or now,
        var_95=_dec(var.get("var_95_usd")),
        var_99=_dec(var.get("var_99_usd")),
        cvar_95=_dec(var.get("cvar_95_usd")),
        cvar_99=_dec(var.get("cvar_99_usd")),
        var_method="historical",
        horizon="active_exposure_day",
        risk_universe_n=int(risk.get("risk_universe_n", 0)),
        annualization_factor=_flt(risk.get("annualization_factor")),
        marking_fallback_days=int(risk.get("marking_fallback_days", 0)),
        gross_exposure=gross,
        net_exposure=_dec(expo.get("net_exposure")),
        exposure_pct_equity=_flt(expo.get("exposure_pct_equity")),
        largest_position_pct=_flt(expo.get("largest_position_pct")),
        top5_concentration_pct=_flt(expo.get("top5_concentration_pct")),
        herfindahl_index=_flt(expo.get("hhi")),
        effective_positions=_flt(expo.get("effective_positions")),
        num_positions=int(expo.get("num_positions", 0)),
        event_cluster_worst_day_loss=_dec(expo.get("event_cluster_worst_day_loss")),
        category_concentration=concentration,
    )


def build_calibration(blob: dict | None) -> Calibration:
    cal = (blob or {}).get("calibration") or {}
    bins = [
        CalibrationBin(
            p_lower=_flt(b.get("p_lower")),
            p_upper=_flt(b.get("p_upper")),
            mean_pred=_flt(b.get("mean_pred")),
            empirical_freq=_flt(b.get("empirical_freq")),
            n=int(b.get("n", 0)),
            wilson_low=_flt(b.get("wilson_low")),
            wilson_high=_flt(b.get("wilson_high")),
        )
        for b in (cal.get("bins") or [])
    ]
    return Calibration(
        brier_score=_flt(cal.get("brier_score")),
        log_loss=_flt(cal.get("log_loss")),
        ece=_flt(cal.get("ece")),
        mean_edge=_flt(cal.get("mean_edge")),
        n_resolved=int(cal.get("n_resolved", 0)),
        bins=bins,
    )


# --- calendar --------------------------------------------------------------------


def build_calendar(
    year: int, daily_rows: list[dict], fills_ts: list[str]
) -> CalendarHeatmap:
    """Per-day realized PnL = day-over-day diff of cumulative realized; trades/day
    from fill timestamps. `daily_rows` span history up to year-end (ascending) so the
    first in-year cell diffs against the prior day's cumulative."""
    trades_by_day: dict[date, int] = {}
    for ts in fills_ts:
        d = _to_date(ts)
        trades_by_day[d] = trades_by_day.get(d, 0) + 1

    cells: list[CalendarCell] = []
    prev_cum = _ZERO
    for r in daily_rows:
        cum = _dec(r.get("realized_pnl"))
        per_day = cum - prev_cum
        prev_cum = cum
        day = _to_date(r["day"])
        if day.year != year:
            continue
        cells.append(
            CalendarCell(
                day=day,
                realized_pnl=per_day,
                trades=trades_by_day.get(day, 0),
                return_pct=_opt_flt(r.get("daily_return")),
            )
        )
    total = sum((c.realized_pnl for c in cells), _ZERO)
    best = max(cells, key=lambda c: c.realized_pnl, default=None)
    worst = min(cells, key=lambda c: c.realized_pnl, default=None)
    return CalendarHeatmap(
        year=year, total_pnl=total, best_day=best, worst_day=worst, cells=cells
    )


# --- sync ------------------------------------------------------------------------


def build_sync_run(row: dict) -> SyncRun:
    return SyncRun(
        id=row["id"],
        kind=row["kind"],
        status=row["status"],
        started_at=row["started_at"],
        finished_at=row.get("finished_at"),
        counts=row.get("counts") or {},
        error=row.get("error"),
    )

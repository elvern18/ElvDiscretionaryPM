"""Daily equity series, marking, and the ONE canonical return (spec §4.6/§4.7/§4.9).

Marking forward-fills the last observed price, overrides to the 0/1 resolution
payout after close, and falls back to avg-cost (then last-trade) when a held token
has no print — surfacing `marking_fallback` so Vol/VaR can flag the resolution-day
spike. Returns are the daily Modified-Dietz flow-adjusted ARITHMETIC `r_d`; the only
series chained into cum_return and consumed by every risk statistic.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from elvpm_backend.recon.events import Resolution
from elvpm_backend.recon.ledger import State
from elvpm_backend.recon.numerics import (
    DUST_USD,
    ONE,
    ZERO,
    q_return,
    q_usd,
    to_decimal,
)

PriceSeries = dict[str, list[tuple[datetime, Decimal]]]
_SECONDS_PER_DAY = Decimal(86400)
_HALF = Decimal("0.5")


@dataclass(slots=True)
class EquityPoint:
    day: date
    end: datetime
    equity: Decimal
    cash: Decimal
    positions_value: Decimal
    realized_cum: Decimal
    income_cum: Decimal
    unrealized: Decimal
    flows_cum: Decimal
    active_exposure: bool
    marking_fallback: bool = False
    daily_return: Decimal | None = None
    cum_return: Decimal = ZERO
    drawdown: Decimal = ZERO
    deposits: Decimal = ZERO
    withdrawals: Decimal = ZERO
    net_flow: Decimal = ZERO


def day_grid(first: datetime, last: datetime):
    """Yield (date, start, end-inclusive) UTC buckets from first..last day."""
    cursor = first.astimezone(UTC).date()
    final = last.astimezone(UTC).date()
    while cursor <= final:
        start = datetime(cursor.year, cursor.month, cursor.day, tzinfo=UTC)
        end = start + timedelta(days=1) - timedelta(microseconds=1)
        yield cursor, start, end
        cursor += timedelta(days=1)


def _forward_fill(series: list[tuple[datetime, Decimal]] | None, t: datetime):
    """Last observed price with ts <= t (forward-fill); None if no earlier print."""
    if not series:
        return None
    idx = bisect.bisect_right([ts for ts, _ in series], t)
    return series[idx - 1][1] if idx > 0 else None


def mark(
    token: str,
    t: datetime,
    *,
    state: State,
    resolutions: dict[str, Resolution],
    price_series: PriceSeries,
) -> tuple[Decimal, bool]:
    """Return (mark_price, used_fallback). Resolution payout overrides after close."""
    condition = state.token_condition.get(token)
    resolution = resolutions.get(condition) if condition else None
    if resolution is not None and t >= resolution.ts:
        return to_decimal(resolution.payout.get(token, ZERO)), False
    price = _forward_fill(price_series.get(token), t)
    if price is not None:
        return price, False
    avg = state.avg_cost(token)
    if avg is not None:
        return avg, True
    last_trade = state.last_trade_price.get(token)
    if last_trade is not None:
        return last_trade, True
    return ZERO, True


def flow_day_map(flows) -> dict[date, tuple[Decimal, Decimal, Decimal, Decimal]]:
    """Per-day (F_d, weight w, deposits, withdrawals) from external flow events.

    w = Σ|f|·(86400−s)/86400 / Σ|f| (Modified-Dietz flow-magnitude weight, §4.9);
    falls back to 0.5 when no signed flows are present that day.
    """
    acc: dict[date, list[Decimal]] = {}
    for flow in flows:
        amount = to_decimal(flow.amount)
        day = flow.ts.astimezone(UTC).date()
        midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
        seconds = Decimal(int((flow.ts.astimezone(UTC) - midnight).total_seconds()))
        weight = (_SECONDS_PER_DAY - seconds) / _SECONDS_PER_DAY
        bucket = acc.setdefault(day, [ZERO, ZERO, ZERO, ZERO, ZERO])
        bucket[0] += amount  # F_d
        bucket[1] += abs(amount) * weight  # Σ|f|·w_k
        bucket[2] += abs(amount)  # Σ|f|
        if amount >= ZERO:
            bucket[3] += amount  # deposits
        else:
            bucket[4] += -amount  # withdrawals (magnitude)
    out: dict[date, tuple[Decimal, Decimal, Decimal, Decimal]] = {}
    for day, (f_d, weighted, abs_sum, deposits, withdrawals) in acc.items():
        w = (weighted / abs_sum) if abs_sum > ZERO else _HALF
        out[day] = (f_d, w, deposits, withdrawals)
    return out


def modified_dietz(
    equity_prev: Decimal, equity_cur: Decimal, flow: Decimal, weight: Decimal
) -> Decimal | None:
    """Daily Modified-Dietz arithmetic return; NULL when denominator ≤ DUST (§4.9)."""
    denom = equity_prev + weight * flow
    if denom <= DUST_USD:
        return None
    return (equity_cur - equity_prev - flow) / denom


def compute_returns(points: list[EquityPoint], flows) -> None:
    """Fill daily_return / cum_return / drawdown / flow columns on each point.

    cum_return chains (1+r_d) over DEFINED days only and carries forward on NULL
    days; drawdown is the underwater curve on the flow-adjusted equity index (§5.3).
    """
    by_day = flow_day_map(flows)
    equity_prev = ZERO
    cum_factor = ONE
    peak_factor = ONE
    for point in points:
        f_d, weight, deposits, withdrawals = by_day.get(point.day, (ZERO, _HALF, ZERO, ZERO))
        point.deposits, point.withdrawals, point.net_flow = deposits, withdrawals, f_d
        r_d = modified_dietz(equity_prev, point.equity, f_d, weight)
        point.daily_return = r_d
        if r_d is not None:
            cum_factor *= ONE + r_d
        point.cum_return = cum_factor - ONE
        peak_factor = max(peak_factor, cum_factor)
        point.drawdown = (cum_factor / peak_factor) - ONE
        equity_prev = point.equity


def to_daily_equity_rows(points: list[EquityPoint]) -> list[dict]:
    """Quantize at the persistence boundary -> daily_equity row dicts (§6 schema)."""
    rows: list[dict] = []
    for point in points:
        rows.append(
            {
                "day": point.day.isoformat(),
                "equity": q_usd(point.equity),
                "cash": q_usd(point.cash),
                "positions_value": q_usd(point.positions_value),
                "deposits": q_usd(point.deposits),
                "withdrawals": q_usd(point.withdrawals),
                "net_flow": q_usd(point.net_flow),
                "realized_pnl": q_usd(point.realized_cum),
                "unrealized_pnl": q_usd(point.unrealized),
                "incentive_income": q_usd(point.income_cum),
                "daily_return": q_return(point.daily_return),
                "cum_return": q_return(point.cum_return),
                "drawdown": q_return(point.drawdown),
                "is_active_exposure": point.active_exposure,
            }
        )
    return rows

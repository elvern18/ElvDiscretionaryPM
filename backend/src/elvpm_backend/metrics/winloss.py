"""Win/loss round-trip metrics (spec §5.4). Unit = closed lifecycle (Trip).

$ amounts stay exact `Decimal`; rates/ratios are float. Co-display rule (§5.4):
win rate is never reported without payoff/expectancy. Hold time is split SELL vs
REDEEM by lifecycle disposition. R = PnL/entry_cost.
"""

from __future__ import annotations

from decimal import Decimal
from statistics import median

from elvpm_backend.metrics.base import Trip, sample_std
from elvpm_backend.recon.numerics import ZERO

_REDEEM_DISPOSITIONS = frozenset({"REDEEMED", "WORTHLESS"})


def _streaks(ordered_wins: list[bool]) -> dict:
    """Max consecutive win / loss streaks + the current running streak (signed)."""
    max_win = max_loss = cur = 0
    cur_is_win: bool | None = None
    for is_win in ordered_wins:
        if is_win == cur_is_win:
            cur += 1
        else:
            cur, cur_is_win = 1, is_win
        if is_win:
            max_win = max(max_win, cur)
        else:
            max_loss = max(max_loss, cur)
    current = cur if cur_is_win else -cur
    return {"max_win_streak": max_win, "max_loss_streak": max_loss, "current_streak": current}


def _hold_times(trips: list[Trip]) -> dict:
    secs = [t.holding_secs for t in trips if t.holding_secs is not None]
    sell = [t.holding_secs for t in trips
            if t.holding_secs is not None and t.disposition not in _REDEEM_DISPOSITIONS]
    redeem = [t.holding_secs for t in trips
              if t.holding_secs is not None and t.disposition in _REDEEM_DISPOSITIONS]
    return {
        "median_secs": int(median(secs)) if secs else None,
        "median_sell_secs": int(median(sell)) if sell else None,
        "median_redeem_secs": int(median(redeem)) if redeem else None,
    }


def compute_winloss(trips: list[Trip]) -> dict:
    """Build the §5.4 win/loss block from closed round-trips."""
    if not trips:
        return {"closed_trips": 0, "win_rate": None}
    wins = [t for t in trips if t.realized_pnl > ZERO]
    losses = [t for t in trips if t.realized_pnl < ZERO]
    n = len(trips)
    win_rate = len(wins) / n
    gross_win = sum((t.realized_pnl for t in wins), ZERO)
    gross_loss = sum((-t.realized_pnl for t in losses), ZERO)
    avg_win = (gross_win / Decimal(len(wins))) if wins else ZERO
    avg_loss = (gross_loss / Decimal(len(losses))) if losses else ZERO
    payoff = float(avg_win / avg_loss) if avg_loss > ZERO else None
    profit_factor = float(gross_win / gross_loss) if gross_loss > ZERO else None
    loss_rate = len(losses) / n
    expectancy = Decimal(str(win_rate)) * avg_win - Decimal(str(loss_rate)) * avg_loss
    pnls = [float(t.realized_pnl) for t in trips]
    std = sample_std(pnls)
    se = (std / n**0.5) if std is not None else None
    mean_pnl = sum(pnls) / n
    t_stat = (mean_pnl / se) if se else None
    r_multiples = [float(t.realized_pnl / t.cost_basis) for t in trips if t.cost_basis > ZERO]
    ordered = sorted(trips, key=lambda t: (t.closed_at is None, t.closed_at))
    return {
        "closed_trips": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": win_rate,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "payoff": payoff,
        "profit_factor": profit_factor,
        "expectancy": expectancy,
        "expectancy_r": (sum(r_multiples) / len(r_multiples)) if r_multiples else None,
        "largest_win": max((t.realized_pnl for t in trips), default=ZERO),
        "largest_loss": min((t.realized_pnl for t in trips), default=ZERO),
        "expectancy_se": se,
        "expectancy_t_stat": t_stat,
        "streaks": _streaks([t.realized_pnl > ZERO for t in ordered]),
        "hold_time": _hold_times(trips),
        "profitable_threshold": (1.0 / (1.0 + payoff)) if payoff else None,
    }

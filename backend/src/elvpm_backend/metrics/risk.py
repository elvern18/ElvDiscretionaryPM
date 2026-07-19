"""Risk-adjusted, drawdown, and tail-risk metrics (spec §5.2 / §5.3 / §5.6).

Vol/Sharpe/Sortino/Omega/VaR/CVaR run on the active-exposure universe `R*` and
annualize by the active-day factor `A* = 365·N_active/N_calendar`. The Sharpe
headline is the Lo (2002) autocorrelation-corrected ratio at integer lag q=round(A*).
Drawdown + Ulcer run on the FULL-calendar flow-adjusted equity index (a drawdown can
deepen on idle days, so MaxDD is NOT universe-conditioned). VaR/CVaR are per
active-exposure-day quantiles (NOT √A*-annualized); historical is the headline and
Cornish-Fisher is the parametric companion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from elvpm_backend.metrics.base import (
    autocorrelation,
    excess_kurtosis,
    quantile,
    sample_std,
    skewness,
    z_quantile,
)
from elvpm_backend.recon.equity import EquityPoint
from elvpm_backend.recon.numerics import ONE, ZERO

_EWMA_LAMBDA = 0.94


def annualization_factor(n_active: int, n_calendar: int) -> float:
    """A* = 365·N_active/N_calendar (active-exposure days per year)."""
    if n_calendar <= 0:
        return 0.0
    return 365.0 * n_active / n_calendar


# --- volatility ------------------------------------------------------------------


def ewma_vol(returns: list[float], lam: float = _EWMA_LAMBDA) -> float | None:
    """RiskMetrics EWMA volatility (λ=0.94) over R* (most-recent return last).

    RiskMetrics models a ZERO-mean return process: the recursion folds in raw squared
    returns σ²_t = λ·σ²_{t−1} + (1−λ)·r²_{t−1} (NOT deviations from the sample mean).
    Seeded with the oldest squared return and rolled forward to the most recent.
    """
    if len(returns) < 2:
        return None
    var = returns[0] ** 2
    for r in returns[1:]:
        var = lam * var + (1.0 - lam) * r**2
    return var**0.5


def volatility(returns: list[float], a_star: float) -> dict:
    sigma = sample_std(returns)
    return {
        "sigma": sigma,
        "sigma_ann": (sigma * a_star**0.5) if sigma is not None else None,
        "ewma_sigma": ewma_vol(returns),
    }


# --- Sharpe (naive / Lo / geometric) ---------------------------------------------


def _lo_denominator(returns: list[float], q: int) -> float | None:
    """√(q + 2·Σ_{k=1}^{q−1}(q−k)ρ_k) — the Lo (2002) autocorrelation scaling."""
    inner = float(q)
    for k in range(1, q):
        rho = autocorrelation(returns, k)
        if rho is None:
            continue
        inner += 2.0 * (q - k) * rho
    return inner**0.5 if inner > 0 else None


def _geometric_mean(returns: list[float]) -> float:
    factor = 1.0
    for r in returns:
        factor *= 1.0 + r
    return factor ** (1.0 / len(returns)) - 1.0


def sharpe(returns: list[float], a_star: float, rf: float = 0.0) -> dict:
    """Naive √A* Sharpe + Lo autocorr-corrected headline + geometric (rf=0)."""
    sigma = sample_std(returns)
    if sigma is None or sigma == 0:
        return {"naive": None, "lo": None, "geometric": None, "sr_period": None}
    mu = sum(returns) / len(returns)
    sr_period = (mu - rf) / sigma
    naive = sr_period * a_star**0.5
    q = max(1, round(a_star))
    lo_denom = _lo_denominator(returns, q)
    lo = (sr_period * q / lo_denom) if lo_denom else naive
    geo = (_geometric_mean(returns) - rf) / sigma * a_star**0.5
    return {"naive": naive, "lo": lo, "geometric": geo, "sr_period": sr_period}


# --- Sortino / Omega -------------------------------------------------------------


def sortino(returns: list[float], a_star: float, mar: float = 0.0) -> float | None:
    """(mean−MAR)/DD · √A*, DD = √mean(min(r−MAR,0)²) over R* (MAR=0)."""
    if len(returns) < 2:
        return None
    mu = sum(returns) / len(returns)
    downside = sum(min(r - mar, 0.0) ** 2 for r in returns) / len(returns)
    dd = downside**0.5
    if dd == 0:
        return None
    return (mu - mar) / dd * a_star**0.5


def omega(returns: list[float], tau: float = 0.0) -> float | None:
    """Ω(τ=0) = Σ max(r−τ,0) / Σ max(τ−r,0) over R* (gain/loss integral ratio)."""
    if not returns:
        return None
    gains = sum(max(r - tau, 0.0) for r in returns)
    losses = sum(max(tau - r, 0.0) for r in returns)
    if losses == 0:
        return None  # no downside in-universe → undefined (caller shows ∞/grey)
    return gains / losses


# --- drawdown / Ulcer (FULL-calendar flow-adjusted equity index) -----------------


@dataclass(slots=True)
class DrawdownEpisode:
    start: int
    trough: int
    recovery: int | None
    depth: float
    duration_days: int | None


@dataclass(slots=True)
class DrawdownStats:
    max_drawdown: float
    current_drawdown: float
    ulcer_index: float
    longest_duration_days: int | None
    current_underwater_days: int
    underwater: list[float] = field(default_factory=list)
    episodes: list[DrawdownEpisode] = field(default_factory=list)


def underwater_curve(points: list[EquityPoint]) -> list[float]:
    """u_t = E*_t/peak_t − 1 on the flow-adjusted equity index chained from r_d."""
    factor = ONE
    peak = ONE
    out: list[float] = []
    for p in points:
        if p.daily_return is not None:
            factor *= ONE + p.daily_return
        peak = max(peak, factor)
        out.append(float(factor / peak - ONE))
    return out


def _episodes(u: list[float]) -> list[DrawdownEpisode]:
    episodes: list[DrawdownEpisode] = []
    start = trough = None
    for i, val in enumerate(u):
        if val < 0:
            if start is None:
                start = i
                trough = i
            elif u[i] < u[trough]:
                trough = i
        elif start is not None:
            episodes.append(DrawdownEpisode(start, trough, i, u[trough], i - start))
            start = trough = None
    if start is not None:
        episodes.append(DrawdownEpisode(start, trough, None, u[trough], None))
    return episodes


def drawdown_stats(points: list[EquityPoint]) -> DrawdownStats:
    u = underwater_curve(points)
    if not u:
        return DrawdownStats(0.0, 0.0, 0.0, None, 0)
    max_dd = min(u)
    current_dd = u[-1]
    ulcer = (sum(x * x for x in u) / len(u)) ** 0.5
    episodes = _episodes(u)
    durations = [e.duration_days for e in episodes if e.duration_days is not None]
    longest = max(durations) if durations else None
    current_uw = 0
    for val in reversed(u):
        if val < 0:
            current_uw += 1
        else:
            break
    return DrawdownStats(max_dd, current_dd, ulcer, longest, current_uw, u, episodes)


def calmar(ann_return: float | None, max_drawdown: float) -> float | None:
    if ann_return is None or max_drawdown >= 0:
        return None
    return ann_return / abs(max_drawdown)


def martin(ann_return: float | None, ulcer_index: float) -> float | None:
    if ann_return is None or ulcer_index <= 0:
        return None
    return ann_return / ulcer_index


# --- tail risk (per active-exposure-day; NOT annualized) -------------------------


def historical_var_cvar(returns: list[float], alpha: float) -> tuple[float | None, float | None]:
    """(VaR_α, CVaR_α) as positive loss fractions: VaR=−Q_{1−α}, CVaR=−mean(r≤Q_{1−α})."""
    if len(returns) < 2:
        return None, None
    q = quantile(returns, 1.0 - alpha)
    if q is None:
        return None, None
    var = -q
    tail = [r for r in returns if r <= q]
    cvar = -(sum(tail) / len(tail)) if tail else var
    return var, cvar


def cornish_fisher_var(returns: list[float], alpha: float) -> float | None:
    """Modified VaR: −(μ + σ·z_CF), z_CF expanded with skew/excess-kurtosis over R*."""
    sigma = sample_std(returns)
    if sigma is None or sigma == 0:
        return None
    mu = sum(returns) / len(returns)
    s = skewness(returns) or 0.0
    k = excess_kurtosis(returns) or 0.0
    z = z_quantile(1.0 - alpha)
    z_cf = (
        z
        + (z**2 - 1.0) / 6.0 * s
        + (z**3 - 3.0 * z) / 24.0 * k
        - (2.0 * z**3 - 5.0 * z) / 36.0 * s**2
    )
    return -(mu + sigma * z_cf)


def event_cluster_worst_day_loss(by_resolution_date: dict) -> Decimal:
    """Worst single-day resolution exposure = max $ resolving on one maturity day (§5.6)."""
    if not by_resolution_date:
        return ZERO
    return max(by_resolution_date.values())


def compute_risk(
    returns: list[float],
    points: list[EquityPoint],
    *,
    n_active: int,
    n_calendar: int,
    ann_return: float | None,
    equity: Decimal,
    marking_fallback_days: int,
) -> dict:
    """Compose the full §5.2/§5.3/§5.6 risk block on `R*` + full-calendar drawdown."""
    a_star = annualization_factor(n_active, n_calendar)
    dd = drawdown_stats(points)
    var95, cvar95 = historical_var_cvar(returns, 0.95)
    var99, cvar99 = historical_var_cvar(returns, 0.99)
    return {
        "risk_universe_n": len(returns),
        "n_active": n_active,
        "n_calendar": n_calendar,
        "annualization_factor": a_star,
        "marking_fallback_days": marking_fallback_days,
        "volatility": volatility(returns, a_star),
        "sharpe": sharpe(returns, a_star),
        "sortino": sortino(returns, a_star),
        "omega": omega(returns),
        "drawdown": {
            "max_drawdown_pct": dd.max_drawdown,
            "current_drawdown_pct": dd.current_drawdown,
            "ulcer_index": dd.ulcer_index,
            "longest_duration_days": dd.longest_duration_days,
            "current_underwater_days": dd.current_underwater_days,
        },
        "calmar": calmar(ann_return, dd.max_drawdown),
        "martin": martin(ann_return, dd.ulcer_index),
        "var": {
            "historical": {"var_95": var95, "var_99": var99, "cvar_95": cvar95, "cvar_99": cvar99},
            "cornish_fisher": {
                "var_95": cornish_fisher_var(returns, 0.95),
                "var_99": cornish_fisher_var(returns, 0.99),
            },
            "var_95_usd": (Decimal(str(var95)) * equity) if var95 is not None else None,
            "var_99_usd": (Decimal(str(var99)) * equity) if var99 is not None else None,
            "cvar_95_usd": (Decimal(str(cvar95)) * equity) if cvar95 is not None else None,
            "cvar_99_usd": (Decimal(str(cvar99)) * equity) if cvar99 is not None else None,
        },
    }

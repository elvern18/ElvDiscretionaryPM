"""Sizing / edge metrics (spec §5.7).

Kelly is PRESCRIPTIVE: fair value `q` is not in the API, so `f*` is computed from a
supplied conviction `q`. Bet-size distribution describes opening notional in $ and as
a fraction of NAV-at-entry; CV = stdev/mean (dispersion of bet sizing).
"""

from __future__ import annotations

from decimal import Decimal

from elvpm_backend.metrics.base import sample_std
from elvpm_backend.recon.numerics import ONE, ZERO


def kelly_fraction(p: Decimal, q: Decimal) -> Decimal | None:
    """Full-Kelly stake. YES (q>p): (q−p)/(1−p). NO (q<p): (p−q)/p. None at edges."""
    if q > p:
        denom = ONE - p
        return (q - p) / denom if denom > ZERO else None
    if q < p:
        return (p - q) / p if p > ZERO else None
    return ZERO  # no edge


def bet_size_distribution(
    notionals: list[Decimal], nav_at_entry: list[Decimal] | None = None
) -> dict:
    """Opening-notional distribution: mean/median/CV in $ and as % of NAV-at-entry."""
    if not notionals:
        return {"count": 0, "mean_notional": ZERO, "cv": None}
    n = len(notionals)
    mean_notional = sum(notionals, ZERO) / Decimal(n)
    as_float = [float(x) for x in notionals]
    std = sample_std(as_float)
    cv = (std / float(mean_notional)) if (std is not None and mean_notional > ZERO) else None
    ordered = sorted(notionals)
    median_notional = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    pct_nav = None
    if nav_at_entry and len(nav_at_entry) == n:
        ratios = [float(no / nav) for no, nav in zip(notionals, nav_at_entry, strict=True)
                  if nav > ZERO]
        pct_nav = (sum(ratios) / len(ratios)) if ratios else None
    return {
        "count": n,
        "mean_notional": mean_notional,
        "median_notional": median_notional,
        "max_notional": max(notionals),
        "min_notional": min(notionals),
        "cv": cv,
        "mean_pct_nav": pct_nav,
    }

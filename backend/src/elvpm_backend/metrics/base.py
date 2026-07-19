"""Shared numerics, input dataclasses, and JSON-shaping for the metrics catalog (§5).

Policy (mirrors recon §4.1): MONEY stays exact `Decimal` end-to-end and is rendered
as a plain decimal string only at the JSON boundary (`money`). STATISTICAL ratios
(Vol, Sharpe, VaR quantiles, autocorrelation, skew/kurtosis) are inherently float
and computed with stdlib/numpy. `statistics.NormalDist` supplies the inverse-normal
(no scipy dependency) used by Cornish-Fisher VaR and Wilson calibration CIs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from statistics import NormalDist
from typing import Any

from elvpm_backend.recon.numerics import ZERO, q_usd

_NORM = NormalDist()


# --- input dataclasses (decoupled from recon objects; hand-buildable in tests) ---


@dataclass(slots=True)
class Trip:
    """A closed round-trip lifecycle — the win/loss unit for §5.4."""

    realized_pnl: Decimal
    cost_basis: Decimal
    holding_secs: int | None = None
    disposition: str = "SOLD"  # SOLD | REDEEMED | WORTHLESS | MERGED
    closed_at: datetime | None = None


@dataclass(slots=True)
class Forecast:
    """A held-to-resolution prediction for §5.8 (p = entry price, y ∈ {0,1})."""

    p: Decimal
    y: int


@dataclass(slots=True)
class ExposureLeg:
    """One open position for §5.5 exposure/concentration."""

    value: Decimal  # current_value (gross, $)
    signed_value: Decimal  # YES-equivalent signed value (net, $)
    group: str  # condition/event id (HHI weighting unit)
    category: str  # gamma tag / event bucket
    resolution_date: date | None = None


# --- inverse-normal --------------------------------------------------------------


def z_quantile(p: float) -> float:
    """Standard-normal inverse CDF Φ⁻¹(p) (stdlib; no scipy)."""
    return _NORM.inv_cdf(p)


# --- float moments (statistical, not money) --------------------------------------


def to_float(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)


def mean(xs: list[float]) -> float | None:
    return (sum(xs) / len(xs)) if xs else None


def sample_std(xs: list[float]) -> float | None:
    """Sample standard deviation (ddof=1); None for n<2 or zero spread guard caller."""
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    return var**0.5


def _pop_variance(xs: list[float], m: float) -> float:
    return sum((x - m) ** 2 for x in xs) / len(xs)


def skewness(xs: list[float]) -> float | None:
    """Population (Fisher-Pearson) skewness; None for n<3 or zero variance."""
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    var = _pop_variance(xs, m)
    if var <= 0:
        return None
    m3 = sum((x - m) ** 3 for x in xs) / n
    return m3 / var**1.5


def excess_kurtosis(xs: list[float]) -> float | None:
    """Population excess kurtosis (normal → 0); None for n<4 or zero variance."""
    n = len(xs)
    if n < 4:
        return None
    m = sum(xs) / n
    var = _pop_variance(xs, m)
    if var <= 0:
        return None
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m4 / var**2 - 3.0


def autocorrelation(xs: list[float], lag: int) -> float | None:
    """Biased lag-k autocorrelation ρ_k (divisor = total SS); None if undefined."""
    n = len(xs)
    if lag <= 0 or lag >= n:
        return None
    m = sum(xs) / n
    denom = sum((x - m) ** 2 for x in xs)
    if denom <= 0:
        return None
    num = sum((xs[t] - m) * (xs[t - lag] - m) for t in range(lag, n))
    return num / denom


def quantile(xs: list[float], q: float) -> float | None:
    """Empirical quantile with linear interpolation between order statistics."""
    if not xs:
        return None
    ordered = sorted(xs)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    pos = q * (n - 1)
    lo = int(pos)
    frac = pos - lo
    if lo + 1 >= n:
        return ordered[-1]
    return ordered[lo] + frac * (ordered[lo + 1] - ordered[lo])


# --- JSON shaping ----------------------------------------------------------------


def money(value: Decimal | None) -> str | None:
    """Render a money Decimal as a plain 6dp string (JSON boundary, §4.1)."""
    return q_usd(value) if value is not None else None


def jsonable(obj: Any) -> Any:
    """Recursively coerce a metrics blob into JSON-safe primitives.

    Decimal → plain 6dp string (money); float/int/bool/str/None pass through;
    datetime/date → isoformat. Never emits exponent notation or float-money.
    """
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, Decimal):
        return money(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return obj


def safe_div(num: Decimal, den: Decimal) -> Decimal | None:
    """Decimal ratio with a zero-denominator guard."""
    return (num / den) if den != ZERO else None

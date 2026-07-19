"""Return metrics: TWR, XIRR, cumulative/annualized (spec §5.1 / §4.9).

TWR chains the ONE canonical daily Modified-Dietz return `r_d` (Decimal, exact) over
defined days. XIRR solves the dollar-weighted IRR by Newton with a bisection fallback
(float root-find — inherently numeric). Annualized return feeds Calmar/Martin (§5.2/5.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from elvpm_backend.recon.equity import EquityPoint
from elvpm_backend.recon.numerics import ONE, ZERO

_NEWTON_SEED = 0.1
_NEWTON_ITERS = 100
_NEWTON_TOL = 1e-9
_R_LOW = -0.9999
_R_HIGH = 10.0


@dataclass(slots=True)
class CashFlow:
    """An external dollar flow for XIRR (deposits −, withdrawals +, terminal equity +)."""

    when: date
    amount: float


def twr(points: list[EquityPoint]) -> Decimal:
    """Time-weighted return = ∏(1+r_d) − 1 over days with a defined r_d (exact Decimal)."""
    factor = ONE
    for p in points:
        if p.daily_return is not None:
            factor *= ONE + p.daily_return
    return factor - ONE


def cum_return_series(points: list[EquityPoint]) -> list[tuple[date, Decimal]]:
    """Per-day chained cumulative return (carries forward on NULL-r_d days)."""
    out: list[tuple[date, Decimal]] = []
    factor = ONE
    for p in points:
        if p.daily_return is not None:
            factor *= ONE + p.daily_return
        out.append((p.day, factor - ONE))
    return out


def annualized_return(total_twr: Decimal, n_calendar_days: int) -> float | None:
    """Geometric annualization of the window TWR over its calendar span (float)."""
    if n_calendar_days < 1:
        return None
    base = 1.0 + float(total_twr)
    if base <= 0:
        return -1.0
    return base ** (365.0 / n_calendar_days) - 1.0


def build_cashflows(points: list[EquityPoint]) -> list[CashFlow]:
    """Daily net external flows + terminal equity → XIRR cash-flow vector (§4.9 signs)."""
    flows: list[CashFlow] = []
    for p in points:
        f = p.net_flow  # +deposit / −withdrawal (external only)
        if f != ZERO:
            flows.append(CashFlow(p.day, -float(f)))  # deposit out-of-pocket = negative
    if points:
        last = points[-1]
        flows.append(CashFlow(last.day, float(last.equity)))  # liquidate at terminal equity
    return flows


def _xnpv(rate: float, flows: list[CashFlow], t0: date) -> float:
    return sum(cf.amount / (1.0 + rate) ** ((cf.when - t0).days / 365.0) for cf in flows)


def _xnpv_deriv(rate: float, flows: list[CashFlow], t0: date) -> float:
    total = 0.0
    for cf in flows:
        years = (cf.when - t0).days / 365.0
        if years == 0:
            continue
        total += -years * cf.amount / (1.0 + rate) ** (years + 1.0)
    return total


def xirr(flows: list[CashFlow]) -> float | None:
    """Dollar-weighted IRR; Newton seeded at 0.1, bisection fallback on R∈[−0.9999,10]."""
    flows = [cf for cf in flows if cf.amount != 0.0]
    if len(flows) < 2:
        return None
    signs = {cf.amount > 0 for cf in flows}
    if len(signs) < 2:  # need both an inflow and an outflow to bracket a root
        return None
    t0 = min(cf.when for cf in flows)
    rate = _NEWTON_SEED
    for _ in range(_NEWTON_ITERS):
        value = _xnpv(rate, flows, t0)
        if abs(value) < _NEWTON_TOL:
            return rate
        deriv = _xnpv_deriv(rate, flows, t0)
        if deriv == 0:
            break
        step = value / deriv
        rate -= step
        if rate <= _R_LOW or rate >= _R_HIGH:
            break
        if abs(step) < _NEWTON_TOL:
            return rate
    return _bisect_xirr(flows, t0)


def _bisect_xirr(flows: list[CashFlow], t0: date) -> float | None:
    lo, hi = _R_LOW, _R_HIGH
    f_lo, f_hi = _xnpv(lo, flows, t0), _xnpv(hi, flows, t0)
    if f_lo == 0:
        return lo
    if f_hi == 0:
        return hi
    if (f_lo > 0) == (f_hi > 0):
        return None  # no sign change in bracket → no real root
    for _ in range(_NEWTON_ITERS):
        mid = (lo + hi) / 2.0
        f_mid = _xnpv(mid, flows, t0)
        if abs(f_mid) < _NEWTON_TOL:
            return mid
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi, f_hi = mid, f_mid
    return (lo + hi) / 2.0


def compute_returns_metrics(
    points: list[EquityPoint], n_calendar_days: int, as_of: datetime | None = None
) -> dict:
    """Compose the §5.1 return block (TWR / XIRR / annualized / cum series tail)."""
    total = twr(points)
    flows = build_cashflows(points)
    return {
        "twr_pct": total,
        "xirr_pct": xirr(flows),
        "annualized_return": annualized_return(total, n_calendar_days),
        "cum_return_pct": (points[-1].cum_return if points else ZERO),
    }

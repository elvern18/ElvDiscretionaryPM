"""PnL, income, ROI, and net-deposit metrics (spec §5.1).

All quantities are exact `Decimal`. Realized excludes incentive income (kept
separate per the verified taxonomy §4.3). ROI uses *average capital at risk* as the
denominator (deployed capital over active days) so idle cash does not deflate it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from elvpm_backend.metrics.base import safe_div
from elvpm_backend.recon.equity import EquityPoint
from elvpm_backend.recon.numerics import DUST_USD, ZERO


@dataclass(slots=True)
class PnLSummary:
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    total_pnl: Decimal
    income: Decimal
    net_deposits: Decimal
    equity: Decimal
    cash: Decimal
    positions_value: Decimal
    avg_capital_at_risk: Decimal | None
    roi: Decimal | None  # total_pnl / avg capital at risk
    total_return_pct: Decimal | None  # total_pnl / net_deposits (simple ROIC)

    def as_dict(self) -> dict:
        return {
            "realized_pnl": self.realized_pnl,
            "unrealized_pnl": self.unrealized_pnl,
            "total_pnl": self.total_pnl,
            "income": self.income,
            "net_deposits": self.net_deposits,
            "equity": self.equity,
            "cash": self.cash,
            "positions_value": self.positions_value,
            "avg_capital_at_risk": self.avg_capital_at_risk,
            "roi_pct": self.roi,
            "total_return_pct": self.total_return_pct,
        }


def avg_capital_at_risk(points: list[EquityPoint]) -> Decimal | None:
    """Mean deployed (positions) value over active-exposure days; None if never deployed."""
    deployed = [p.positions_value for p in points if p.active_exposure and p.positions_value > ZERO]
    if not deployed:
        return None
    return sum(deployed, ZERO) / Decimal(len(deployed))


def compute_pnl(points: list[EquityPoint]) -> PnLSummary:
    """Build the §5.1 PnL summary from the equity-point series (last point = as-of)."""
    if not points:
        return PnLSummary(ZERO, ZERO, ZERO, ZERO, ZERO, ZERO, ZERO, ZERO, None, None, None)
    last = points[-1]
    # Headline PnL is cumulative as of the window's last day (current totals), not a
    # window-delta; the window conditions the RETURN/RISK series, not the PnL stock.
    realized = last.realized_cum
    income = last.income_cum
    unrealized = last.unrealized
    total = realized + unrealized
    net_deposits = last.flows_cum
    acar = avg_capital_at_risk(points)
    roi = safe_div(total, acar) if acar else None
    total_return = total / net_deposits if abs(net_deposits) > DUST_USD else None
    return PnLSummary(
        realized_pnl=realized,
        unrealized_pnl=unrealized,
        total_pnl=total,
        income=income,
        net_deposits=net_deposits,
        equity=last.equity,
        cash=last.cash,
        positions_value=last.positions_value,
        avg_capital_at_risk=acar,
        roi=roi,
        total_return_pct=total_return,
    )

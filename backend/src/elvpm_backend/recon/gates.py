"""Reconciliation gates R1–R6 (spec §4.10).

Each gate compares the reconstructed state against an independent oracle
(/positions, /value, raw chain balance) or, for R6, asserts the internal
value-conservation identity at every equity point. A gate whose oracle is absent
is reported as skipped (passed=None). Breaches are returned for
sync_runs.counts.recon_breaches (token/day + gate id; never secrets).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from elvpm_backend.recon.equity import EquityPoint
from elvpm_backend.recon.ledger import State
from elvpm_backend.recon.numerics import DUST_SHARES, DUST_USD, ZERO, to_decimal

# §4.10 tolerances.
TOL_R1 = DUST_SHARES
TOL_R2 = Decimal("0.005")
TOL_R3 = Decimal("0.50")
TOL_R4 = Decimal("0.05")
TOL_R5 = Decimal("0.01")
TOL_R6 = DUST_USD


@dataclass(slots=True)
class PositionOracle:
    """Per-token /positions snapshot used by R1/R2/R3."""

    size: Decimal
    avg_price: Decimal | None = None
    realized_pnl: Decimal = ZERO


@dataclass(slots=True)
class GateResult:
    gate: str
    passed: bool | None  # None = skipped (no oracle)
    tolerance: Decimal
    drift: Decimal | None = None
    detail: str = ""
    breaches: list[str] = field(default_factory=list)


def _result(gate, passed, tol, drift, detail="", breaches=None) -> GateResult:
    return GateResult(gate, passed, tol, drift, detail, breaches or [])


def gate_r1(state: State, positions: dict[str, PositionOracle] | None) -> GateResult:
    """Per-token inventory: state qty ≈ /positions.size (±DUST_SHARES)."""
    if positions is None:
        return _result("R1", None, TOL_R1, None, "no /positions oracle")
    tokens = set(positions) | {t for t, lot in state.pos.items() if lot.qty > ZERO}
    worst = ZERO
    breaches: list[str] = []
    for token in tokens:
        held = state.pos[token].qty if token in state.pos else ZERO
        expected = positions[token].size if token in positions else ZERO
        drift = abs(held - expected)
        worst = max(worst, drift)
        if drift > TOL_R1:
            breaches.append(f"{token}:{drift}")
    return _result("R1", not breaches, TOL_R1, worst, "inventory", breaches)


def gate_r2(state: State, positions: dict[str, PositionOracle] | None) -> GateResult:
    """Per-token cost method: WAC avg_cost ≈ /positions.avgPrice (±$0.005)."""
    if positions is None:
        return _result("R2", None, TOL_R2, None, "no /positions oracle")
    worst = ZERO
    breaches: list[str] = []
    for token, oracle in positions.items():
        avg = state.avg_cost(token)
        if avg is None or oracle.avg_price is None:
            continue
        drift = abs(avg - oracle.avg_price)
        worst = max(worst, drift)
        if drift > TOL_R2:
            breaches.append(f"{token}:{drift}")
    return _result("R2", not breaches, TOL_R2, worst, "cost method", breaches)


def gate_r3(
    state: State,
    positions: dict[str, PositionOracle] | None,
    realized_pnl_total: Decimal | None,
) -> GateResult:
    """Lifetime trading realized: Σ realized_cum ≈ Σ /positions.realizedPnl (±$0.50)."""
    if realized_pnl_total is None and positions is None:
        return _result("R3", None, TOL_R3, None, "no realized oracle")
    if realized_pnl_total is None:
        realized_pnl_total = sum((p.realized_pnl for p in positions.values()), ZERO)
    drift = abs(state.realized_cum - realized_pnl_total)
    return _result("R3", drift <= TOL_R3, TOL_R3, drift, "trading realized")


def gate_r4(points: list[EquityPoint], value: Decimal | None) -> GateResult:
    """Marking: equity_now ≈ /value (±$0.05)."""
    if value is None:
        return _result("R4", None, TOL_R4, None, "no /value oracle")
    if not points:
        return _result("R4", None, TOL_R4, None, "no equity points")
    drift = abs(points[-1].equity - value)
    return _result("R4", drift <= TOL_R4, TOL_R4, drift, "marking")


def gate_r5(state: State, chain_balance: Decimal | None) -> GateResult:
    """Flows+fees: reconstructed cash ≈ on-chain USDC balance(FUNDER) (±$0.01)."""
    if chain_balance is None:
        return _result("R5", None, TOL_R5, None, "no chain-balance oracle")
    drift = abs(state.cash - chain_balance)
    return _result("R5", drift <= TOL_R5, TOL_R5, drift, "cash vs chain")


def gate_r6(points: list[EquityPoint]) -> GateResult:
    """Identity at every point: equity − flows_cum ≈ realized + income + unrealized."""
    worst = ZERO
    breaches: list[str] = []
    for point in points:
        lhs = point.equity - point.flows_cum
        rhs = point.realized_cum + point.income_cum + point.unrealized
        drift = abs(lhs - rhs)
        worst = max(worst, drift)
        if drift > TOL_R6:
            breaches.append(f"{point.day.isoformat()}:{drift}")
    return _result("R6", not breaches, TOL_R6, worst, "conservation identity", breaches)


def run_gates(
    state: State,
    points: list[EquityPoint],
    *,
    positions: dict[str, PositionOracle] | None = None,
    value: Decimal | None = None,
    chain_balance: Decimal | None = None,
    realized_pnl_total: Decimal | None = None,
) -> dict[str, GateResult]:
    """Run R1–R6; R6 always runs (self-check), oracle-less gates are skipped."""
    value = to_decimal(value) if value is not None else None
    chain_balance = to_decimal(chain_balance) if chain_balance is not None else None
    return {
        "R1": gate_r1(state, positions),
        "R2": gate_r2(state, positions),
        "R3": gate_r3(state, positions, realized_pnl_total),
        "R4": gate_r4(points, value),
        "R5": gate_r5(state, chain_balance),
        "R6": gate_r6(points),
    }

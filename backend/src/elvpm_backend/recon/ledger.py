"""Replay state model + WAC cost-basis primitives (spec §4.1/§4.3).

Money state is full-precision Decimal throughout; quantization happens only at the
persistence boundary. The per-event dispatch + conservation invariant live in
`replay.py`, which builds on these primitives. Realized PnL is always
`proceeds − (cost actually removed)`, so the §4.4 identity is exact in Decimal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from elvpm_backend.logging import get_logger
from elvpm_backend.recon.numerics import DUST_SHARES, ZERO

_log = get_logger(__name__)


class ReconError(RuntimeError):
    """A non-recoverable replay error (gated event hit, malformed input)."""


class ConservationError(ReconError):
    """The per-event value-conservation identity (§4.4) was violated."""


@dataclass(slots=True)
class Lot:
    qty: Decimal = ZERO
    cost: Decimal = ZERO


@dataclass(slots=True)
class RealizeResult:
    realized: Decimal
    cost_removed: Decimal
    dq: Decimal


@dataclass(slots=True)
class LedgerRow:
    """One per-token effect of an applied event (spec §4.5)."""

    ts: datetime
    tx: str
    event_type: str
    condition: str | None
    token: str | None
    outcome_index: int | None
    side: str | None
    dqty: Decimal
    qty_after: Decimal
    price: Decimal
    cash_delta: Decimal
    cost_delta: Decimal
    proceeds: Decimal
    fee: Decimal
    realized_delta: Decimal
    cost_basis_after: Decimal
    avg_cost_after: Decimal
    realized_cum: Decimal
    income_cum: Decimal
    flows_cum: Decimal
    disposition: str | None = None


@dataclass(slots=True)
class State:
    cash: Decimal = ZERO
    pos: dict[str, Lot] = field(default_factory=dict)
    realized_cum: Decimal = ZERO
    income_cum: Decimal = ZERO
    flows_cum: Decimal = ZERO
    token_condition: dict[str, str] = field(default_factory=dict)
    last_trade_price: dict[str, Decimal] = field(default_factory=dict)
    ledger: list[LedgerRow] = field(default_factory=list)

    def avg_cost(self, token: str) -> Decimal | None:
        lot = self.pos.get(token)
        if lot is None or lot.qty <= ZERO:
            return None
        return lot.cost / lot.qty

    def total_cost(self) -> Decimal:
        return sum((lot.cost for lot in self.pos.values()), ZERO)


# --- primitive handlers ------------------------------------------------------


def assign_cost(state: State, token: str, dq: Decimal, cost: Decimal) -> None:
    """Acquisition: raise qty and lot cost (cost is inclusive of fee, §4.4)."""
    lot = state.pos.setdefault(token, Lot())
    lot.qty += dq
    lot.cost += cost


def realize(state: State, token: str, dq: Decimal, proceeds: Decimal) -> RealizeResult:
    """Disposal at WAC. `realized = proceeds − cost_removed`; cost_removed is the
    EXACT lot-cost reduction, so the conservation identity holds bit-for-bit.
    """
    lot = state.pos.setdefault(token, Lot())
    dq = min(dq, lot.qty)  # long-only clamp
    if dq <= ZERO:
        if proceeds != ZERO:  # selling/realizing with no inventory (anomaly)
            _log.warning("realize_without_inventory", token=token)
            state.realized_cum += proceeds
        return RealizeResult(proceeds, ZERO, ZERO)
    cost_removed = lot.cost if dq >= lot.qty else lot.cost * dq / lot.qty
    lot.qty -= dq
    lot.cost -= cost_removed
    if lot.qty <= DUST_SHARES:  # zero-cross / dust reset: fold residual, drop nothing
        cost_removed += lot.cost
        lot.qty = ZERO
        lot.cost = ZERO
    realized = proceeds - cost_removed
    state.realized_cum += realized
    return RealizeResult(realized, cost_removed, dq)


def book_income(state: State, amount: Decimal) -> None:
    """Incentive income (YIELD/MAKER_REBATE/TAKER_REBATE/REWARD): cash + income_cum
    only (§4.3). These carry no asset and no conditionId, so they never touch cost
    basis, position quantity, or realized PnL.
    """
    state.cash += amount
    state.income_cum += amount

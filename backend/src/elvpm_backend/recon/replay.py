"""Per-event application + conservation invariant (spec §4.4).

`apply` dispatches each event to its handler, mutates `State`, appends per-token
`LedgerRow`s, and asserts the value-conservation identity
`cash_delta == realized_delta − cost_basis_delta + income_delta + flow_delta`
on EVERY event — the engine's strongest internal correctness check. Realized PnL
is always `proceeds − (cost actually removed)`, so the identity is exact in Decimal.
"""

from __future__ import annotations

from decimal import Decimal

from elvpm_backend.recon.events import Event, EventType, Resolution
from elvpm_backend.recon.ledger import (
    ConservationError,
    LedgerRow,
    ReconError,
    State,
    assign_cost,
    book_income,
    realize,
)
from elvpm_backend.recon.numerics import DUST_SHARES, ONE, ZERO

# Exact in theory; allow sub-nano slack for 28-digit division residue.
_CONSERVATION_EPS = Decimal("0.000000001")

# Incentive income: verified positive, asset-less, market-less cash inflows.
_INCOME_TYPES = frozenset(
    {
        EventType.YIELD,
        EventType.MAKER_REBATE,
        EventType.TAKER_REBATE,
        EventType.REWARD,
    }
)
_FLOW_TYPES = frozenset({EventType.DEPOSIT, EventType.WITHDRAWAL})
_GATED_TYPES = frozenset({EventType.SPLIT, EventType.MERGE, EventType.CONVERSION})


def apply(
    state: State,
    event: Event,
    *,
    resolutions: dict[str, Resolution] | None = None,
    enable_split_merge_conversion: bool = False,
) -> None:
    """Apply one event, append ledger rows, and assert the §4.4 invariant."""
    resolutions = resolutions or {}
    cost_before = state.total_cost()
    cash_delta = realized_delta = income_delta = flow_delta = ZERO

    if event.type in _INCOME_TYPES:
        amount = event.income_amount()
        book_income(state, amount)
        cash_delta = income_delta = amount
        _append(state, event, token=None, dqty=ZERO, price=ZERO, cash_delta=amount)
    elif event.type in _FLOW_TYPES:
        amount = event.flow_amount()
        state.cash += amount
        state.flows_cum += amount
        cash_delta = flow_delta = amount
        _append(state, event, token=None, dqty=ZERO, price=ZERO, cash_delta=amount)
    elif event.type == EventType.TRADE:
        for leg in event.legs:
            leg_cash, leg_real = _apply_trade_leg(state, event, leg)
            cash_delta += leg_cash
            realized_delta += leg_real
    elif event.type == EventType.REDEEM:
        cash_delta, realized_delta = _apply_redeem(state, event, resolutions)
    elif event.type == EventType.WRITE_OFF:
        cash_delta, realized_delta = _apply_write_off(state, event, resolutions)
    elif event.type in _GATED_TYPES:
        if not enable_split_merge_conversion:
            raise ReconError(
                f"{event.type.value} is gated off (none observed on this account); "
                "flag for manual review (spec §4.4)."
            )
        raise ReconError(f"{event.type.value} handler not implemented for v1.")
    else:  # pragma: no cover - exhaustive
        raise ReconError(f"unknown event type {event.type!r}")

    cost_basis_delta = state.total_cost() - cost_before
    _assert_conservation(
        event, cash_delta, realized_delta, cost_basis_delta, income_delta, flow_delta
    )


def _apply_trade_leg(state: State, event: Event, leg) -> tuple[Decimal, Decimal]:
    side = getattr(leg.side, "value", leg.side)
    if leg.token:
        state.token_condition.setdefault(leg.token, event.condition or "")
        state.last_trade_price[leg.token] = leg.price
    if side == "BUY":
        cost = leg.size * leg.price + leg.fee
        assign_cost(state, leg.token, leg.size, cost)
        state.cash -= cost
        _append(
            state, event, token=leg.token, dqty=leg.size, price=leg.price,
            cash_delta=-cost, cost_delta=cost, fee=leg.fee,
            outcome_index=leg.outcome_index, side="BUY",
        )
        return -cost, ZERO
    proceeds = leg.size * leg.price - leg.fee
    result = realize(state, leg.token, leg.size, proceeds)
    state.cash += proceeds
    _append(
        state, event, token=leg.token, dqty=-result.dq, price=leg.price,
        cash_delta=proceeds, cost_delta=-result.cost_removed, proceeds=proceeds,
        fee=leg.fee, realized_delta=result.realized, disposition="SOLD",
        outcome_index=leg.outcome_index, side="SELL",
    )
    return proceeds, result.realized


def _condition_tokens(state: State, condition: str) -> list[str]:
    return [
        token
        for token, lot in state.pos.items()
        if state.token_condition.get(token) == condition and lot.qty > DUST_SHARES
    ]


def _apply_redeem(
    state: State, event: Event, resolutions: dict[str, Resolution]
) -> tuple[Decimal, Decimal]:
    """Settle a resolved condition (spec §4.4).

    The event's `usdcSize` (on-chain when available) is the GROUND TRUTH for the
    cash received — never derived from a per-winner price assumption that can
    double-count. Cash rises by exactly `payout`; ALL still-open tokens of the
    condition are zeroed; condition-level `realized = payout − Σ remaining cost`.
    Robust to: multi-winner (degenerate/void/negRisk), zero-winner (total loss /
    void refund), partial holdings, and tokens already partially sold.
    """
    condition = event.condition or ""
    payout = event.redeem_payout()
    tokens = _condition_tokens(state, condition)
    state.cash += payout
    if not tokens:  # already disposed; payout is pure realized gain
        state.realized_cum += payout
        _append(
            state, event, token=None, dqty=ZERO, price=ZERO, cash_delta=payout,
            proceeds=payout, realized_delta=payout, disposition="REDEEMED",
        )
        return payout, payout

    # Attribute the actual cash across tokens for the per-token ledger rows; the
    # split sums to EXACTLY `payout`, so Σ realized == payout − Σ cost is invariant
    # to the attribution choice (spec §4.4) and conservation holds exactly.
    proceeds_by_token = _redeem_proceeds(state, tokens, payout, resolutions.get(condition))
    realized_delta = ZERO
    for token in tokens:
        lot = state.pos[token]
        qty_before, cost_removed = lot.qty, lot.cost
        token_proceeds = proceeds_by_token[token]
        realized = token_proceeds - cost_removed
        lot.qty = ZERO
        lot.cost = ZERO
        state.realized_cum += realized
        realized_delta += realized
        _append(
            state, event, token=token, dqty=-qty_before, price=ZERO,
            cash_delta=token_proceeds, cost_delta=-cost_removed,
            proceeds=token_proceeds, realized_delta=realized, disposition="REDEEMED",
        )
    return payout, realized_delta


def _redeem_winners(tokens: list[str], resolution: Resolution | None) -> list[str]:
    """Tokens the resolution map marks as winners (payout >= 1); [] if unknown."""
    if resolution is None:
        return []
    return [t for t in tokens if resolution.payout.get(t, ZERO) >= ONE]


def _redeem_proceeds(
    state: State, tokens: list[str], payout: Decimal, resolution: Resolution | None
) -> dict[str, Decimal]:
    """Split the actual redeem cash `payout` across tokens for per-token ledger
    attribution. The sum is EXACTLY `payout` (never double-counted): winners share
    it pro-rata by cost basis, the last absorbing the residue. When no winner is
    identified but cash arrived (void / refund), it is spread across all holdings.
    """
    proceeds = {token: ZERO for token in tokens}
    if payout <= ZERO:  # total loss / no cash: every token realizes −cost
        return proceeds
    target = _redeem_winners(tokens, resolution) or list(tokens)
    weights = [state.pos[t].cost for t in target]
    total_w = sum(weights, ZERO)
    if total_w <= ZERO:  # winners carry no basis -> equal split
        weights = [ONE for _ in target]
        total_w = Decimal(len(target))
    assigned = ZERO
    for token, weight in zip(target[:-1], weights[:-1], strict=True):
        share = payout * weight / total_w
        proceeds[token] = share
        assigned += share
    proceeds[target[-1]] = payout - assigned  # residue -> exact sum
    return proceeds


def _apply_write_off(
    state: State, event: Event, resolutions: dict[str, Resolution]
) -> tuple[Decimal, Decimal]:
    resolution = resolutions.get(event.condition or "")
    if resolution is None:
        return ZERO, ZERO
    realized_delta = ZERO
    for token in _condition_tokens(state, event.condition or ""):
        if resolution.payout.get(token) != ZERO:  # only known losers (payout==0)
            continue
        qty_before = state.pos[token].qty
        result = realize(state, token, qty_before, ZERO)
        realized_delta += result.realized
        _append(
            state, event, token=token, dqty=-result.dq, price=ZERO,
            cash_delta=ZERO, cost_delta=-result.cost_removed,
            realized_delta=result.realized, disposition="WORTHLESS",
        )
    return ZERO, realized_delta


def _append(
    state: State,
    event: Event,
    *,
    token: str | None,
    dqty: Decimal,
    price: Decimal,
    cash_delta: Decimal,
    cost_delta: Decimal = ZERO,
    proceeds: Decimal = ZERO,
    fee: Decimal = ZERO,
    realized_delta: Decimal = ZERO,
    disposition: str | None = None,
    outcome_index: int | None = None,
    side: str | None = None,
) -> None:
    lot = state.pos.get(token) if token else None
    qty_after = lot.qty if lot else ZERO
    cost_after = lot.cost if lot else ZERO
    avg_after = (cost_after / qty_after) if (lot and qty_after > ZERO) else ZERO
    state.ledger.append(
        LedgerRow(
            ts=event.ts, tx=event.tx, event_type=event.type.value,
            condition=event.condition, token=token, outcome_index=outcome_index,
            side=side, dqty=dqty, qty_after=qty_after, price=price,
            cash_delta=cash_delta, cost_delta=cost_delta, proceeds=proceeds, fee=fee,
            realized_delta=realized_delta, cost_basis_after=cost_after,
            avg_cost_after=avg_after, realized_cum=state.realized_cum,
            income_cum=state.income_cum, flows_cum=state.flows_cum,
            disposition=disposition,
        )
    )


def _assert_conservation(
    event: Event,
    cash_delta: Decimal,
    realized_delta: Decimal,
    cost_basis_delta: Decimal,
    income_delta: Decimal,
    flow_delta: Decimal,
) -> None:
    expected = realized_delta - cost_basis_delta + income_delta + flow_delta
    if abs(cash_delta - expected) > _CONSERVATION_EPS:
        raise ConservationError(
            f"conservation breach on {event.type.value} tx={event.tx!r}: "
            f"cash_delta={cash_delta} != {expected} "
            f"(realized={realized_delta} cost_basis_delta={cost_basis_delta} "
            f"income={income_delta} flow={flow_delta})"
        )

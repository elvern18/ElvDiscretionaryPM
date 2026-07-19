"""Canonical event model + preprocessing (spec §4.2).

The verified `/activity` taxonomy is single-leg on this account; the
`(transactionHash, type)` grouping is a 1-row collapse retained as a forward-compat
shell so multi-leg SPLIT/MERGE/CONVERSION (none observed) would still group
atomically. External Polygonscan flows and resolution loser write-offs are folded
into the SAME ordered stream as synthetic events so one replay loop handles them.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from elvpm_backend.recon.numerics import ZERO, to_decimal

if TYPE_CHECKING:
    from elvpm_backend.polymarket.models import ActivityEvent, Side


class EventType(StrEnum):
    """Recon event types: verified taxonomy + synthetic (flow / write-off) + gated."""

    TRADE = "TRADE"
    REDEEM = "REDEEM"
    YIELD = "YIELD"
    MAKER_REBATE = "MAKER_REBATE"
    TAKER_REBATE = "TAKER_REBATE"
    REWARD = "REWARD"
    DEPOSIT = "DEPOSIT"  # synthetic external flow (§4.8)
    WITHDRAWAL = "WITHDRAWAL"  # synthetic external flow (§4.8)
    WRITE_OFF = "WRITE_OFF"  # synthetic loser write-off at resolution (§4.6)
    SPLIT = "SPLIT"  # gated, not on v1 path
    MERGE = "MERGE"  # gated, not on v1 path
    CONVERSION = "CONVERSION"  # gated, not on v1 path


@dataclass(slots=True)
class Leg:
    """One leg of an event (TRADE asset, REDEEM payout-bearing condition, flow)."""

    token: str
    outcome_index: int | None = None
    side: Side | None = None
    size: Decimal = ZERO
    usdc: Decimal = ZERO
    price: Decimal = ZERO
    fee: Decimal = ZERO


@dataclass(slots=True)
class Event:
    """An atomic, time-ordered ledger event."""

    ts: datetime
    type: EventType
    tx: str = ""
    condition: str | None = None
    legs: list[Leg] = field(default_factory=list)
    cash_onchain: Decimal | None = None  # net signed USDC for tx (ground truth)

    def income_amount(self) -> Decimal:
        return self.legs[0].usdc if self.legs else ZERO

    def flow_amount(self) -> Decimal:
        return self.legs[0].usdc if self.legs else ZERO

    def redeem_payout(self) -> Decimal:
        if self.cash_onchain is not None and self.cash_onchain > ZERO:
            return self.cash_onchain  # true-up to on-chain cash when available
        return self.legs[0].usdc if self.legs else ZERO


@dataclass(slots=True)
class Resolution:
    """A resolved condition: per-token payout (0 loser / 1 winner) and its time."""

    condition_id: str
    ts: datetime
    payout: dict[str, Decimal]  # token_id -> Decimal(0|1)


@dataclass(slots=True)
class Flow:
    """An EXTERNAL signed cash flow (+deposit / -withdrawal), from §4.8 classification."""

    ts: datetime
    amount: Decimal
    tx: str = ""


def _phase(event_type: EventType) -> int:
    """Same-ts ordering phase: flows first, normal events, then write-offs last."""
    if event_type in (EventType.DEPOSIT, EventType.WITHDRAWAL):
        return 0
    if event_type == EventType.WRITE_OFF:
        return 2
    return 1


def _first_outcome_index(event: Event) -> int:
    if not event.legs or event.legs[0].outcome_index is None:
        return 0
    return event.legs[0].outcome_index


def event_sort_key(event: Event) -> tuple[datetime, int, str, int]:
    """Deterministic, stable ordering: (ts, phase, tx, outcome_index)."""
    return (event.ts, _phase(event.type), event.tx, _first_outcome_index(event))


def build_events(activity: list[ActivityEvent]) -> list[Event]:
    """Group parsed activity rows into atomic events (spec §4.2)."""
    rows = sorted(
        activity,
        key=lambda e: (e.timestamp, e.transaction_hash, e.outcome_index),
    )
    groups: OrderedDict[tuple[str, str], list[ActivityEvent]] = OrderedDict()
    for row in rows:
        groups.setdefault((row.transaction_hash, row.type.value), []).append(row)

    events: list[Event] = []
    for (tx, type_value), legs in groups.items():
        head = legs[0]
        events.append(
            Event(
                ts=head.timestamp,
                type=EventType(type_value),
                tx=tx,
                condition=head.condition_id or None,
                legs=[
                    Leg(
                        token=leg.asset,
                        outcome_index=leg.outcome_index,
                        side=leg.side,
                        size=to_decimal(leg.size),
                        usdc=to_decimal(leg.usdc_size),
                        price=to_decimal(leg.price),
                    )
                    for leg in legs
                ],
            )
        )
    return sorted(events, key=event_sort_key)


def flow_to_event(flow: Flow) -> Event:
    """Synthetic DEPOSIT/WITHDRAWAL event from a classified external flow."""
    amount = to_decimal(flow.amount)
    kind = EventType.DEPOSIT if amount >= ZERO else EventType.WITHDRAWAL
    return Event(
        ts=flow.ts,
        type=kind,
        tx=flow.tx,
        condition=None,
        legs=[Leg(token="", usdc=amount)],
    )


def write_off_events(
    resolutions: dict[str, Resolution], redeemed_conditions: set[str]
) -> list[Event]:
    """Synthetic WRITE_OFF events for resolved conditions never settled by a REDEEM.

    Conditions touched by a REDEEM already dispose all their tokens (incl. losers)
    inside the REDEEM handler (§4.4), so they are skipped here to avoid a double
    write-off. The handler resolves the held losing tokens dynamically from state.
    """
    events: list[Event] = []
    for condition_id, resolution in resolutions.items():
        if condition_id in redeemed_conditions:
            continue
        events.append(
            Event(
                ts=resolution.ts,
                type=EventType.WRITE_OFF,
                tx=f"writeoff:{condition_id}",
                condition=condition_id,
                legs=[],
            )
        )
    return events


def combine_stream(
    events: list[Event], flows: list[Flow], resolutions: dict[str, Resolution]
) -> list[Event]:
    """Merge activity + synthetic flow + write-off events into one ordered stream."""
    redeemed = {e.condition for e in events if e.type == EventType.REDEEM and e.condition}
    stream = list(events)
    stream.extend(flow_to_event(f) for f in flows)
    stream.extend(write_off_events(resolutions, redeemed))
    return sorted(stream, key=event_sort_key)

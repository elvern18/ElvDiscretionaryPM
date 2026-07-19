"""Position-lifecycle ledger (recon output #1, spec §4.5).

Rolls the per-token ledger rows into round-trip lifecycles: a new lifecycle opens
on the first acquisition into a flat token and closes when the token returns flat
(zero-cross reset). The win/loss unit for §5.4 and the forecasting unit for §5.8.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from elvpm_backend.recon.events import Resolution
from elvpm_backend.recon.ledger import LedgerRow
from elvpm_backend.recon.numerics import DUST_SHARES, ZERO, q_return, q_share, q_usd

_DISPOSITION_BY_TYPE = {
    "TRADE": "SOLD",
    "REDEEM": "REDEEMED",
    "WRITE_OFF": "WORTHLESS",
    "MERGE": "MERGED",
}


@dataclass(slots=True)
class Lifecycle:
    token_id: str
    condition_id: str | None
    outcome_index: int | None
    lifecycle_index: int
    status: str = "open"
    disposition: str = "OPEN"
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    qty_opened: Decimal = ZERO
    qty_closed: Decimal = ZERO
    max_size: Decimal = ZERO
    first_entry_price: Decimal | None = None
    cost_basis: Decimal = ZERO
    proceeds: Decimal = ZERO
    realized_pnl: Decimal = ZERO
    fees: Decimal = ZERO
    num_fills: int = 0
    resolved: bool = False
    resolved_outcome: int | None = None

    @property
    def avg_entry_price(self) -> Decimal | None:
        return (self.cost_basis / self.qty_opened) if self.qty_opened > ZERO else None

    @property
    def avg_exit_price(self) -> Decimal | None:
        return (self.proceeds / self.qty_closed) if self.qty_closed > ZERO else None

    @property
    def return_pct(self) -> Decimal | None:
        return (self.realized_pnl / self.cost_basis) if self.cost_basis > ZERO else None

    @property
    def holding_secs(self) -> int | None:
        if self.opened_at is None or self.closed_at is None:
            return None
        return int((self.closed_at - self.opened_at).total_seconds())

    @property
    def is_win(self) -> bool | None:
        if self.status != "closed":
            return None
        return self.realized_pnl > ZERO


def build_lifecycles(
    ledger: list[LedgerRow],
    *,
    resolutions: dict[str, Resolution] | None = None,
    fills_by_token: dict[str, list[datetime]] | None = None,
) -> list[Lifecycle]:
    """Group token ledger rows into round-trip lifecycles."""
    resolutions = resolutions or {}
    fills_by_token = fills_by_token or {}
    open_lc: dict[str, Lifecycle] = {}
    counters: dict[str, int] = {}
    out: list[Lifecycle] = []

    for row in ledger:
        if row.token is None or row.dqty == ZERO:
            continue  # flow / income / no-op rows carry no token
        lc = open_lc.get(row.token)
        if lc is None:
            counters[row.token] = counters.get(row.token, -1) + 1
            lc = Lifecycle(
                token_id=row.token,
                condition_id=row.condition,
                outcome_index=row.outcome_index,
                lifecycle_index=counters[row.token],
                opened_at=row.ts,
            )
            open_lc[row.token] = lc
            out.append(lc)
        _apply_row(lc, row)
        if row.qty_after <= DUST_SHARES and lc.qty_opened > ZERO:
            _close(lc, row, resolutions, fills_by_token)
            del open_lc[row.token]

    for lc in open_lc.values():
        lc.num_fills = _count_fills(lc, fills_by_token, until=None)
    return out


def _apply_row(lc: Lifecycle, row: LedgerRow) -> None:
    lc.fees += row.fee
    if row.dqty > ZERO:  # acquisition
        if lc.first_entry_price is None:
            lc.first_entry_price = row.price
        lc.qty_opened += row.dqty
        lc.cost_basis += row.cost_delta
    else:  # disposal
        lc.qty_closed += -row.dqty
        lc.proceeds += row.proceeds
        lc.realized_pnl += row.realized_delta
    if row.qty_after > lc.max_size:
        lc.max_size = row.qty_after


def _close(
    lc: Lifecycle,
    row: LedgerRow,
    resolutions: dict[str, Resolution],
    fills_by_token: dict[str, list[datetime]],
) -> None:
    lc.status = "closed"
    lc.closed_at = row.ts
    lc.disposition = row.disposition or _DISPOSITION_BY_TYPE.get(row.event_type, "SOLD")
    resolution = resolutions.get(lc.condition_id or "")
    if resolution is not None:
        lc.resolved = True
        if lc.disposition in ("REDEEMED", "WORTHLESS"):
            payout = resolution.payout.get(lc.token_id)
            if payout is not None:
                lc.resolved_outcome = int(payout)
    lc.num_fills = _count_fills(lc, fills_by_token, until=row.ts)


def _count_fills(
    lc: Lifecycle, fills_by_token: dict[str, list[datetime]], *, until: datetime | None
) -> int:
    timestamps = fills_by_token.get(lc.token_id)
    if not timestamps or lc.opened_at is None:
        return 0
    hi = until or max(timestamps)
    return sum(1 for ts in timestamps if lc.opened_at <= ts <= hi)


def to_lifecycle_rows(lifecycles: list[Lifecycle]) -> list[dict]:
    """Quantize at the persistence boundary -> position_lifecycles row dicts (§6)."""
    rows: list[dict] = []
    for lc in lifecycles:
        rows.append(
            {
                "token_id": lc.token_id,
                "condition_id": lc.condition_id,
                "outcome": None,
                "lifecycle_index": lc.lifecycle_index,
                "status": lc.status,
                "disposition": lc.disposition,
                "opened_at": lc.opened_at.isoformat() if lc.opened_at else None,
                "closed_at": lc.closed_at.isoformat() if lc.closed_at else None,
                "qty_opened": q_share(lc.qty_opened),
                "qty_closed": q_share(lc.qty_closed),
                "max_size": q_share(lc.max_size),
                "avg_entry_price": q_usd(lc.avg_entry_price),
                "first_entry_price": q_usd(lc.first_entry_price),
                "avg_exit_price": q_usd(lc.avg_exit_price),
                "cost_basis": q_usd(lc.cost_basis),
                "proceeds": q_usd(lc.proceeds),
                "realized_pnl": q_usd(lc.realized_pnl),
                "fees": q_usd(lc.fees),
                "return_pct": q_return(lc.return_pct),
                "holding_secs": lc.holding_secs,
                "is_win": lc.is_win,
                "resolved": lc.resolved,
                "resolved_outcome": lc.resolved_outcome,
                "num_fills": lc.num_fills,
            }
        )
    return rows

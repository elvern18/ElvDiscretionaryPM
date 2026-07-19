"""Reconstruction engine orchestrator (spec §4).

Drives a SINGLE deterministic replay over the combined event stream (activity +
external flows + resolution write-offs), producing all four outputs:
  1. the per-token ledger + position lifecycles,
  2. the daily UTC equity series with marks,
  3. the canonical Modified-Dietz daily return + cum_return,
  4. and the R1–R6 reconciliation gates.

`run_recon` takes pre-built domain objects (easy to hand-build for golden tests);
the `*_from_models` / `*_from_fills` adapters convert the verified Polymarket
pydantic models + classified cash_flows rows into those inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from elvpm_backend.recon.equity import (
    EquityPoint,
    compute_returns,
    day_grid,
    mark,
)
from elvpm_backend.recon.events import (
    Event,
    EventType,
    Flow,
    Resolution,
    combine_stream,
)
from elvpm_backend.recon.gates import GateResult, PositionOracle, run_gates
from elvpm_backend.recon.ledger import LedgerRow, State
from elvpm_backend.recon.lifecycles import Lifecycle, build_lifecycles
from elvpm_backend.recon.numerics import (
    DUST_SHARES,
    DUST_USD,
    ONE,
    ROUNDING,
    ZERO,
    to_decimal,
)
from elvpm_backend.recon.replay import apply

PriceSeries = dict[str, list[tuple[datetime, Decimal]]]
_ACTIVE_TYPES = frozenset({EventType.TRADE, EventType.REDEEM})


@dataclass(slots=True)
class ReconResult:
    state: State
    ledger: list[LedgerRow]
    lifecycles: list[Lifecycle]
    points: list[EquityPoint]
    gates: dict[str, GateResult]
    marking_fallback_days: list[date] = field(default_factory=list)

    def breaches(self) -> dict[str, list[str]]:
        """Gate breaches for sync_runs.counts.recon_breaches (never secrets)."""
        return {
            gate.gate: gate.breaches
            for gate in self.gates.values()
            if gate.passed is False
        }


def _fee_enrich(events: list[Event], fee_by_key: dict[tuple[str, str, str], Decimal]) -> None:
    """Fold matched fill fees onto TRADE legs (verified 0 bps; robust if nonzero)."""
    if not fee_by_key:
        return
    for event in events:
        if event.type != EventType.TRADE:
            continue
        for leg in event.legs:
            side = getattr(leg.side, "value", leg.side) or ""
            leg.fee = fee_by_key.get((event.tx, leg.token, side), ZERO)


def run_recon(
    *,
    events: list[Event],
    flows: list[Flow] | None = None,
    resolutions: dict[str, Resolution] | None = None,
    price_series: PriceSeries | None = None,
    fee_by_key: dict[tuple[str, str, str], Decimal] | None = None,
    fills_by_token: dict[str, list[datetime]] | None = None,
    positions: dict[str, PositionOracle] | None = None,
    value: Decimal | None = None,
    chain_balance: Decimal | None = None,
    realized_pnl_total: Decimal | None = None,
    as_of: datetime | None = None,
    enable_split_merge_conversion: bool = False,
) -> ReconResult:
    """Replay the event stream and produce ledger / lifecycles / equity / gates."""
    flows = flows or []
    resolutions = resolutions or {}
    price_series = price_series or {}
    as_of = as_of or datetime.now(tz=UTC)

    _fee_enrich(events, fee_by_key or {})
    stream = combine_stream(events, flows, resolutions)

    state = State()
    points: list[EquityPoint] = []
    fallback_days: list[date] = []
    if not stream:
        return ReconResult(state, [], [], [], run_gates(state, []))

    first_ts = min(e.ts for e in stream)
    cursor = 0
    for day, _start, end in day_grid(first_ts, as_of):
        active = False
        while cursor < len(stream) and stream[cursor].ts <= end:
            event = stream[cursor]
            if event.type in _ACTIVE_TYPES:
                active = True
            apply(
                state, event, resolutions=resolutions,
                enable_split_merge_conversion=enable_split_merge_conversion,
            )
            cursor += 1
        point = _snapshot(state, day, end, active, resolutions, price_series)
        if point.marking_fallback:
            fallback_days.append(day)
        points.append(point)

    compute_returns(points, flows)
    lifecycles = build_lifecycles(
        state.ledger, resolutions=resolutions, fills_by_token=fills_by_token
    )
    gates = run_gates(
        state, points, positions=positions, value=value,
        chain_balance=chain_balance, realized_pnl_total=realized_pnl_total,
    )
    return ReconResult(state, state.ledger, lifecycles, points, gates, fallback_days)


def _snapshot(
    state: State,
    day: date,
    end: datetime,
    active: bool,
    resolutions: dict[str, Resolution],
    price_series: PriceSeries,
) -> EquityPoint:
    mv = ZERO
    unrealized = ZERO
    fallback = False
    for token, lot in state.pos.items():
        if lot.qty <= ZERO:
            continue
        price, used_fallback = mark(
            token, end, state=state, resolutions=resolutions, price_series=price_series
        )
        mv += lot.qty * price
        # §4.1 no intermediate quantization: use the division-free form
        # qty·price − cost (NOT qty·(price − cost/qty)); the cost/qty division
        # rounds to 28 sig-digits and would break the exact R6 identity (§4.10).
        unrealized += lot.qty * price - lot.cost
        if lot.qty > DUST_SHARES and used_fallback:
            fallback = True
    return EquityPoint(
        day=day, end=end, equity=state.cash + mv, cash=state.cash,
        positions_value=mv, realized_cum=state.realized_cum,
        income_cum=state.income_cum, unrealized=unrealized, flows_cum=state.flows_cum,
        active_exposure=(active or mv > DUST_USD), marking_fallback=fallback,
    )


# --- adapters from the verified Polymarket pydantic models -------------------


def resolutions_from_markets(markets) -> dict[str, Resolution]:
    """gamma markets -> {condition_id: Resolution} (closed + outcomePrices -> payout)."""
    out: dict[str, Resolution] = {}
    for market in markets:
        if not market.closed or not market.condition_id:
            continue
        ts = _parse_iso(market.end_date)
        if ts is None:
            continue
        payout: dict[str, Decimal] = {}
        for idx, token_id in enumerate(market.clob_token_ids):
            if not token_id or idx >= len(market.outcome_prices):
                continue
            # §4.6: payout[token_i] = round(outcomePrices[i]) (ROUND_HALF_EVEN).
            # NOT `price >= 0.5`, which would classify BOTH outcomes of a
            # degenerate/void resolution (e.g. ["0.5","0.5"]) as winners.
            price = to_decimal(market.outcome_prices[idx])
            payout[token_id] = price.quantize(ONE, rounding=ROUNDING)
        if payout:
            out[market.condition_id] = Resolution(market.condition_id, ts, payout)
    return out


def positions_oracle_from_models(positions) -> dict[str, PositionOracle]:
    """data-api /positions -> {token_id: PositionOracle} for R1/R2/R3."""
    return {
        p.asset: PositionOracle(
            size=to_decimal(p.size),
            avg_price=to_decimal(p.avg_price),
            realized_pnl=to_decimal(p.realized_pnl),
        )
        for p in positions
        if p.asset
    }


def fee_map_from_fills(fills) -> dict[tuple[str, str, str], Decimal]:
    """CLOB trades -> {(tx, token, side): Σ fee} for TRADE-leg fee enrichment."""
    out: dict[tuple[str, str, str], Decimal] = {}
    for trade in fills:
        side = getattr(trade.side, "value", trade.side) or ""
        fee = to_decimal(trade.size) * to_decimal(trade.price) * to_decimal(
            trade.fee_rate_bps
        ) / Decimal(10_000)
        key = (trade.transaction_hash, trade.asset_id, side)
        out[key] = out.get(key, ZERO) + fee
    return out


def fills_by_token_from_models(fills) -> dict[str, list[datetime]]:
    """CLOB trades -> {token_id: [fill_ts, ...]} for lifecycle num_fills."""
    out: dict[str, list[datetime]] = {}
    for trade in fills:
        ts = trade.match_time or trade.last_update
        if trade.asset_id and ts is not None:
            out.setdefault(trade.asset_id, []).append(ts)
    return out


def flows_from_cash_flow_rows(rows: list[dict]) -> list[Flow]:
    """Classified cash_flows row dicts (ingest.normalize) -> Flow objects."""
    return [
        Flow(
            ts=_parse_iso(row["ts"]),
            amount=to_decimal(row["amount"]),
            tx=row.get("transaction_hash", ""),
        )
        for row in rows
    ]


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

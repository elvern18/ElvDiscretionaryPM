"""Pure normalizers: connector models -> DB row dicts (no I/O, no state).

Money/sizes are carried as Decimal-derived STRINGS into the row dicts so the
JSON transport to PostgREST never coerces through float; Postgres casts the
string to NUMERIC losslessly. Quantization happens ONLY here at the
persistence boundary (spec §4.1) — never on running recon accumulators.

This module owns the SINGLE canonical `event_key` implementation (spec §4.12);
both ingest and the recon cross-check call `compute_event_key` / `event_key_for`.
"""

from __future__ import annotations

import hashlib
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from elvpm_backend.polymarket.models import (
    ActivityEvent,
    ClobTrade,
    GammaMarket,
    Position,
    PricePoint,
    UsdcTransfer,
)

# ---------------------------------------------------------------------------
#  event_key canonicalization (spec §4.12) — the ONLY path that builds event_key
# ---------------------------------------------------------------------------

_SEP = b"\x1f"  # unit separator — cannot occur in any field
_NULL = b"\x00"  # single-byte null sentinel for absent/empty fields

# Fixed quantization scales for the three Decimal fields (§4.12).
_SCALE_SIZE = Decimal("1E-8")  # size @ 8
_SCALE_PRICE = Decimal("1E-6")  # price @ 6
_SCALE_USDC = Decimal("1E-6")  # usdcSize @ 6


def _hex_segment(value: str | None) -> bytes:
    """Lowercase hex string -> UTF-8 bytes; absent/empty -> 0x00 sentinel."""
    if value is None:
        return _NULL
    stripped = value.strip().lower()
    return stripped.encode("utf-8") if stripped else _NULL


def _enum_segment(value: Any) -> bytes:
    """Verified enum literal (TRADE/REDEEM/...) -> UTF-8 bytes (never null)."""
    literal = getattr(value, "value", value)
    return str(literal).encode("utf-8")


def _side_segment(value: Any) -> bytes:
    """BUY/SELL -> UTF-8 bytes; empty/None side -> 0x00 sentinel."""
    if value is None:
        return _NULL
    literal = getattr(value, "value", value)
    text = str(literal).strip()
    return text.encode("utf-8") if text else _NULL


def _int_segment(value: int | None) -> bytes:
    """Integer -> base-10 decimal string; absent -> 0x00 sentinel."""
    if value is None:
        return _NULL
    return str(int(value)).encode("utf-8")


def _decimal_segment(value: Any, scale: Decimal) -> bytes:
    """Decimal(str(x)) quantized to a fixed scale, format(d,'f'); absent -> 0x00."""
    if value is None:
        return _NULL
    quantized = Decimal(str(value)).quantize(scale, rounding=ROUND_HALF_EVEN)
    return format(quantized, "f").encode("utf-8")


def compute_event_key(
    *,
    wallet: str | None,
    ts: int | None,
    event_type: Any,
    condition_id: str | None,
    asset: str | None,
    side: Any,
    size: Any,
    price: Any,
    usdc_size: Any,
    outcome_index: int | None,
    transaction_hash: str | None,
) -> str:
    """sha256 hex over canonicalized field bytes in the fixed §4.12 order.

    Field order: wallet, ts, type, conditionId, asset, side, size, price,
    usdcSize, outcomeIndex, transactionHash. Cosmetic drift (trailing zeros,
    float repr, None<->"", hash case) can NEVER produce a second key.
    """
    segments = [
        _hex_segment(wallet),
        _int_segment(ts),
        _enum_segment(event_type),
        _hex_segment(condition_id),
        _hex_segment(asset),
        _side_segment(side),
        _decimal_segment(size, _SCALE_SIZE),
        _decimal_segment(price, _SCALE_PRICE),
        _decimal_segment(usdc_size, _SCALE_USDC),
        _int_segment(outcome_index),
        _hex_segment(transaction_hash),
    ]
    return hashlib.sha256(_SEP.join(segments)).hexdigest()


def event_key_for(event: ActivityEvent, *, wallet: str) -> str:
    """Canonical `event_key` for a parsed activity event + its owning wallet."""
    return compute_event_key(
        wallet=wallet,
        ts=int(event.timestamp.timestamp()),
        event_type=event.type,
        condition_id=event.condition_id or None,
        asset=event.asset or None,
        side=event.side,
        size=event.size,
        price=event.price,
        usdc_size=event.usdc_size,
        outcome_index=event.outcome_index,
        transaction_hash=event.transaction_hash or None,
    )


# ---------------------------------------------------------------------------
#  small helpers
# ---------------------------------------------------------------------------


def _dec_str(value: Decimal | None) -> str | None:
    """Decimal -> plain string (lossless to Postgres NUMERIC); None passthrough."""
    return None if value is None else format(value, "f")


def _empty_to_none(value: str) -> str | None:
    return value or None


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt is not None else None


def _jsonable(model: Any) -> dict[str, Any]:
    """Verbatim-ish raw payload for the `raw` jsonb column (Decimals -> strings)."""
    return model.model_dump(mode="json", by_alias=True)


# ---------------------------------------------------------------------------
#  activity_events
# ---------------------------------------------------------------------------


def normalize_activity_event(
    event: ActivityEvent,
    *,
    wallet: str,
    sync_run_id: str | None = None,
) -> dict[str, Any]:
    """ActivityEvent -> activity_events row (idempotency = event_key, §4.12)."""
    return {
        "event_key": event_key_for(event, wallet=wallet),
        "wallet": wallet,
        "ts": _iso(event.timestamp),
        "event_type": event.type.value,
        "condition_id": _empty_to_none(event.condition_id),
        "asset": _empty_to_none(event.asset),
        "side": event.side.value if event.side is not None else None,
        "size": _dec_str(event.size),
        "usdc_size": _dec_str(event.usdc_size),
        "price": _dec_str(event.price),
        "outcome": _empty_to_none(event.outcome),
        "outcome_index": event.outcome_index,
        "transaction_hash": _empty_to_none(event.transaction_hash),
        "title": _empty_to_none(event.title),
        "slug": _empty_to_none(event.slug),
        "event_slug": _empty_to_none(event.event_slug),
        "raw": _jsonable(event),
        "sync_run_id": sync_run_id,
    }


# ---------------------------------------------------------------------------
#  fills  (CLOB /data/trades ONLY — B6)
# ---------------------------------------------------------------------------


def normalize_fill(
    trade: ClobTrade,
    *,
    funder: str | None = None,
    sync_run_id: str | None = None,
) -> dict[str, Any]:
    """ClobTrade -> fills row (idempotency = dedup_key = clob_trade_id).

    `usdc_amount = size * price`; `fee = usdc_amount * fee_rate_bps / 10_000`
    (verified 0 bps, folded consistently). source is pinned to 'clob' to satisfy
    the CHECK(source='clob') CLOB-only invariant.
    """
    ts = trade.match_time or trade.last_update
    if ts is None:
        raise ValueError(
            f"ClobTrade {trade.id!r} has neither match_time nor last_update; "
            "fills.ts is NOT NULL and cannot be persisted without a timestamp"
        )
    usdc_amount = trade.size * trade.price
    fee = usdc_amount * trade.fee_rate_bps / Decimal(10_000)
    trader_side: str | None = None
    if funder and trade.maker_address:
        trader_side = "maker" if trade.maker_address.lower() == funder.lower() else "taker"
    return {
        "dedup_key": trade.id,
        "clob_trade_id": trade.id,
        "token_id": trade.asset_id,
        "condition_id": _empty_to_none(trade.market),
        "side": trade.side.value if trade.side is not None else None,
        "price": _dec_str(trade.price),
        "size": _dec_str(trade.size),
        "usdc_amount": _dec_str(usdc_amount),
        "fee": _dec_str(fee),
        "fee_rate_bps": _dec_str(trade.fee_rate_bps),
        "trader_side": trader_side,
        "status": _empty_to_none(trade.status),
        "outcome": _empty_to_none(trade.outcome),
        "ts": _iso(ts),
        "transaction_hash": _empty_to_none(trade.transaction_hash),
        "source": "clob",
        "raw": _jsonable(trade),
        "sync_run_id": sync_run_id,
    }


# ---------------------------------------------------------------------------
#  usdc_transfers  (raw Polygonscan tokentx)
# ---------------------------------------------------------------------------


def normalize_usdc_transfer(
    transfer: UsdcTransfer,
    *,
    sync_run_id: str | None = None,
) -> dict[str, Any]:
    """UsdcTransfer -> usdc_transfers row (idempotency = tx_hash || ':' || log_index).

    `value_usdc` is stored as the raw positive magnitude; sign-vs-FUNDER is
    resolved later when classifying cash_flows (§4.8).
    """
    log_index = int(transfer.log_index) if transfer.log_index not in ("", None) else 0
    return {
        "transfer_key": f"{transfer.hash}:{log_index}",
        "transaction_hash": transfer.hash,
        "log_index": log_index,
        "ts": _iso(transfer.timestamp),
        "from_address": transfer.from_address,
        "to_address": transfer.to_address,
        "value_usdc": _dec_str(transfer.value_usdc),
        "raw": _jsonable(transfer),
        "sync_run_id": sync_run_id,
    }


# ---------------------------------------------------------------------------
#  cash_flows  (classified EXTERNAL deposits/withdrawals, §4.8)
# ---------------------------------------------------------------------------

# Known internal Polymarket / settlement contracts on Polygon (lowercased).
# A transfer whose counterparty is one of these is an INTERNAL settlement leg,
# never an external capital flow (§4.8).
KNOWN_CONTRACTS: frozenset[str] = frozenset(
    {
        "0x2791bca1f2de4661ed88a30c99a7a9449aa84174",  # USDC.e (self contract)
        "0x4d97dcd97ec945f40cf65f87097ace5ea0476045",  # CTF (ConditionalTokens)
        "0xd91e80cf2e7be2e162c6513ced06f1dd0da35296",  # NegRiskAdapter
        "0x4bfb41d5b3570defd03c39a9a4d8de6bd8b8982e",  # CTF Exchange
        "0xc5d563a36ae78145c45a50134d48a1215220f80a",  # NegRisk CTF Exchange
        "0x78769d50be1763ed1ca0d5e878d93f05aabff29e",  # NegRisk operator/relayer
    }
)


def classify_cash_flows(
    transfers: list[UsdcTransfer],
    *,
    funder: str,
    internal_tx_hashes: set[str],
    known_contracts: frozenset[str] = KNOWN_CONTRACTS,
) -> list[dict[str, Any]]:
    """USDC transfers -> EXTERNAL cash_flows rows (signed: +deposit / -withdrawal).

    Drops settlement legs of known activity tx hashes and transfers whose
    counterparty is a known internal contract (§4.8). Idempotency = tx_hash.
    """
    funder_lc = funder.lower()
    known = {c.lower() for c in known_contracts}
    rows: list[dict[str, Any]] = []
    for tr in transfers:
        if tr.hash in internal_tx_hashes:
            continue
        to_lc = tr.to_address.lower()
        from_lc = tr.from_address.lower()
        counterparty = from_lc if to_lc == funder_lc else to_lc
        if counterparty in known:
            continue
        if to_lc == funder_lc:
            amount = tr.value_usdc  # +deposit
            kind = "DEPOSIT"
        elif from_lc == funder_lc:
            amount = -tr.value_usdc  # -withdrawal
            kind = "WITHDRAWAL"
        else:
            continue  # transfer does not touch the funder — not a flow
        rows.append(
            {
                "transaction_hash": tr.hash,
                "ts": _iso(tr.timestamp),
                "kind": kind,
                "amount": _dec_str(amount),
            }
        )
    return rows


# ---------------------------------------------------------------------------
#  token_price_history  (cached /prices-history marks; shared, no owner_id)
# ---------------------------------------------------------------------------


def normalize_price_points(
    token_id: str,
    points: list[PricePoint],
    *,
    fidelity: int = 1440,
) -> list[dict[str, Any]]:
    """PricePoint list -> token_price_history rows (idempotency = token_id, ts)."""
    return [
        {
            "token_id": token_id,
            "ts": _iso(pt.t),
            "price": _dec_str(pt.p),
            "fidelity": fidelity,
        }
        for pt in points
    ]


# ---------------------------------------------------------------------------
#  markets / market_tokens  (gamma metadata + resolution)
# ---------------------------------------------------------------------------


def _resolution(market: GammaMarket) -> tuple[bool, str | None, int | None]:
    """Derive (resolved, resolution_outcome, resolution_index) from outcomePrices.

    A closed market with an outcomePrices vector containing a `1` is resolved;
    the winning index is the position of that `1` (round-half-even on the price).
    """
    if not market.closed or not market.outcome_prices:
        return False, None, None
    for idx, raw_price in enumerate(market.outcome_prices):
        try:
            price = Decimal(str(raw_price))
        except Exception:  # noqa: BLE001 - defensive on malformed gamma payloads
            continue
        if price.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN) == Decimal("1"):
            outcome = (
                market.outcomes[idx] if idx < len(market.outcomes) else None
            )
            return True, outcome, idx
    return True, None, None  # closed but no winning leg observed (still resolved)


def normalize_market(market: GammaMarket) -> dict[str, Any]:
    """GammaMarket -> markets row (idempotency = condition_id, DO UPDATE)."""
    resolved, resolution_outcome, resolution_index = _resolution(market)
    return {
        "condition_id": market.condition_id,
        "question": _empty_to_none(market.question),
        "slug": _empty_to_none(market.slug),
        "neg_risk": market.neg_risk,
        "active": market.active,
        "closed": market.closed,
        "end_date": _empty_to_none(market.end_date),
        "resolved": resolved,
        "resolution_outcome": resolution_outcome,
        "resolution_index": resolution_index,
        "raw": _jsonable(market),
    }


def normalize_market_tokens(market: GammaMarket) -> list[dict[str, Any]]:
    """GammaMarket -> market_tokens rows (one per clobTokenId; key = token_id)."""
    rows: list[dict[str, Any]] = []
    for idx, token_id in enumerate(market.clob_token_ids):
        if not token_id:
            continue
        outcome = market.outcomes[idx] if idx < len(market.outcomes) else None
        last_price: str | None = None
        if idx < len(market.outcome_prices):
            try:
                last_price = _dec_str(Decimal(str(market.outcome_prices[idx])))
            except Exception:  # noqa: BLE001
                last_price = None
        rows.append(
            {
                "token_id": token_id,
                "condition_id": market.condition_id,
                "outcome": outcome,
                "outcome_index": idx,
                "last_price": last_price,
            }
        )
    return rows


# ---------------------------------------------------------------------------
#  positions  (current snapshot, full-refresh; key = token_id)
# ---------------------------------------------------------------------------


def normalize_position(
    position: Position,
    *,
    as_of: str | None = None,
    sync_run_id: str | None = None,
) -> dict[str, Any]:
    """Position -> positions row (idempotency = token_id; is_open stamped true)."""
    row: dict[str, Any] = {
        "token_id": position.asset,
        "condition_id": _empty_to_none(position.condition_id),
        "outcome": _empty_to_none(position.outcome),
        "outcome_index": position.outcome_index,
        "size": _dec_str(position.size),
        "avg_price": _dec_str(position.avg_price),
        "cur_price": _dec_str(position.cur_price),
        "initial_value": _dec_str(position.initial_value),
        "current_value": _dec_str(position.current_value),
        "cash_pnl": _dec_str(position.cash_pnl),
        "percent_pnl": _dec_str(position.percent_pnl),
        "realized_pnl": _dec_str(position.realized_pnl),
        "percent_realized_pnl": _dec_str(position.percent_realized_pnl),
        "total_bought": _dec_str(position.total_bought),
        "redeemable": position.redeemable,
        "mergeable": position.mergeable,
        "negative_risk": position.negative_risk,
        "opposite_asset": _empty_to_none(position.opposite_asset),
        "opposite_outcome": _empty_to_none(position.opposite_outcome),
        "title": _empty_to_none(position.title),
        "slug": _empty_to_none(position.slug),
        "event_id": _empty_to_none(position.event_id),
        "event_slug": _empty_to_none(position.event_slug),
        "end_date": _empty_to_none(position.end_date),
        "is_open": True,
        "raw": _jsonable(position),
        "sync_run_id": sync_run_id,
    }
    if as_of is not None:
        row["as_of"] = as_of
    return row

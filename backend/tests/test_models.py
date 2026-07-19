"""Model parsing tests against the verified fixture shapes."""

from __future__ import annotations

from datetime import UTC
from decimal import Decimal

import pytest
from pydantic import ValidationError

from elvpm_backend.polymarket.models import (
    ActivityEvent,
    ActivityKind,
    ActivityParseError,
    ClobTrade,
    ClosedPosition,
    GammaMarket,
    Position,
    PricePoint,
    Side,
    UsdcTransfer,
    ValueResp,
    parse_activity_event,
)
from tests.conftest import load_fixture


def test_position_parses_full_payload_as_decimal():
    pos = Position.model_validate(load_fixture("positions.json")[0])
    assert pos.asset == "98995001883"
    assert pos.size == Decimal("11.36")
    assert isinstance(pos.size, Decimal)
    assert pos.avg_price == Decimal("0.064")
    assert pos.negative_risk is True
    assert pos.event_slug == "ballon-dor-2026"


def test_closed_position_timestamp_is_utc_seconds():
    cp = ClosedPosition.model_validate(load_fixture("closed_positions.json")[0])
    assert cp.realized_pnl == Decimal("509.26")
    assert cp.timestamp is not None
    assert cp.timestamp.tzinfo == UTC
    assert cp.timestamp.year == 2026


def test_activity_taxonomy_and_units():
    rows = [ActivityEvent.model_validate(r) for r in load_fixture("activity.json")]
    kinds = [r.type for r in rows]
    assert ActivityKind.TRADE in kinds
    assert ActivityKind.REDEEM in kinds
    assert ActivityKind.YIELD in kinds
    assert ActivityKind.MAKER_REBATE in kinds
    assert ActivityKind.TAKER_REBATE in kinds
    assert ActivityKind.REWARD in kinds

    buy = rows[0]
    assert buy.side == Side.BUY
    # usdcSize == size * price (verified identity), plain decimals (no 1e6).
    assert buy.usdc_size == Decimal("0.72704")
    assert buy.size * buy.price == buy.usdc_size

    redeem = next(r for r in rows if r.type == ActivityKind.REDEEM)
    assert redeem.side is None  # side="" -> None
    assert redeem.asset == ""
    assert redeem.outcome_index == 999
    assert redeem.size == redeem.usdc_size == Decimal("925.925923")


def test_taker_rebate_parses_as_incentive_income_shape():
    """TAKER_REBATE is a positive, asset-less, market-less cash inflow.

    Verified against the live account (2026-07-18): the sole TAKER_REBATE row
    carries usdcSize=+10 with asset=""/conditionId=""/outcomeIndex=999, and its
    tx pays exactly +10 pUSD to the funder — i.e. structurally identical to
    MAKER_REBATE, NOT a negative fee.
    """
    rows = [ActivityEvent.model_validate(r) for r in load_fixture("activity.json")]
    rebate = next(r for r in rows if r.type == ActivityKind.TAKER_REBATE)
    maker = next(r for r in rows if r.type == ActivityKind.MAKER_REBATE)

    assert rebate.usdc_size > 0  # cash INFLOW, not a fee
    assert rebate.size == rebate.usdc_size
    # Same shape as the already-verified incentive-income type.
    assert (rebate.asset, rebate.condition_id) == (maker.asset, maker.condition_id) == ("", "")
    assert rebate.side is maker.side is None
    assert rebate.price == maker.price == Decimal("0")
    assert rebate.outcome_index == maker.outcome_index == 999


def test_parse_activity_event_names_unknown_type_and_event():
    """An unrecognized type must HARD-FAIL, naming the type + event identity."""
    row = {
        "timestamp": 1782100001,
        "type": "SOME_BRAND_NEW_TYPE",
        "conditionId": "",
        "asset": "",
        "side": "",
        "size": 3,
        "usdcSize": 3,
        "price": 0,
        "outcomeIndex": 999,
        "transactionHash": "0xnewtype01",
    }
    with pytest.raises(ActivityParseError) as excinfo:
        parse_activity_event(row)

    message = str(excinfo.value)
    assert "SOME_BRAND_NEW_TYPE" in message  # names the offending type
    assert "0xnewtype01" in message  # names the offending event
    assert "1782100001" in message
    # The original pydantic failure is preserved as the cause.
    assert isinstance(excinfo.value.__cause__, ValidationError)


def test_parse_activity_event_rejects_malformed_known_type():
    """A non-`type` validation failure still raises (never silently dropped)."""
    with pytest.raises(ActivityParseError) as excinfo:
        parse_activity_event({"type": "TRADE", "transactionHash": "0xbad"})  # no timestamp
    assert "TRADE" in str(excinfo.value)
    assert "0xbad" in str(excinfo.value)


def test_parse_activity_event_accepts_every_verified_type():
    rows = load_fixture("activity.json")
    assert [parse_activity_event(r).type.value for r in rows] == [r["type"] for r in rows]


def test_value_resp():
    vr = ValueResp.model_validate(load_fixture("value.json")[0])
    assert vr.value == Decimal("1450.20")
    assert isinstance(vr.value, Decimal)


def test_clob_trade_string_sizes_to_decimal():
    trade = ClobTrade.model_validate(load_fixture("clob_trades.json")["data"][0])
    assert trade.size == Decimal("11.36")
    assert trade.price == Decimal("0.064")
    assert isinstance(trade.size, Decimal)
    assert trade.fee_rate_bps == Decimal("0")
    assert trade.market == "0x26f4521b"  # conditionId
    assert trade.asset_id == "98995001883"  # tokenId
    assert trade.side == Side.BUY
    assert trade.match_time is not None and trade.match_time.tzinfo == UTC


def test_price_point():
    pts = [PricePoint.model_validate(p) for p in load_fixture("prices_history.json")["history"]]
    assert len(pts) == 3
    assert pts[1].p == Decimal("0.064")
    assert pts[0].t.tzinfo == UTC


def test_gamma_market_json_string_arrays_parsed():
    m = GammaMarket.model_validate(load_fixture("gamma_markets.json")[0])
    assert m.outcomes == ["Yes", "No"]
    assert m.outcome_prices == ["1", "0"]  # winning-outcome signal
    assert m.clob_token_ids == ["55512340669", "55512340670"]
    assert m.closed is True
    assert m.neg_risk is True
    assert m.condition_id == "0x9ad70669"


def test_usdc_transfer_micros_to_usdc():
    rows = load_fixture("polygonscan_tokentx.json")["result"]
    transfers = [UsdcTransfer.model_validate(r) for r in rows]
    assert transfers[0].value_usdc == Decimal("1000")  # 1e9 micros / 1e6
    assert transfers[0].from_address == "0xexternalwallet"
    assert transfers[0].to_address == "0xf5fdDBCe123348"
    assert transfers[0].timestamp.tzinfo == UTC
    assert transfers[1].value_usdc == Decimal("250")

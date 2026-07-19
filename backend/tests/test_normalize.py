"""normalize.py — event_key golden + re-sync byte-stability + row mapping."""

from __future__ import annotations

from decimal import Decimal

import pytest

from elvpm_backend.ingest import normalize
from elvpm_backend.ingest.normalize import (
    classify_cash_flows,
    compute_event_key,
    event_key_for,
    normalize_activity_event,
    normalize_fill,
    normalize_market,
    normalize_market_tokens,
    normalize_position,
    normalize_usdc_transfer,
)
from elvpm_backend.polymarket.models import (
    ActivityEvent,
    ClobTrade,
    GammaMarket,
    Position,
    UsdcTransfer,
)
from tests.conftest import TEST_FUNDER, load_fixture

# Pinned digests (spec §4.12 canonicalization). If the canonicalizer changes,
# these MUST be reviewed deliberately — a silent drift would split dedup keys.
TRADE_BUY_KEY = "902858aa6921cfc551552800a71a63818f1ae9b5c62b00a3ec4764bb845dfa14"
REDEEM_KEY = "11f5fb43ab6fde9310b5b0315570cfbfdb89ba72c5f3404b6767f3d17fff5fbf"


# --- event_key golden --------------------------------------------------------


def test_event_key_golden_trade_buy():
    key = compute_event_key(
        wallet=TEST_FUNDER,
        ts=1782465278,
        event_type="TRADE",
        condition_id="0x26f4521b",
        asset="98995001883",
        side="BUY",
        size=Decimal("11.36"),
        price=Decimal("0.064"),
        usdc_size=Decimal("0.72704"),
        outcome_index=0,
        transaction_hash="0x248dc83d",
    )
    assert key == TRADE_BUY_KEY


def test_event_key_golden_redeem_uses_null_sentinels():
    # REDEEM: empty asset + empty side serialize to the 0x00 sentinel, not "".
    key = compute_event_key(
        wallet=TEST_FUNDER,
        ts=1782447043,
        event_type="REDEEM",
        condition_id="0x9ad70669",
        asset="",
        side=None,
        size=Decimal("925.925923"),
        price=Decimal("0"),
        usdc_size=Decimal("925.925923"),
        outcome_index=999,
        transaction_hash="0x9ad7redeem",
    )
    assert key == REDEEM_KEY


def test_empty_asset_is_distinct_from_empty_string_field_via_sentinel():
    # The 0x00 sentinel means an empty asset cannot collide with a literal "".
    with_empty = compute_event_key(
        wallet="w", ts=1, event_type="REDEEM", condition_id="c", asset="",
        side=None, size=Decimal("0"), price=Decimal("0"), usdc_size=Decimal("0"),
        outcome_index=999, transaction_hash="t",
    )
    with_value = compute_event_key(
        wallet="w", ts=1, event_type="REDEEM", condition_id="c", asset="0x00literal",
        side=None, size=Decimal("0"), price=Decimal("0"), usdc_size=Decimal("0"),
        outcome_index=999, transaction_hash="t",
    )
    assert with_empty != with_value


# --- re-sync byte-stability (cosmetic drift -> identical key) ----------------


def test_event_key_stable_under_cosmetic_drift():
    """Trailing zeros, float-vs-string, None<->"", hash case all canonicalize equal."""
    verbatim = {
        "timestamp": 1782465278,
        "type": "TRADE",
        "side": "BUY",
        "conditionId": "0x26f4521b",
        "asset": "98995001883",
        "size": 11.36,
        "price": 0.064,
        "usdcSize": 0.72704,
        "outcomeIndex": 0,
        "transactionHash": "0x248dc83d",
    }
    drifted = {
        "timestamp": "1782465278",          # string vs int
        "type": "TRADE",
        "side": "BUY",
        "conditionId": "0x26f4521b",
        "asset": "98995001883",
        "size": "11.36000000",              # trailing zeros
        "price": "0.0640",                  # trailing zero
        "usdcSize": "0.727040",             # trailing zero
        "outcomeIndex": 0,
        "transactionHash": "0x248DC83D",    # uppercase hash
    }
    a = event_key_for(ActivityEvent.model_validate(verbatim), wallet=TEST_FUNDER)
    b = event_key_for(ActivityEvent.model_validate(drifted), wallet=TEST_FUNDER.upper())
    assert a == b == TRADE_BUY_KEY


def test_all_fixture_events_produce_unique_keys():
    events = [ActivityEvent.model_validate(e) for e in load_fixture("activity.json")]
    keys = [event_key_for(e, wallet=TEST_FUNDER) for e in events]
    assert len(set(keys)) == len(keys) == len(events)


# --- activity row mapping ----------------------------------------------------


def test_normalize_activity_event_row_shape():
    event = ActivityEvent.model_validate(load_fixture("activity.json")[0])
    row = normalize_activity_event(event, wallet=TEST_FUNDER, sync_run_id="run-1")
    assert row["event_key"] == TRADE_BUY_KEY
    assert row["wallet"] == TEST_FUNDER
    assert row["event_type"] == "TRADE"
    assert row["side"] == "BUY"
    assert row["size"] == "11.36"
    assert row["sync_run_id"] == "run-1"
    assert isinstance(row["raw"], dict)


def test_normalize_redeem_empty_fields_become_none():
    redeem = ActivityEvent.model_validate(load_fixture("activity.json")[2])
    row = normalize_activity_event(redeem, wallet=TEST_FUNDER)
    assert row["asset"] is None       # "" -> None
    assert row["side"] is None         # "" -> None
    assert row["outcome_index"] == 999


# --- fills (CLOB-only) -------------------------------------------------------


def test_normalize_fill_is_clob_sourced_with_computed_usdc():
    trade = ClobTrade.model_validate(load_fixture("clob_trades.json")["data"][0])
    row = normalize_fill(trade, funder=TEST_FUNDER)
    assert row["source"] == "clob"             # CHECK(source='clob') invariant
    assert row["dedup_key"] == "trade-0001"
    assert row["clob_trade_id"] == "trade-0001"
    assert row["usdc_amount"] == "0.72704"     # 11.36 * 0.064
    assert row["fee"] == "0E-8" or Decimal(row["fee"]) == 0
    assert row["trader_side"] == "maker"       # maker_address == funder


def test_normalize_fill_requires_a_timestamp():
    # fills.ts is NOT NULL: a trade with neither match_time nor last_update must raise
    # a clear error here, never emit ts=None for the DB to choke on.
    trade = ClobTrade.model_validate(load_fixture("clob_trades.json")["data"][0])
    trade = trade.model_copy(update={"match_time": None, "last_update": None})
    with pytest.raises(ValueError, match="match_time"):
        normalize_fill(trade, funder=TEST_FUNDER)


def test_normalize_fill_falls_back_to_last_update():
    # match_time missing but last_update present → ts is populated from last_update.
    trade = ClobTrade.model_validate(load_fixture("clob_trades.json")["data"][0])
    trade = trade.model_copy(update={"match_time": None})
    row = normalize_fill(trade, funder=TEST_FUNDER)
    assert row["ts"] is not None


# --- usdc_transfers + cash_flow classification -------------------------------


def test_normalize_usdc_transfer_key():
    tr = UsdcTransfer.model_validate(load_fixture("polygonscan_tokentx.json")["result"][0])
    row = normalize_usdc_transfer(tr)
    assert row["transfer_key"] == "0xdeposit01:12"
    assert row["value_usdc"] == "1000.000000" or Decimal(row["value_usdc"]) == Decimal("1000")


def test_classify_cash_flows_signs_deposit_and_withdrawal():
    transfers = [
        UsdcTransfer.model_validate(r)
        for r in load_fixture("polygonscan_tokentx.json")["result"]
    ]
    flows = classify_cash_flows(transfers, funder=TEST_FUNDER, internal_tx_hashes=set())
    by_hash = {f["transaction_hash"]: f for f in flows}
    assert by_hash["0xdeposit01"]["kind"] == "DEPOSIT"
    assert Decimal(by_hash["0xdeposit01"]["amount"]) == Decimal("1000")
    assert by_hash["0xwithdraw01"]["kind"] == "WITHDRAWAL"
    assert Decimal(by_hash["0xwithdraw01"]["amount"]) == Decimal("-250")


def test_classify_cash_flows_drops_internal_settlement_legs():
    transfers = [
        UsdcTransfer.model_validate(r)
        for r in load_fixture("polygonscan_tokentx.json")["result"]
    ]
    # Mark the deposit's tx hash as an internal activity tx -> excluded as a flow.
    flows = classify_cash_flows(
        transfers, funder=TEST_FUNDER, internal_tx_hashes={"0xdeposit01"}
    )
    assert all(f["transaction_hash"] != "0xdeposit01" for f in flows)
    assert len(flows) == 1


def test_classify_cash_flows_drops_known_contract_counterparty():
    raw = load_fixture("polygonscan_tokentx.json")["result"][0]
    raw = {**raw, "from": next(iter(normalize.KNOWN_CONTRACTS))}
    flows = classify_cash_flows(
        [UsdcTransfer.model_validate(raw)], funder=TEST_FUNDER, internal_tx_hashes=set()
    )
    assert flows == []


# --- markets / market_tokens -------------------------------------------------


def test_normalize_market_resolution_from_outcome_prices():
    market = GammaMarket.model_validate(load_fixture("gamma_markets.json")[0])
    row = normalize_market(market)
    assert row["condition_id"] == "0x9ad70669"
    assert row["closed"] is True
    assert row["resolved"] is True
    assert row["resolution_index"] == 0          # outcomePrices ["1","0"] -> index 0 wins
    assert row["resolution_outcome"] == "Yes"
    assert row["neg_risk"] is True


def test_normalize_market_tokens_pairs_outcomes():
    market = GammaMarket.model_validate(load_fixture("gamma_markets.json")[0])
    tokens = normalize_market_tokens(market)
    assert [t["token_id"] for t in tokens] == ["55512340669", "55512340670"]
    assert tokens[0]["outcome"] == "Yes"
    assert tokens[0]["outcome_index"] == 0
    assert tokens[0]["last_price"] == "1"
    assert tokens[0]["condition_id"] == "0x9ad70669"


# --- positions ---------------------------------------------------------------


def test_normalize_position_is_open_and_token_key():
    position = Position.model_validate(load_fixture("positions.json")[0])
    row = normalize_position(position, as_of="2026-06-26T00:00:00+00:00", sync_run_id="r")
    assert row["token_id"] == "98995001883"
    assert row["is_open"] is True
    assert row["size"] == "11.36"
    assert row["negative_risk"] is True
    assert row["as_of"] == "2026-06-26T00:00:00+00:00"

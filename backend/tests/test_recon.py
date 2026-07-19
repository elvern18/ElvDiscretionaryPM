"""Recon engine tests (spec §4): golden equity/realized/return sequences, the
per-event conservation invariant, R6 identity, WAC correctness, event ordering,
REDEEM payout, resolution marking, loser write-off, and r_d NULL handling.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from elvpm_backend.polymarket.models import (
    ActivityEvent,
    GammaMarket,
    Position,
    Side,
    parse_activity_event,
)
from elvpm_backend.recon import (
    ConservationError,
    Event,
    EventType,
    Flow,
    Leg,
    PositionOracle,
    Resolution,
    build_events,
    modified_dietz,
    positions_oracle_from_models,
    resolutions_from_markets,
    run_recon,
    to_daily_equity_rows,
    to_lifecycle_rows,
)
from elvpm_backend.recon.equity import EquityPoint, compute_returns, flow_day_map
from elvpm_backend.recon.events import combine_stream, event_sort_key
from elvpm_backend.recon.replay import _assert_conservation

D = Decimal


def dt(y: int, m: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


def buy(ts, tx, condition, token, size, price, oi=0, fee="0") -> Event:
    return Event(
        ts=ts, type=EventType.TRADE, tx=tx, condition=condition,
        legs=[Leg(token=token, outcome_index=oi, side=Side.BUY, size=D(size),
                  usdc=D(size) * D(price), price=D(price), fee=D(fee))],
    )


def sell(ts, tx, condition, token, size, price, oi=0, fee="0") -> Event:
    return Event(
        ts=ts, type=EventType.TRADE, tx=tx, condition=condition,
        legs=[Leg(token=token, outcome_index=oi, side=Side.SELL, size=D(size),
                  usdc=D(size) * D(price), price=D(price), fee=D(fee))],
    )


def redeem(ts, tx, condition, payout) -> Event:
    return Event(ts=ts, type=EventType.REDEEM, tx=tx, condition=condition,
                 legs=[Leg(token="", usdc=D(payout))])


def income(ts, tx, kind: EventType, amount) -> Event:
    return Event(ts=ts, type=kind, tx=tx, condition=None,
                 legs=[Leg(token="", usdc=D(amount))])


def by_day(points: list[EquityPoint]) -> dict:
    return {p.day.isoformat(): p for p in points}


# --- GOLDEN: WAC + equity + return single token ------------------------------


def _scenario_a() -> dict:
    """deposit 1000; buy 100@.40; buy 100@.60; sell 100@.70; open 100 @ avg .50."""
    events = [
        buy(dt(2025, 1, 1, 13), "0xb1", "C1", "T1", "100", "0.40"),
        buy(dt(2025, 1, 2, 13), "0xb2", "C1", "T1", "100", "0.60"),
        sell(dt(2025, 1, 3, 13), "0xs1", "C1", "T1", "100", "0.70"),
    ]
    flows = [Flow(dt(2025, 1, 1, 12), D("1000"), "0xdep")]
    prices = {
        "T1": [
            (dt(2025, 1, 1, 12), D("0.40")),
            (dt(2025, 1, 2, 12), D("0.60")),
            (dt(2025, 1, 3, 12), D("0.70")),
            (dt(2025, 1, 4, 12), D("0.80")),
        ]
    }
    return {"events": events, "flows": flows, "price_series": prices,
            "as_of": dt(2025, 1, 4, 23, 59)}


def test_golden_equity_realized_unrealized_series():
    result = run_recon(**_scenario_a())
    pts = by_day(result.points)
    assert pts["2025-01-01"].equity == D("1000")
    assert pts["2025-01-02"].equity == D("1020")
    assert pts["2025-01-03"].equity == D("1040")
    assert pts["2025-01-04"].equity == D("1050")
    # realized booked only on the SELL day (WAC: 70 - 100*(100/200) = 20)
    assert pts["2025-01-02"].realized_cum == D("0")
    assert pts["2025-01-03"].realized_cum == D("20")
    assert pts["2025-01-04"].realized_cum == D("20")
    # unrealized = qty*(mark - avg_cost)
    assert pts["2025-01-02"].unrealized == D("20")  # 200*(.60-.50)
    assert pts["2025-01-04"].unrealized == D("30")  # 100*(.80-.50)


def test_golden_daily_and_cum_return():
    result = run_recon(**_scenario_a())
    pts = by_day(result.points)
    # genesis funded day: r=(1000-0-1000)/(0+.5*1000)=0
    assert pts["2025-01-01"].daily_return == D("0")
    # day2: (1020-1000)/1000 = 0.02 exactly
    assert pts["2025-01-02"].daily_return == D("0.02")
    assert pts["2025-01-02"].cum_return == D("0.02")
    # cum_return is the geometric chain of defined days
    chain = (D("1") + pts["2025-01-03"].daily_return) * (D("1") + pts["2025-01-02"].daily_return)
    assert abs(pts["2025-01-03"].cum_return - (chain - D("1"))) < D("1e-12")


def test_golden_wac_state():
    result = run_recon(**_scenario_a())
    assert result.state.avg_cost("T1") == D("0.5")
    assert result.state.pos["T1"].qty == D("100")
    assert result.state.realized_cum == D("20")
    assert result.state.cash == D("970")  # 1000 - 40 - 60 + 70


# --- GOLDEN: drawdown / underwater curve (§5.3) ------------------------------


def test_golden_drawdown_underwater_series():
    """Hand-computed underwater curve on the flow-adjusted return index (§5.3).

    deposit 1000; buy 1000@.50 (cost 500). Marks .50/.75/.50/.625 →
    equity 1000/1250/1000/1125 → r_d 0/.25/−.2/.125 → cum_factor 1/1.25/1.0/1.125
    against peak 1.25 → drawdown 0/0/−.2/−.1. MaxDD = −.2.
    """
    events = [buy(dt(2025, 1, 1, 12), "0xb", "C", "T", "1000", "0.50")]
    flows = [Flow(dt(2025, 1, 1, 11), D("1000"), "0xdep")]
    prices = {
        "T": [
            (dt(2025, 1, 1, 12), D("0.50")),
            (dt(2025, 1, 2, 12), D("0.75")),
            (dt(2025, 1, 3, 12), D("0.50")),
            (dt(2025, 1, 4, 12), D("0.625")),
        ]
    }
    result = run_recon(events=events, flows=flows, price_series=prices,
                       as_of=dt(2025, 1, 4, 23, 59))
    pts = by_day(result.points)
    assert pts["2025-01-01"].equity == D("1000")
    assert pts["2025-01-02"].equity == D("1250")
    assert pts["2025-01-03"].equity == D("1000")
    assert pts["2025-01-04"].equity == D("1125")
    assert pts["2025-01-02"].daily_return == D("0.25")
    assert pts["2025-01-03"].daily_return == D("-0.2")
    assert pts["2025-01-04"].daily_return == D("0.125")
    # exact underwater curve
    assert pts["2025-01-01"].drawdown == D("0")
    assert pts["2025-01-02"].drawdown == D("0")
    assert pts["2025-01-03"].drawdown == D("-0.2")
    assert pts["2025-01-04"].drawdown == D("-0.1")
    assert min(p.drawdown for p in result.points) == D("-0.2")  # MaxDD


# --- GOLDEN: Modified-Dietz intraday flow weight (§4.9) -----------------------


def test_golden_modified_dietz_intraday_flow_weight():
    """w is the flow-magnitude-weighted fraction of the day the flow was present,
    from the actual Polygonscan time — NOT a flat 0.5 (§4.9).

    Deposit 1000 at 06:00 → w = (86400−21600)/86400 = 0.75. Buy 1000@.50, mark .575 →
    equity 1075 → r_d = (1075−1000)/(0+.75·1000) = 75/750 = 0.10 (would be 0.15 if w=.5).
    """
    flows = [Flow(dt(2025, 1, 1, 6), D("1000"), "0xdep")]
    assert flow_day_map(flows)[dt(2025, 1, 1).date()][1] == D("0.75")  # weight w
    events = [buy(dt(2025, 1, 1, 8), "0xb", "C", "T", "1000", "0.50")]
    prices = {"T": [(dt(2025, 1, 1, 12), D("0.575"))]}
    result = run_recon(events=events, flows=flows, price_series=prices,
                       as_of=dt(2025, 1, 1, 23, 59))
    pt = by_day(result.points)["2025-01-01"]
    assert pt.equity == D("1075")
    assert pt.daily_return == D("0.10")  # confirms w=0.75 (0.15 if w were 0.5)


# --- WAC order-invariance of lifetime realized -------------------------------


def test_wac_lifetime_realized_is_order_invariant():
    forward = [
        buy(dt(2025, 1, 1), "0x1", "C", "T", "100", "0.40"),
        buy(dt(2025, 1, 2), "0x2", "C", "T", "100", "0.60"),
        sell(dt(2025, 1, 3), "0x3", "C", "T", "200", "0.70"),
    ]
    reverse = [
        buy(dt(2025, 1, 1), "0x1", "C", "T", "100", "0.60"),
        buy(dt(2025, 1, 2), "0x2", "C", "T", "100", "0.40"),
        sell(dt(2025, 1, 3), "0x3", "C", "T", "200", "0.70"),
    ]
    r1 = run_recon(events=forward, as_of=dt(2025, 1, 3, 23, 59))
    r2 = run_recon(events=reverse, as_of=dt(2025, 1, 3, 23, 59))
    # lifetime realized = 200*.70 - (40+60) = 40 either way
    assert r1.state.realized_cum == D("40")
    assert r2.state.realized_cum == D("40")
    assert r1.state.pos["T"].qty == D("0")


# --- per-event conservation invariant + R6 -----------------------------------


def test_conservation_invariant_holds_on_mixed_stream():
    events = [
        buy(dt(2025, 1, 1, 10), "0xb", "C1", "Tw", "100", "0.30"),
        buy(dt(2025, 1, 1, 11), "0xb", "C1", "Tl", "50", "0.20", oi=1),
        income(dt(2025, 1, 2), "0xy", EventType.YIELD, "5"),
        sell(dt(2025, 1, 2, 12), "0xs", "C1", "Tw", "40", "0.50"),
        redeem(dt(2025, 1, 3, 12), "0xr", "C1", "60"),
    ]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C1": Resolution("C1", dt(2025, 1, 3), {"Tw": D("1"), "Tl": D("0")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 4))
    # R6 holds to the cent at EVERY point (exact in Decimal here).
    assert result.gates["R6"].passed is True
    assert result.gates["R6"].drift == D("0")


def test_r6_identity_exact_at_every_point():
    result = run_recon(**_scenario_a())
    for p in result.points:
        lhs = p.equity - p.flows_cum
        rhs = p.realized_cum + p.income_cum + p.unrealized
        assert lhs == rhs


def test_assert_conservation_raises_on_breach():
    ev = Event(ts=dt(2025, 1, 1), type=EventType.TRADE, tx="0x")
    # cash_delta != realized - cost_basis_delta + income + flow
    with pytest.raises(ConservationError):
        _assert_conservation(ev, D("5"), D("0"), D("0"), D("0"), D("0"))
    # exact match does not raise
    _assert_conservation(ev, D("-10"), D("0"), D("10"), D("0"), D("0"))


# --- REDEEM payout + winner/loser attribution --------------------------------


def test_redeem_disposes_condition_and_attributes_payout():
    events = [
        buy(dt(2025, 1, 1, 10), "0xb1", "C", "Tw", "100", "0.30"),
        buy(dt(2025, 1, 1, 11), "0xb2", "C", "Tl", "50", "0.20", oi=1),
        redeem(dt(2025, 1, 3, 12), "0xr", "C", "100"),
    ]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C": Resolution("C", dt(2025, 1, 3), {"Tw": D("1"), "Tl": D("0")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 3, 23, 59))
    # realized = payout - total_cost = 100 - (30+10) = 60
    assert result.state.realized_cum == D("60")
    assert result.state.pos["Tw"].qty == D("0")
    assert result.state.pos["Tl"].qty == D("0")
    end = by_day(result.points)["2025-01-03"]
    assert end.positions_value == D("0")
    assert end.cash == D("160")  # 100 - 30 - 10 + 100
    # per-token lifecycle realized attribution: winner +70, loser -10
    lcs = {lc.token_id: lc for lc in result.lifecycles}
    assert lcs["Tw"].realized_pnl == D("70")
    assert lcs["Tl"].realized_pnl == D("-10")
    assert lcs["Tw"].resolved_outcome == 1
    assert lcs["Tl"].resolved_outcome == 0
    assert lcs["Tw"].disposition == "REDEEMED"


# --- GOLDEN: multi-winner / void REDEEM conserves exactly --------------------


def test_redeem_multi_winner_void_conserves_and_realizes_correctly():
    """Degenerate resolution marking BOTH tokens winners (negRisk/void ambiguity).

    The OLD code credited the FULL payout to EACH winner → cash_delta != realized_delta
    → ConservationError that halted the sync. usdcSize is ground truth for cash, and
    condition realized = payout − Σ cost regardless of how many "winners" the map names.
    """
    events = [
        buy(dt(2025, 1, 1, 10), "0xb1", "C", "Ta", "100", "0.30"),  # cost 30
        buy(dt(2025, 1, 1, 11), "0xb2", "C", "Tb", "100", "0.20", oi=1),  # cost 20
        redeem(dt(2025, 1, 3, 12), "0xr", "C", "100"),  # actual cash received = 100
    ]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C": Resolution("C", dt(2025, 1, 3), {"Ta": D("1"), "Tb": D("1")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 3, 23, 59))
    # no ConservationError; condition realized = 100 − (30 + 20) = 50
    assert result.state.realized_cum == D("50")
    assert result.state.pos["Ta"].qty == D("0")
    assert result.state.pos["Tb"].qty == D("0")
    end = by_day(result.points)["2025-01-03"]
    assert end.cash == D("150")  # 100 − 30 − 20 + 100 (payout booked ONCE)
    assert end.positions_value == D("0")
    # per-token realized attribution SUMS to the condition realized (no double-count)
    lcs = {lc.token_id: lc for lc in result.lifecycles}
    assert lcs["Ta"].realized_pnl + lcs["Tb"].realized_pnl == D("50")
    # R6 identity exact at every point
    assert result.gates["R6"].passed is True
    assert result.gates["R6"].drift == D("0")


def test_redeem_void_refund_zero_winner_conserves():
    """Void / refund: resolution names NO winner (all payout 0) but a REDEEM still
    returns cash. usdcSize is ground truth; realized = payout − Σ cost (here a clean
    stake refund → 0). Exercises the zero-winner branch + exact conservation.
    """
    events = [
        buy(dt(2025, 1, 1, 10), "0xb1", "C", "Ta", "100", "0.30"),  # cost 30
        buy(dt(2025, 1, 1, 11), "0xb2", "C", "Tb", "100", "0.20", oi=1),  # cost 20
        redeem(dt(2025, 1, 3, 12), "0xr", "C", "50"),  # refunded stake = 50
    ]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C": Resolution("C", dt(2025, 1, 3), {"Ta": D("0"), "Tb": D("0")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 3, 23, 59))
    assert result.state.realized_cum == D("0")  # 50 − (30 + 20)
    assert result.state.pos["Ta"].qty == D("0")
    assert result.state.pos["Tb"].qty == D("0")
    end = by_day(result.points)["2025-01-03"]
    assert end.cash == D("100")  # 100 − 30 − 20 + 50
    lcs = {lc.token_id: lc for lc in result.lifecycles}
    assert lcs["Ta"].realized_pnl + lcs["Tb"].realized_pnl == D("0")
    assert result.gates["R6"].passed is True
    assert result.gates["R6"].drift == D("0")


def test_resolutions_from_markets_degenerate_prices_yield_no_double_winner():
    """gamma outcomePrices=["0.5","0.5"] must NOT classify both tokens as winners
    (the engine.py:179 root cause). round(0.5)=0 → zero winners, payout from usdcSize.
    """
    market = GammaMarket.model_validate(
        {"conditionId": "0xC", "closed": True, "endDate": "2025-01-02T00:00:00Z",
         "outcomes": '["Yes","No"]', "outcomePrices": '["0.5","0.5"]',
         "clobTokenIds": '["0xYes","0xNo"]'})
    resolutions = resolutions_from_markets([market])
    assert resolutions["0xC"].payout == {"0xYes": D("0"), "0xNo": D("0")}


# --- resolution marking override ---------------------------------------------


def test_resolution_payout_overrides_mark_for_held_winner():
    events = [buy(dt(2025, 1, 1, 10), "0xb", "C", "Tw", "100", "0.30")]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C": Resolution("C", dt(2025, 1, 2), {"Tw": D("1")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 3))
    pts = by_day(result.points)
    # day1: not resolved -> avg-cost fallback mark .30 -> mv 30
    assert pts["2025-01-01"].positions_value == D("30")
    assert pts["2025-01-01"].marking_fallback is True
    # day2: resolved -> payout override 1.0 -> mv 100, unrealized 70
    assert pts["2025-01-02"].positions_value == D("100")
    assert pts["2025-01-02"].unrealized == D("70")
    assert pts["2025-01-02"].marking_fallback is False


# --- loser write-off (no REDEEM) ---------------------------------------------


def test_loser_write_off_realizes_loss_without_redeem():
    events = [buy(dt(2025, 1, 1, 10), "0xb", "C2", "Tl", "100", "0.40")]
    flows = [Flow(dt(2025, 1, 1, 9), D("100"), "0xdep")]
    resolutions = {"C2": Resolution("C2", dt(2025, 1, 2), {"Tl": D("0"), "Tw": D("1")})}
    result = run_recon(events=events, flows=flows, resolutions=resolutions,
                       as_of=dt(2025, 1, 3))
    assert result.state.realized_cum == D("-40")
    assert result.state.pos["Tl"].qty == D("0")
    pts = by_day(result.points)
    assert pts["2025-01-02"].positions_value == D("0")
    assert pts["2025-01-02"].equity == D("60")  # cash only
    assert pts["2025-01-02"].realized_cum == D("-40")
    lc = next(lc for lc in result.lifecycles if lc.token_id == "Tl")
    assert lc.disposition == "WORTHLESS"
    assert lc.is_win is False
    assert lc.resolved_outcome == 0


# --- income is segregated (not realized, not flow) ---------------------------


def test_income_segregated_from_realized_and_flows():
    events = [
        income(dt(2025, 1, 1), "0xy", EventType.YIELD, "5"),
        income(dt(2025, 1, 1), "0xm", EventType.MAKER_REBATE, "1"),
        income(dt(2025, 1, 1), "0xt", EventType.TAKER_REBATE, "10"),
        income(dt(2025, 1, 2), "0xr", EventType.REWARD, "2"),
    ]
    flows = [Flow(dt(2025, 1, 1, 0, 1), D("100"), "0xdep")]
    result = run_recon(events=events, flows=flows, as_of=dt(2025, 1, 2, 23, 59))
    assert result.state.income_cum == D("18")
    assert result.state.realized_cum == D("0")
    assert result.state.flows_cum == D("100")
    assert result.state.cash == D("118")
    end = by_day(result.points)["2025-01-02"]
    assert end.income_cum == D("18")
    assert end.net_flow == D("0")  # day2 has no external flow


def test_taker_rebate_books_as_income_exactly_like_maker_rebate():
    """Regression (2026-07-18): data-api began emitting TAKER_REBATE.

    Verified live: it is a positive, asset-less, market-less cash inflow whose tx
    pays the funder exactly `usdcSize` in pUSD — identical to MAKER_REBATE. So it
    must move cash + income_cum ONLY: never realized PnL, never cost basis.
    """
    amount = D("10")
    taker = run_recon(
        events=[income(dt(2025, 1, 1), "0xt", EventType.TAKER_REBATE, amount)],
        as_of=dt(2025, 1, 1, 23, 59),
    )
    maker = run_recon(
        events=[income(dt(2025, 1, 1), "0xt", EventType.MAKER_REBATE, amount)],
        as_of=dt(2025, 1, 1, 23, 59),
    )

    assert taker.state.cash == amount
    assert taker.state.income_cum == amount
    assert taker.state.realized_cum == D("0")  # income is NOT trading PnL
    assert taker.state.total_cost() == D("0")  # no position/cost-basis effect
    assert taker.state.pos == {}

    # Byte-for-byte the same ledger effect as the verified MAKER_REBATE handler.
    (row,) = taker.state.ledger
    (maker_row,) = maker.state.ledger
    assert row.event_type == "TAKER_REBATE"
    assert row.cash_delta == amount
    assert row.income_cum == amount
    assert (row.realized_delta, row.cost_delta, row.dqty) == (D("0"), D("0"), D("0"))
    assert row.token is None
    assert (row.cash_delta, row.realized_delta, row.cost_delta, row.income_cum) == (
        maker_row.cash_delta,
        maker_row.realized_delta,
        maker_row.cost_delta,
        maker_row.income_cum,
    )


def test_taker_rebate_from_activity_payload_reaches_the_ledger():
    """End-to-end from the raw wire shape: parse -> build_events -> replay."""
    parsed = parse_activity_event(
        {
            "timestamp": 1783633330,
            "type": "TAKER_REBATE",
            "conditionId": "",
            "asset": "",
            "side": "",
            "size": 10,
            "usdcSize": 10,
            "price": 0,
            "outcomeIndex": 999,
            "transactionHash": "0xb507be36",
        }
    )
    result = run_recon(events=build_events([parsed]), as_of=dt(2026, 7, 18))
    assert result.state.cash == D("10")
    assert result.state.income_cum == D("10")
    assert result.state.realized_cum == D("0")
    (row,) = result.state.ledger
    assert row.event_type == "TAKER_REBATE"
    assert row.cash_delta == D("10")


# --- Modified-Dietz r_d NULL handling ----------------------------------------


def test_modified_dietz_null_on_genesis_and_dust_denominator():
    assert modified_dietz(D("0"), D("100"), D("0"), D("0.5")) is None  # genesis, no capital
    assert modified_dietz(D("0.005"), D("1"), D("0"), D("0.5")) is None  # dust denom
    # fund 1000 mid-day (w=.5), end 1010 -> (1010-0-1000)/(0+.5*1000) = 0.02
    assert modified_dietz(D("0"), D("1010"), D("1000"), D("0.5")) == D("0.02")
    assert modified_dietz(D("1000"), D("1020"), D("0"), D("0.5")) == D("0.02")


def test_cum_return_carries_forward_over_null_day():
    points = [
        EquityPoint(day=dt(2025, 1, 1).date(), end=dt(2025, 1, 1, 23, 59),
                    equity=D("0"), cash=D("0"), positions_value=D("0"),
                    realized_cum=D("0"), income_cum=D("0"), unrealized=D("0"),
                    flows_cum=D("0"), active_exposure=False),
        EquityPoint(day=dt(2025, 1, 2).date(), end=dt(2025, 1, 2, 23, 59),
                    equity=D("110"), cash=D("110"), positions_value=D("0"),
                    realized_cum=D("0"), income_cum=D("0"), unrealized=D("0"),
                    flows_cum=D("100"), active_exposure=True),
    ]
    flows = [Flow(dt(2025, 1, 2, 12), D("100"), "0xdep")]
    compute_returns(points, flows)
    assert points[0].daily_return is None  # genesis NULL
    assert points[0].cum_return == D("0")  # carried forward (factor 1)
    assert points[1].daily_return == D("0.2")  # (110-0-100)/(0+.5*100)
    assert points[1].cum_return == D("0.2")


# --- event ordering ----------------------------------------------------------


def test_same_ts_ordering_flow_before_trade_writeoff_last():
    ts = dt(2025, 1, 1, 12)
    trade = buy(ts, "0xt", "C", "T", "1", "0.5")
    flow = Flow(ts, D("100"), "0xf")
    resolutions = {"C": Resolution("C", ts, {"T": D("0")})}  # not redeemed -> write-off
    stream = combine_stream([trade], [flow], resolutions)
    kinds = [e.type for e in stream]
    assert kinds[0] == EventType.DEPOSIT  # phase 0
    assert kinds[1] == EventType.TRADE  # phase 1
    assert kinds[-1] == EventType.WRITE_OFF  # phase 2
    assert event_sort_key(stream[0])[1] < event_sort_key(stream[-1])[1]


# --- active-exposure universe ------------------------------------------------


def test_active_exposure_flagging():
    events = [
        buy(dt(2025, 1, 1, 12), "0xb", "C", "T", "100", "0.40"),
        sell(dt(2025, 1, 2, 12), "0xs", "C", "T", "100", "0.50"),
    ]
    flows = [Flow(dt(2025, 1, 1, 11), D("100"), "0xdep")]
    prices = {"T": [(dt(2025, 1, 1, 12), D("0.40")), (dt(2025, 1, 2, 12), D("0.50"))]}
    result = run_recon(events=events, flows=flows, price_series=prices,
                       as_of=dt(2025, 1, 4))
    pts = by_day(result.points)
    assert pts["2025-01-01"].active_exposure is True  # trade + held
    assert pts["2025-01-02"].active_exposure is True  # trade landed (then flat)
    assert pts["2025-01-03"].active_exposure is False  # idle, flat cash
    assert pts["2025-01-04"].active_exposure is False


# --- reconciliation gates ----------------------------------------------------


def test_gates_pass_with_matching_oracles():
    scenario = _scenario_a()
    result = run_recon(
        **scenario,
        positions={"T1": PositionOracle(size=D("100"), avg_price=D("0.5"),
                                        realized_pnl=D("20"))},
        value=D("1050"),
        chain_balance=D("970"),
        realized_pnl_total=D("20"),
    )
    for gate in ("R1", "R2", "R3", "R4", "R5", "R6"):
        assert result.gates[gate].passed is True, gate
    assert result.gates["R1"].drift == D("0")


def test_gate_r1_breach_reported():
    scenario = _scenario_a()
    result = run_recon(
        **scenario,
        positions={"T1": PositionOracle(size=D("99"), avg_price=D("0.5"))},
    )
    r1 = result.gates["R1"]
    assert r1.passed is False
    assert r1.drift == D("1")
    assert r1.breaches and r1.breaches[0].startswith("T1:")
    assert "R1" in result.breaches()


def test_gates_skipped_without_oracles():
    result = run_recon(**_scenario_a())
    assert result.gates["R1"].passed is None
    assert result.gates["R5"].passed is None
    assert result.gates["R6"].passed is True  # self-check always runs


# --- fee folding (robust if fees ever appear) --------------------------------


def test_fee_folds_into_one_side_and_conservation_holds():
    events = [
        buy(dt(2025, 1, 1, 12), "0xb", "C", "T", "100", "0.50"),
        sell(dt(2025, 1, 2, 12), "0xs", "C", "T", "100", "0.60"),
    ]
    flows = [Flow(dt(2025, 1, 1, 11), D("100"), "0xdep")]
    fee_by_key = {("0xb", "T", "BUY"): D("2"), ("0xs", "T", "SELL"): D("1")}
    result = run_recon(events=events, flows=flows, fee_by_key=fee_by_key,
                       as_of=dt(2025, 1, 2, 23, 59))
    # BUY cost = 50 + 2 = 52; SELL proceeds = 60 - 1 = 59; realized = 59 - 52 = 7
    assert result.state.realized_cum == D("7")
    assert result.state.cash == D("100") - D("52") + D("59")
    assert result.gates["R6"].passed is True


# --- adapters from verified models -------------------------------------------


def test_build_events_groups_and_orders_from_activity_models():
    rows = [
        ActivityEvent.model_validate(
            {"timestamp": 1735732800, "type": "TRADE", "side": "BUY",
             "conditionId": "0xC", "asset": "0xT", "size": "10", "price": "0.4",
             "usdcSize": "4", "outcomeIndex": 0, "transactionHash": "0xtx1"}),
        ActivityEvent.model_validate(
            {"timestamp": 1735646400, "type": "YIELD", "size": "5",
             "usdcSize": "5", "outcomeIndex": 999, "transactionHash": "0xtx0"}),
    ]
    events = build_events(rows)
    assert [e.type for e in events] == [EventType.YIELD, EventType.TRADE]  # ts order


def test_resolutions_and_positions_adapters_from_models():
    market = GammaMarket.model_validate(
        {"conditionId": "0xC", "closed": True, "endDate": "2025-01-02T00:00:00Z",
         "outcomes": '["Yes","No"]', "outcomePrices": '["1","0"]',
         "clobTokenIds": '["0xYes","0xNo"]'})
    resolutions = resolutions_from_markets([market])
    assert resolutions["0xC"].payout == {"0xYes": D("1"), "0xNo": D("0")}

    pos = Position.model_validate(
        {"asset": "0xYes", "conditionId": "0xC", "size": "100",
         "avgPrice": "0.30", "realizedPnl": "5"})
    oracle = positions_oracle_from_models([pos])
    assert oracle["0xYes"].size == D("100")
    assert oracle["0xYes"].avg_price == D("0.30")


# --- persistence-boundary row builders ---------------------------------------


def test_daily_equity_rows_quantized_at_boundary():
    result = run_recon(**_scenario_a())
    rows = to_daily_equity_rows(result.points)
    last = rows[-1]
    assert last["day"] == "2025-01-04"
    assert last["equity"] == "1050.000000"  # NUMERIC(_,6), plain string
    assert last["realized_pnl"] == "20.000000"
    assert last["is_active_exposure"] is True  # 100 shares still held (held exposure)
    assert "sync_run_id" not in last  # no such column on daily_equity


def test_lifecycle_rows_quantized_at_boundary():
    result = run_recon(**_scenario_a())
    rows = to_lifecycle_rows(result.lifecycles)
    row = next(r for r in rows if r["token_id"] == "T1")
    assert row["lifecycle_index"] == 0
    assert row["status"] == "open"
    assert row["qty_opened"] == "200.00000000"  # NUMERIC(_,8)
    assert row["realized_pnl"] == "20.000000"
    assert row["avg_entry_price"] == "0.500000"


def test_empty_stream_produces_empty_result():
    result = run_recon(events=[], as_of=dt(2025, 1, 1))
    assert result.points == []
    assert result.lifecycles == []
    assert result.gates["R6"].passed is True

"""Metrics-engine tests (spec §5): golden numeric pins for Sharpe(Lo), Sortino,
Calmar/Martin, MaxDD/Ulcer, VaR/CVaR (historical + Cornish-Fisher), Omega, win
rate / profit factor / expectancy, Kelly, Brier/ECE/log-loss/Wilson, exposure/HHI,
XIRR; plus small-sample / degenerate guards and a full compose-to-blob integration.

Golden literals were derived independently (see the scratch recompute) and pinned
with a 1e-6 tolerance; money values are exact Decimal strings.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from elvpm_backend.metrics import (
    Forecast,
    Trip,
    annualization_factor,
    annualized_return,
    bet_size_distribution,
    calmar,
    compute_calibration,
    compute_exposure,
    compute_metrics,
    compute_pnl,
    compute_risk,
    compute_winloss,
    concentration,
    cornish_fisher_var,
    drawdown_stats,
    historical_var_cvar,
    jsonable,
    kelly_fraction,
    martin,
    omega,
    sharpe,
    sortino,
    twr,
    volatility,
    wilson_interval,
    xirr,
)
from elvpm_backend.metrics.base import ExposureLeg
from elvpm_backend.metrics.returns import CashFlow, build_cashflows
from elvpm_backend.recon import run_recon
from elvpm_backend.recon.equity import EquityPoint

D = Decimal
R = [0.01, 0.02, -0.01, 0.03, 0.0]  # the canonical R* fixture
TOL = 1e-6


def approx(a: float | None, b: float, tol: float = TOL) -> bool:
    return a is not None and abs(a - b) < tol


def point(day: date, rd: float | None, *, equity="0", active=True) -> EquityPoint:
    return EquityPoint(
        day=day, end=datetime(day.year, day.month, day.day, 23, 59, tzinfo=UTC),
        equity=D(equity), cash=D(equity), positions_value=D("0"),
        realized_cum=D("0"), income_cum=D("0"), unrealized=D("0"), flows_cum=D("0"),
        active_exposure=active, daily_return=(None if rd is None else D(str(rd))),
    )


# --- Vol / Sharpe(Lo) / Sortino / Omega (golden, a*=4) -----------------------


def test_volatility_golden():
    vol = volatility(R, a_star=4.0)
    assert approx(vol["sigma"], 0.015811388300841896)
    assert approx(vol["sigma_ann"], 0.015811388300841896 * 2.0)
    assert vol["ewma_sigma"] is not None


def test_ewma_vol_riskmetrics_zero_mean_golden():
    from elvpm_backend.metrics.risk import ewma_vol

    # RiskMetrics is ZERO-mean: σ²_t = λ·σ²_{t−1} + (1−λ)·r²_{t−1}, seeded with r₀²,
    # NOT (r−mean)². Golden recomputed independently from the recursion on R*.
    assert ewma_vol(R) is not None
    assert approx(ewma_vol(R), 0.012412514330303916)

    # Hand recursion on a second series locks the exact zero-mean arithmetic.
    series = [0.01, -0.02, 0.015, -0.005, 0.02]
    lam, var = 0.94, series[0] ** 2
    for r in series[1:]:
        var = lam * var + (1.0 - lam) * r**2
    assert approx(ewma_vol(series), var**0.5)
    assert approx(ewma_vol(series), 0.011633894962565203)

    # <2 returns is undefined.
    assert ewma_vol([0.01]) is None


def test_sharpe_naive_lo_geometric_golden():
    out = sharpe(R, a_star=4.0)
    assert approx(out["sr_period"], 0.6324555320336759)
    assert approx(out["naive"], 1.2649110640673518)
    # Lo (2002) autocorr-corrected headline at integer lag q=round(4)=4
    assert approx(out["lo"], 3.2659863237109064)
    assert out["geometric"] is not None


def test_sortino_golden():
    assert approx(sortino(R, a_star=4.0), 4.472135954999579)


def test_omega_golden():
    assert approx(omega(R), 6.0)


# --- VaR / CVaR (historical + Cornish-Fisher) --------------------------------


def test_historical_var_cvar_golden():
    var95, cvar95 = historical_var_cvar(R, 0.95)
    var99, cvar99 = historical_var_cvar(R, 0.99)
    assert approx(var95, 0.008)
    assert approx(cvar95, 0.01)
    assert approx(var99, 0.0096)
    assert approx(cvar99, 0.01)


def test_cornish_fisher_var_golden():
    # symmetric fixture (skew≈0, excess-kurt=-1.3) → CF tightens vs historical here
    assert approx(cornish_fisher_var(R, 0.95), 0.016422230699917828)


# --- drawdown / Ulcer / Calmar / Martin (full-calendar equity) ---------------


def test_drawdown_ulcer_episode_golden():
    days = [date(2025, 1, i) for i in range(1, 6)]
    rds = [0.0, 0.1, -0.2, 0.05, 0.3]
    pts = [point(d, r) for d, r in zip(days, rds, strict=True)]
    dd = drawdown_stats(pts)
    assert approx(dd.max_drawdown, -0.2)
    assert approx(dd.current_drawdown, 0.0)
    assert approx(dd.ulcer_index, 0.11454256850621078)
    assert dd.longest_duration_days == 2  # trough at idx2, recovered at idx4
    assert dd.current_underwater_days == 0


def test_calmar_and_martin_golden():
    assert approx(calmar(0.1, -0.2), 0.5)
    assert approx(martin(0.1, 0.11454256850621078), 0.8730378697119738)
    assert calmar(0.1, 0.0) is None  # no drawdown → undefined
    assert martin(0.1, 0.0) is None


def test_annualization_factor_and_return():
    assert approx(annualization_factor(50, 100), 182.5)
    assert approx(annualized_return(D("0.1"), 365), 0.1)


# --- TWR / XIRR --------------------------------------------------------------


def test_twr_chain_skips_null_days():
    days = [date(2025, 1, i) for i in range(1, 5)]
    pts = [point(days[0], 0.0), point(days[1], 0.1),
           point(days[2], None), point(days[3], 0.05)]
    # (1.0)(1.1)(skip)(1.05) - 1 = 0.155
    assert abs(float(twr(pts)) - 0.155) < 1e-12


def test_xirr_solves_ten_percent():
    flows = [CashFlow(date(2025, 1, 1), -1000.0), CashFlow(date(2026, 1, 1), 1100.0)]
    assert approx(xirr(flows), 0.1, tol=1e-6)


def test_xirr_needs_sign_change():
    assert xirr([CashFlow(date(2025, 1, 1), -100.0)]) is None  # <2 flows
    assert xirr([CashFlow(date(2025, 1, 1), -100.0),
                 CashFlow(date(2026, 1, 1), -50.0)]) is None  # one-signed


def test_build_cashflows_appends_terminal_equity():
    pts = [point(date(2025, 1, 1), 0.0, equity="1000")]
    pts[0].net_flow = D("1000")
    flows = build_cashflows(pts)
    assert flows[0].amount == -1000.0  # deposit out-of-pocket negative
    assert flows[-1].amount == 1000.0  # terminal equity positive


# --- win / loss --------------------------------------------------------------


def _trips() -> list[Trip]:
    data = [(70, 30), (-10, 10), (35, 20), (-20, 40), (15, 25)]
    return [Trip(realized_pnl=D(p), cost_basis=D(c),
                 closed_at=datetime(2025, 1, i + 1, tzinfo=UTC))
            for i, (p, c) in enumerate(data)]


def test_winloss_golden():
    out = compute_winloss(_trips())
    assert out["closed_trips"] == 5
    assert approx(out["win_rate"], 0.6)
    assert out["avg_win"] == D("40")
    assert out["avg_loss"] == D("15")
    assert approx(out["payoff"], 40 / 15)
    assert approx(out["profit_factor"], 4.0)
    assert out["expectancy"] == D("18.0")
    assert out["largest_win"] == D("70")
    assert out["largest_loss"] == D("-20")


def test_winloss_streaks_and_holdtime_split():
    trips = [
        Trip(D("10"), D("5"), holding_secs=100, disposition="SOLD",
             closed_at=datetime(2025, 1, 1, tzinfo=UTC)),
        Trip(D("20"), D("5"), holding_secs=300, disposition="SOLD",
             closed_at=datetime(2025, 1, 2, tzinfo=UTC)),
        Trip(D("-5"), D("5"), holding_secs=900, disposition="REDEEMED",
             closed_at=datetime(2025, 1, 3, tzinfo=UTC)),
    ]
    out = compute_winloss(trips)
    assert out["streaks"]["max_win_streak"] == 2
    assert out["streaks"]["current_streak"] == -1  # last trip is a loss
    assert out["hold_time"]["median_sell_secs"] == 200
    assert out["hold_time"]["median_redeem_secs"] == 900


# --- Kelly / sizing ----------------------------------------------------------


def test_kelly_fraction_golden():
    assert kelly_fraction(D("0.4"), D("0.6")) == D("0.2") / D("0.6")  # YES edge
    assert kelly_fraction(D("0.6"), D("0.4")) == D("0.2") / D("0.6")  # NO edge
    assert kelly_fraction(D("0.5"), D("0.5")) == D("0")  # no edge
    assert kelly_fraction(D("1"), D("1.5")) is None  # degenerate denom


def test_bet_size_distribution():
    out = bet_size_distribution([D("100"), D("200"), D("300")])
    assert out["count"] == 3
    assert out["mean_notional"] == D("200")
    assert out["median_notional"] == D("200")
    assert out["max_notional"] == D("300")
    assert out["cv"] is not None


# --- calibration -------------------------------------------------------------


def _forecasts() -> list[Forecast]:
    return [Forecast(D("0.2"), 0), Forecast(D("0.8"), 1), Forecast(D("0.4"), 0),
            Forecast(D("0.6"), 1), Forecast(D("0.9"), 1), Forecast(D("0.1"), 0)]


def test_calibration_golden():
    out = compute_calibration(_forecasts())
    assert out["n_resolved"] == 6
    assert approx(out["brier_score"], 0.07)
    assert approx(out["log_loss"], 0.2797765635793423)
    assert approx(out["mean_edge"], 0.0)
    # each p lands in its own decile (n=1/bin) → ECE = mean|p−y| = 1.4/6
    assert approx(out["ece"], 1.4 / 6)
    # Murphy: BS = Reliability - Resolution + Uncertainty
    dec = out["brier_decomposition"]
    assert approx(dec["reliability"] - dec["resolution"] + dec["uncertainty"], 0.07, tol=1e-9)


def test_log_loss_clips_extremes():
    # p=0,y=1 would be +inf without the ε=1e-3 clip
    out = compute_calibration([Forecast(D("0"), 1), Forecast(D("1"), 0)])
    assert out["log_loss"] < 7.0  # -ln(1e-3) ≈ 6.9077 per term


def test_wilson_interval_golden():
    low, high = wilson_interval(3, 3)
    assert approx(low, 0.4385029682449546)
    assert high == 1
    low2, high2 = wilson_interval(1, 2)
    assert approx(low2, 0.09453120573423074)
    assert approx(high2, 0.9054687942657693)


# --- exposure / concentration ------------------------------------------------


def _legs() -> list[ExposureLeg]:
    return [
        ExposureLeg(D("100"), D("100"), "C1", "sports"),
        ExposureLeg(D("50"), D("-50"), "C2", "politics"),
        ExposureLeg(D("50"), D("-50"), "C1", "sports"),
    ]


def test_exposure_golden():
    out = compute_exposure(_legs(), cash=D("800"), equity=D("1000"))
    assert out["gross_exposure"] == D("200")
    assert out["net_exposure"] == D("0")
    assert approx(out["deployment_ratio"], 0.2)
    assert approx(out["exposure_pct_equity"], 0.2)
    assert out["by_category"]["sports"] == D("150")


def test_concentration_hhi_golden():
    out = concentration(_legs())
    assert approx(out["hhi"], 0.625)  # 0.75² + 0.25²
    assert approx(out["effective_positions"], 1.6)
    assert approx(out["largest_position_pct"], 0.75)
    assert approx(out["top5_concentration_pct"], 1.0)
    assert out["num_positions"] == 2  # grouped by condition, not token


def test_exposure_resolution_ladder_worst_day():
    legs = [
        ExposureLeg(D("100"), D("100"), "C1", "sports", resolution_date=date(2025, 6, 1)),
        ExposureLeg(D("250"), D("250"), "C2", "sports", resolution_date=date(2025, 6, 1)),
        ExposureLeg(D("80"), D("80"), "C3", "politics", resolution_date=date(2025, 7, 1)),
    ]
    out = compute_exposure(legs, cash=D("0"), equity=D("430"))
    assert out["event_cluster_worst_day_loss"] == D("350")  # both resolve 2025-06-01


# --- small-sample / degenerate guards ----------------------------------------


def test_small_sample_guards_return_none():
    assert sharpe([0.01], a_star=4.0)["lo"] is None
    assert volatility([0.01], a_star=4.0)["sigma"] is None
    assert sortino([0.01], a_star=4.0) is None
    assert historical_var_cvar([0.01], 0.95) == (None, None)
    assert cornish_fisher_var([0.01], 0.95) is None


def test_zero_variance_sharpe_is_none():
    flat = [0.0, 0.0, 0.0, 0.0]
    assert sharpe(flat, a_star=4.0)["lo"] is None
    assert volatility(flat, a_star=4.0)["sigma"] == 0.0


def test_empty_universes_are_safe():
    assert compute_winloss([])["closed_trips"] == 0
    assert compute_calibration([])["brier_score"] is None
    assert omega([]) is None
    expo = compute_exposure([], cash=D("0"), equity=D("0"))
    assert expo["gross_exposure"] == D("0")
    assert expo["hhi"] == 0.0


def test_omega_no_downside_is_none():
    assert omega([0.01, 0.02, 0.03]) is None  # no losses → undefined ratio


# --- compose-to-blob integration ---------------------------------------------


def _scenario() -> dict:
    from elvpm_backend.polymarket.models import Side
    from elvpm_backend.recon import Event, EventType, Flow, Leg, Resolution

    def buy(ts, tx, c, t, sz, px, oi=0):
        return Event(ts=ts, type=EventType.TRADE, tx=tx, condition=c,
                     legs=[Leg(token=t, outcome_index=oi, side=Side.BUY,
                               size=D(sz), usdc=D(sz) * D(px), price=D(px))])

    def sell(ts, tx, c, t, sz, px):
        return Event(ts=ts, type=EventType.TRADE, tx=tx, condition=c,
                     legs=[Leg(token=t, side=Side.SELL, size=D(sz),
                               usdc=D(sz) * D(px), price=D(px))])

    events = [
        buy(datetime(2025, 1, 1, 13, tzinfo=UTC), "0xb1", "C1", "T1", "100", "0.40"),
        buy(datetime(2025, 1, 2, 13, tzinfo=UTC), "0xb2", "C1", "T1", "100", "0.60"),
        sell(datetime(2025, 1, 3, 13, tzinfo=UTC), "0xs1", "C1", "T1", "100", "0.70"),
    ]
    flows = [Flow(datetime(2025, 1, 1, 12, tzinfo=UTC), D("1000"), "0xdep")]
    prices = {"T1": [(datetime(2025, 1, 1, 12, tzinfo=UTC), D("0.40")),
                     (datetime(2025, 1, 2, 12, tzinfo=UTC), D("0.60")),
                     (datetime(2025, 1, 3, 12, tzinfo=UTC), D("0.70")),
                     (datetime(2025, 1, 4, 12, tzinfo=UTC), D("0.80"))]}
    _ = Resolution  # imported for symmetry; unused in this open-position scenario
    return {"events": events, "flows": flows, "price_series": prices,
            "as_of": datetime(2025, 1, 4, 23, 59, tzinfo=UTC)}


def test_compute_metrics_blob_is_json_safe_and_scoped():
    recon = run_recon(**_scenario())
    blobs = compute_metrics(recon, as_of=datetime(2025, 1, 4, 23, 59, tzinfo=UTC))
    assert set(blobs) == {"all", "7d", "30d", "90d", "ytd"}
    allb = blobs["all"]
    assert allb["scope"] == "all"
    # money is rendered as a plain decimal string at the JSON boundary
    assert allb["pnl"]["realized_pnl"] == "20.000000"
    assert allb["pnl"]["equity"] == "1050.000000"
    # the blob round-trips through json (no Decimal/datetime left)
    import json
    json.dumps(allb)


def test_compute_pnl_from_recon_points():
    recon = run_recon(**_scenario())
    summary = compute_pnl(recon.points)
    assert summary.realized_pnl == D("20")
    assert summary.unrealized_pnl == D("30")  # 100*(0.80-0.50)
    assert summary.total_pnl == D("50")
    assert summary.net_deposits == D("1000")


def test_compute_risk_block_keys_present():
    recon = run_recon(**_scenario())
    r_star = [float(p.daily_return) for p in recon.points
              if p.active_exposure and p.daily_return is not None]
    block = compute_risk(r_star, recon.points, n_active=len(r_star), n_calendar=len(recon.points),
                         ann_return=0.1, equity=D("1050"), marking_fallback_days=0)
    assert "sharpe" in block and "var" in block and "drawdown" in block
    assert block["risk_universe_n"] == len(r_star)
    assert jsonable(block) is not None

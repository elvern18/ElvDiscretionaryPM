"""Metrics catalog (spec §5): PnL, returns, risk, win/loss, exposure, sizing,
calibration. Consumes the recon daily `r_d` series + active-exposure universe `R*` +
lifecycles + open positions, and composes the §6 `metrics_snapshot` JSONB blob.

Money math stays exact `Decimal`; statistical ratios are float; the inverse-normal
comes from `statistics.NormalDist` (no scipy). Risk stats run on `R*`; drawdown runs
on the full-calendar flow-adjusted equity index.
"""

from __future__ import annotations

from elvpm_backend.metrics.base import (
    ExposureLeg,
    Forecast,
    Trip,
    autocorrelation,
    excess_kurtosis,
    jsonable,
    quantile,
    sample_std,
    skewness,
    z_quantile,
)
from elvpm_backend.metrics.calibration import (
    compute_calibration,
    expected_calibration_error,
    wilson_interval,
)
from elvpm_backend.metrics.engine import (
    compute_metrics,
    compute_scope,
    to_metrics_rows,
    window_start,
)
from elvpm_backend.metrics.exposure import compute_exposure, concentration
from elvpm_backend.metrics.pnl import compute_pnl
from elvpm_backend.metrics.returns import annualized_return, twr, xirr
from elvpm_backend.metrics.risk import (
    annualization_factor,
    calmar,
    compute_risk,
    cornish_fisher_var,
    drawdown_stats,
    historical_var_cvar,
    martin,
    omega,
    sharpe,
    sortino,
    volatility,
)
from elvpm_backend.metrics.sizing import bet_size_distribution, kelly_fraction
from elvpm_backend.metrics.winloss import compute_winloss

__all__ = [
    "ExposureLeg",
    "Forecast",
    "Trip",
    "annualization_factor",
    "annualized_return",
    "autocorrelation",
    "bet_size_distribution",
    "calmar",
    "compute_calibration",
    "compute_exposure",
    "compute_metrics",
    "compute_pnl",
    "compute_risk",
    "compute_scope",
    "compute_winloss",
    "concentration",
    "cornish_fisher_var",
    "drawdown_stats",
    "excess_kurtosis",
    "expected_calibration_error",
    "historical_var_cvar",
    "jsonable",
    "kelly_fraction",
    "martin",
    "omega",
    "quantile",
    "sample_std",
    "sharpe",
    "skewness",
    "sortino",
    "to_metrics_rows",
    "twr",
    "volatility",
    "wilson_interval",
    "window_start",
    "xirr",
    "z_quantile",
]

"""Forecasting-skill / calibration metrics (spec §5.8).

Held-to-resolution positions only: p = entry price of the side taken, y ∈ {0,1}.
Brier with Murphy decomposition (Reliability − Resolution + Uncertainty), log loss
with ε=1e-3 clip, ECE over deciles with per-bin Wilson CIs, and mean forecasting edge.
All quantities are float (probabilities/scores), never money.
"""

from __future__ import annotations

import math

from elvpm_backend.metrics.base import Forecast, z_quantile

_EPS = 1e-3
_DEFAULT_BINS = 10
_WILSON_Z = z_quantile(0.975)  # 95% two-sided


def _clip(p: float) -> float:
    return min(max(p, _EPS), 1.0 - _EPS)


def wilson_interval(successes: int, n: int, z: float = _WILSON_Z) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion (stable at small n / extremes)."""
    if n == 0:
        return 0.0, 0.0
    phat = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (phat + z2 / (2 * n)) / denom
    half = z / denom * math.sqrt(phat * (1 - phat) / n + z2 / (4 * n * n))
    return max(0.0, center - half), min(1.0, center + half)


def brier_decomposition(forecasts: list[Forecast], n_bins: int = _DEFAULT_BINS) -> dict:
    """Murphy decomposition: BS = Reliability − Resolution + Uncertainty."""
    n = len(forecasts)
    base_rate = sum(f.y for f in forecasts) / n
    uncertainty = base_rate * (1 - base_rate)
    bins = _bin(forecasts, n_bins)
    reliability = resolution = 0.0
    for members in bins.values():
        if not members:
            continue
        nb = len(members)
        mean_p = sum(float(f.p) for f in members) / nb
        mean_y = sum(f.y for f in members) / nb
        reliability += nb / n * (mean_p - mean_y) ** 2
        resolution += nb / n * (mean_y - base_rate) ** 2
    return {"reliability": reliability, "resolution": resolution, "uncertainty": uncertainty}


def _bin(forecasts: list[Forecast], n_bins: int) -> dict[int, list[Forecast]]:
    bins: dict[int, list[Forecast]] = {i: [] for i in range(n_bins)}
    for f in forecasts:
        idx = min(int(float(f.p) * n_bins), n_bins - 1)
        bins[idx].append(f)
    return bins


def calibration_bins(forecasts: list[Forecast], n_bins: int = _DEFAULT_BINS) -> list[dict]:
    out: list[dict] = []
    bins = _bin(forecasts, n_bins)
    width = 1.0 / n_bins
    for idx in range(n_bins):
        members = bins[idx]
        nb = len(members)
        if nb == 0:
            continue
        successes = sum(f.y for f in members)
        low, high = wilson_interval(successes, nb)
        out.append({
            "p_lower": idx * width,
            "p_upper": (idx + 1) * width,
            "mean_pred": sum(float(f.p) for f in members) / nb,
            "empirical_freq": successes / nb,
            "n": nb,
            "wilson_low": low,
            "wilson_high": high,
        })
    return out


def expected_calibration_error(forecasts: list[Forecast], n_bins: int = _DEFAULT_BINS) -> float:
    n = len(forecasts)
    ece = 0.0
    for b in calibration_bins(forecasts, n_bins):
        ece += b["n"] / n * abs(b["mean_pred"] - b["empirical_freq"])
    return ece


def compute_calibration(forecasts: list[Forecast], n_bins: int = _DEFAULT_BINS) -> dict:
    """Compose the §5.8 calibration block; empty/degenerate → null scores."""
    n = len(forecasts)
    if n == 0:
        return {"n_resolved": 0, "brier_score": None, "log_loss": None,
                "ece": None, "mean_edge": None, "bins": []}
    brier = sum((float(f.p) - f.y) ** 2 for f in forecasts) / n
    log_loss = -sum(
        f.y * math.log(_clip(float(f.p))) + (1 - f.y) * math.log(1 - _clip(float(f.p)))
        for f in forecasts
    ) / n
    mean_edge = sum(f.y - float(f.p) for f in forecasts) / n
    return {
        "n_resolved": n,
        "brier_score": brier,
        "brier_decomposition": brier_decomposition(forecasts, n_bins),
        "log_loss": log_loss,
        "ece": expected_calibration_error(forecasts, n_bins),
        "mean_edge": mean_edge,
        "bins": calibration_bins(forecasts, n_bins),
    }

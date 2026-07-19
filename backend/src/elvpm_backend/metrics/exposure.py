"""Exposure & concentration (spec §5.5). Snapshot over current OPEN positions.

$ amounts are exact `Decimal`; HHI/shares/ratios are float. HHI weights by
event/condition group (not per-token), so the two legs of one market do not look
like diversification. Net uses the YES-equivalent signed value supplied per leg.
"""

from __future__ import annotations

from decimal import Decimal

from elvpm_backend.metrics.base import ExposureLeg
from elvpm_backend.recon.numerics import ZERO

_TOP_N = 5


def _grouped_values(legs: list[ExposureLeg]) -> dict[str, Decimal]:
    grouped: dict[str, Decimal] = {}
    for leg in legs:
        grouped[leg.group] = grouped.get(leg.group, ZERO) + leg.value
    return grouped


def concentration(legs: list[ExposureLeg]) -> dict:
    """HHI = Σw_i² over event groups; effective-N = 1/HHI; Top-5 share."""
    grouped = _grouped_values(legs)
    gross = sum(grouped.values(), ZERO)
    if gross <= ZERO:
        return {"hhi": 0.0, "effective_positions": 0.0, "top5_concentration_pct": 0.0,
                "largest_position_pct": 0.0, "num_positions": len(grouped)}
    weights = sorted((float(v / gross) for v in grouped.values()), reverse=True)
    hhi = sum(w * w for w in weights)
    return {
        "hhi": hhi,
        "effective_positions": (1.0 / hhi) if hhi > 0 else 0.0,
        "top5_concentration_pct": sum(weights[:_TOP_N]),
        "largest_position_pct": weights[0],
        "num_positions": len(grouped),
    }


def _by_category(legs: list[ExposureLeg]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for leg in legs:
        out[leg.category] = out.get(leg.category, ZERO) + leg.value
    return out


def by_resolution_date(legs: list[ExposureLeg]) -> dict[str, Decimal]:
    """Maturity ladder: $ exposure resolving on each date (ISO key)."""
    out: dict[str, Decimal] = {}
    for leg in legs:
        if leg.resolution_date is None:
            continue
        key = leg.resolution_date.isoformat()
        out[key] = out.get(key, ZERO) + leg.value
    return out


def compute_exposure(legs: list[ExposureLeg], *, cash: Decimal, equity: Decimal) -> dict:
    """Compose the §5.5 exposure block from current open-position legs + free cash."""
    gross = sum((leg.value for leg in legs), ZERO)
    net = sum((leg.signed_value for leg in legs), ZERO)
    deployment = float(gross / (gross + cash)) if (gross + cash) > ZERO else 0.0
    ladder = by_resolution_date(legs)
    return {
        "gross_exposure": gross,
        "net_exposure": net,
        "deployment_ratio": deployment,
        "exposure_pct_equity": float(gross / equity) if equity > ZERO else 0.0,
        **concentration(legs),
        "by_category": _by_category(legs),
        "by_resolution_date": ladder,
        "event_cluster_worst_day_loss": max(ladder.values()) if ladder else ZERO,
    }

"""Metrics engine orchestrator (spec §5 → §6 metrics_snapshot blob).

Composes the per-domain metric modules over a single recon `ReconResult` plus the
current open-position snapshot, scoped to a window (`all|7d|30d|90d|ytd`) and an
`as_of` truncated to the sync boundary. The risk/return series are conditioned on
the active-exposure universe `R*` (§5.2); PnL/exposure are as-of stocks. Output is a
JSON-safe blob ready for `metrics_snapshot.metrics` (Decimals → plain strings).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from elvpm_backend.metrics import calibration, exposure, pnl, returns, risk, sizing, winloss
from elvpm_backend.metrics.base import ExposureLeg, Forecast, Trip, jsonable
from elvpm_backend.recon.engine import ReconResult
from elvpm_backend.recon.equity import EquityPoint
from elvpm_backend.recon.lifecycles import Lifecycle
from elvpm_backend.recon.numerics import ZERO, to_decimal

SCHEMA_VERSION = 1
_SCOPES = ("all", "7d", "30d", "90d", "ytd")
_HELD_DISPOSITIONS = frozenset({"REDEEMED", "WORTHLESS"})


def window_start(scope: str, as_of: datetime) -> date | None:
    """Lower-bound day for a scope (None = all history)."""
    today = as_of.astimezone(UTC).date()
    if scope == "7d":
        return today - timedelta(days=7)
    if scope == "30d":
        return today - timedelta(days=30)
    if scope == "90d":
        return today - timedelta(days=90)
    if scope == "ytd":
        return date(today.year, 1, 1)
    return None


def _filter_points(points: list[EquityPoint], start: date | None, end: date) -> list[EquityPoint]:
    return [p for p in points if (start is None or p.day >= start) and p.day <= end]


def active_returns(points: list[EquityPoint]) -> list[float]:
    """R* = defined `r_d` on active-exposure days (the universe for all risk stats)."""
    return [float(p.daily_return) for p in points
            if p.active_exposure and p.daily_return is not None]


# --- adapters: recon objects → metric inputs -------------------------------------


def trips_from_lifecycles(
    lifecycles: list[Lifecycle], start: date | None, end: date
) -> list[Trip]:
    """Closed round-trips whose close lands in the window → §5.4 Trip inputs."""
    trips: list[Trip] = []
    for lc in lifecycles:
        if lc.status != "closed" or lc.closed_at is None:
            continue
        closed_day = lc.closed_at.astimezone(UTC).date()
        if (start is not None and closed_day < start) or closed_day > end:
            continue
        trips.append(Trip(
            realized_pnl=lc.realized_pnl,
            cost_basis=lc.cost_basis,
            holding_secs=lc.holding_secs,
            disposition=lc.disposition,
            closed_at=lc.closed_at,
        ))
    return trips


def forecasts_from_lifecycles(
    lifecycles: list[Lifecycle], start: date | None, end: date
) -> list[Forecast]:
    """Held-to-resolution trips with a known outcome → §5.8 Forecast inputs.

    Uses first-fill entry price (not WAC); excludes SELL-closed and unresolved trips.
    """
    out: list[Forecast] = []
    for lc in lifecycles:
        if lc.disposition not in _HELD_DISPOSITIONS or not lc.resolved:
            continue
        if lc.resolved_outcome not in (0, 1) or lc.first_entry_price is None:
            continue
        if lc.closed_at is not None:
            closed_day = lc.closed_at.astimezone(UTC).date()
            if (start is not None and closed_day < start) or closed_day > end:
                continue
        out.append(Forecast(p=lc.first_entry_price, y=int(lc.resolved_outcome)))
    return out


def exposure_legs_from_positions(positions, category_map: dict | None = None) -> list[ExposureLeg]:
    """Open data-api `/positions` → §5.5 legs (YES-equivalent net sign; gamma category)."""
    category_map = category_map or {}
    legs: list[ExposureLeg] = []
    for p in positions:
        value = to_decimal(getattr(p, "current_value", ZERO))
        if value <= ZERO:
            continue
        outcome_index = getattr(p, "outcome_index", 0) or 0
        signed = value if outcome_index == 0 else -value  # YES leg +, NO leg −
        condition = getattr(p, "condition_id", "") or getattr(p, "asset", "")
        category = category_map.get(condition) or getattr(p, "event_slug", "") or "uncategorized"
        legs.append(ExposureLeg(
            value=value,
            signed_value=signed,
            group=condition,
            category=category,
            resolution_date=_parse_day(getattr(p, "end_date", "")),
        ))
    return legs


def _parse_day(value: str) -> date | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC).date()


def bet_notionals(lifecycles: list[Lifecycle]) -> list[Decimal]:
    return [lc.cost_basis for lc in lifecycles if lc.cost_basis > ZERO]


# --- composition -----------------------------------------------------------------


def compute_scope(
    recon: ReconResult,
    *,
    scope: str,
    as_of: datetime,
    exposure_legs: list[ExposureLeg] | None = None,
) -> dict:
    """Compute the full §5 metrics blob for one window scope."""
    end = as_of.astimezone(UTC).date()
    start = window_start(scope, as_of)
    points = _filter_points(recon.points, start, end)
    r_star = active_returns(points)
    n_calendar = len(points)
    n_active = len(r_star)
    equity = points[-1].equity if points else ZERO

    pnl_block = pnl.compute_pnl(points)
    ret_block = returns.compute_returns_metrics(points, n_calendar, as_of)
    ann_return = ret_block["annualized_return"]
    fallback_days = sum(1 for d in recon.marking_fallback_days
                        if (start is None or d >= start) and d <= end)
    risk_block = risk.compute_risk(
        r_star, points, n_active=n_active, n_calendar=n_calendar,
        ann_return=ann_return, equity=equity, marking_fallback_days=fallback_days,
    )
    trips = trips_from_lifecycles(recon.lifecycles, start, end)
    forecasts = forecasts_from_lifecycles(recon.lifecycles, start, end)
    expo = exposure.compute_exposure(
        exposure_legs or [], cash=(points[-1].cash if points else ZERO), equity=equity,
    )
    return {
        "scope": scope,
        "as_of": as_of.astimezone(UTC).isoformat(),
        "schema_version": SCHEMA_VERSION,
        "pnl": pnl_block.as_dict(),
        "returns": ret_block,
        "risk": risk_block,
        "winloss": winloss.compute_winloss(trips),
        "exposure": expo,
        "sizing": sizing.bet_size_distribution(bet_notionals(recon.lifecycles)),
        "calibration": calibration.compute_calibration(forecasts),
    }


def compute_metrics(
    recon: ReconResult,
    *,
    as_of: datetime,
    positions=None,
    category_map: dict | None = None,
    scopes: tuple[str, ...] = _SCOPES,
) -> dict[str, dict]:
    """Compute metrics for every scope → {scope: blob} (each JSON-shaped Decimals=str)."""
    legs = exposure_legs_from_positions(positions or [], category_map)
    return {
        scope: jsonable(compute_scope(recon, scope=scope, as_of=as_of, exposure_legs=legs))
        for scope in scopes
    }


def to_metrics_rows(blobs: dict[str, dict], *, sync_run_id: str | None = None) -> list[dict]:
    """Shape per-scope blobs into metrics_snapshot row dicts (§6 UPSERT on scope,as_of)."""
    rows: list[dict] = []
    for scope, blob in blobs.items():
        rows.append({
            "scope": scope,
            "as_of": blob["as_of"],
            "schema_version": SCHEMA_VERSION,
            "metrics": blob,
            "sync_run_id": sync_run_id,
        })
    return rows

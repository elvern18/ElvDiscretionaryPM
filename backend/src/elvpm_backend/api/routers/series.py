"""Time-series routes: equity curve, drawdown, returns histogram (precomputed)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.api.deps import get_cache, get_repository
from elvpm_backend.api.schemas import DrawdownSeries, EquityCurve, ReturnsHistogram
from elvpm_backend.api.transform import (
    build_drawdown,
    build_equity_curve,
    build_histogram,
    range_start_day,
)
from elvpm_backend.db.repository import Repository

router = APIRouter(prefix="/api", tags=["series"])

Range = Literal["7d", "30d", "90d", "ytd", "all"]


def _today():
    return datetime.now(UTC).date()


@router.get("/equity", response_model=EquityCurve)
def equity(
    range: Range = "all",
    resolution: Literal["daily"] = "daily",
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> EquityCurve:
    def produce() -> EquityCurve:
        today = _today()
        rows = repo.get_daily_equity(start=range_start_day(range, today), end=today)
        return build_equity_curve(range, rows)

    return cache.get_or_set(f"equity:{range}:{resolution}", produce)


@router.get("/drawdown", response_model=DrawdownSeries)
def drawdown(
    range: Range = "all",
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> DrawdownSeries:
    def produce() -> DrawdownSeries:
        today = _today()
        rows = repo.get_daily_equity(start=range_start_day(range, today), end=today)
        return build_drawdown(range, rows)

    return cache.get_or_set(f"drawdown:{range}", produce)


@router.get("/returns/histogram", response_model=ReturnsHistogram)
def returns_histogram(
    range: Range = "all",
    basis: Literal["daily", "per_trade"] = "daily",
    bins: int = Query(30, ge=1, le=200),
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> ReturnsHistogram:
    def produce() -> ReturnsHistogram:
        today = _today()
        start = range_start_day(range, today)
        if basis == "daily":
            rows = repo.get_daily_equity(start=start, end=today)
            values = [float(r["daily_return"]) for r in rows if r.get("daily_return") is not None]
        else:
            lcs = repo.get_lifecycles(start=start, end=today)
            values = [float(r["return_pct"]) for r in lcs if r.get("return_pct") is not None]
        return build_histogram(range, basis, values, bins)

    return cache.get_or_set(f"hist:{range}:{basis}:{bins}", produce)

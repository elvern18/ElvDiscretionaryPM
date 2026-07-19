"""Analytics routes: category breakdown, risk panel, calibration, calendar."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.api.deps import get_cache, get_repository
from elvpm_backend.api.schemas import (
    CalendarHeatmap,
    Calibration,
    CategoryBreakdownResponse,
    RiskPanel,
)
from elvpm_backend.api.transform import (
    build_calendar,
    build_calibration,
    build_category_breakdown,
    build_risk,
    range_start_day,
)
from elvpm_backend.db.repository import Repository

router = APIRouter(prefix="/api", tags=["analytics"])

Range = Literal["7d", "30d", "90d", "ytd", "all"]


@router.get("/breakdown/category", response_model=CategoryBreakdownResponse)
def breakdown_category(
    range: Range = "all",
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> CategoryBreakdownResponse:
    def produce() -> CategoryBreakdownResponse:
        today = datetime.now(UTC).date()
        lcs = repo.get_lifecycles(start=range_start_day(range, today), end=today)
        meta = repo.get_markets_meta()
        positions = repo.list_open_positions()
        return build_category_breakdown(range, lcs, meta, positions)

    return cache.get_or_set(f"breakdown:{range}", produce)


@router.get("/risk", response_model=RiskPanel)
def risk(
    range: Range = "all",
    confidence: float = Query(0.95),  # informational; the panel reports 95 + 99
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> RiskPanel:
    def produce() -> RiskPanel:
        blob = repo.get_latest_metrics(range)
        return build_risk(blob, now=datetime.now(UTC))

    return cache.get_or_set(f"risk:{range}", produce)


@router.get("/calibration", response_model=Calibration)
def calibration(
    range: Range = "all",
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> Calibration:
    def produce() -> Calibration:
        return build_calibration(repo.get_latest_metrics(range))

    return cache.get_or_set(f"calibration:{range}", produce)


@router.get("/calendar", response_model=CalendarHeatmap)
def calendar(
    year: int | None = Query(None, ge=2000, le=2100),
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> CalendarHeatmap:
    def produce() -> CalendarHeatmap:
        yr = year or datetime.now(UTC).year
        daily = repo.get_daily_equity(end=date(yr, 12, 31))
        fills = repo.get_fills_timestamps(start=date(yr, 1, 1), end=date(yr, 12, 31))
        return build_calendar(yr, daily, fills)

    return cache.get_or_set(f"calendar:{year}", produce)

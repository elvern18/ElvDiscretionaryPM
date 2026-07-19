"""GET /api/overview — headline KPIs from the precomputed metrics_snapshot blob."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.api.deps import get_cache, get_repository
from elvpm_backend.api.schemas import OverviewKPIs
from elvpm_backend.api.transform import build_overview
from elvpm_backend.db.repository import Repository

router = APIRouter(prefix="/api", tags=["overview"])

Range = Literal["7d", "30d", "90d", "ytd", "all"]


@router.get("/overview", response_model=OverviewKPIs)
def overview(
    range: Range = "all",
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> OverviewKPIs:
    def produce() -> OverviewKPIs:
        blob = repo.get_latest_metrics(range)
        counts = repo.get_overview_counts()
        return build_overview(blob, counts, now=datetime.now(UTC))

    return cache.get_or_set(f"overview:{range}", produce)

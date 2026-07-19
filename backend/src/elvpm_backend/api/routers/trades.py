"""GET /api/trades (paginated/filterable) and /api/positions — read-only listings."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.api.deps import get_cache, get_repository
from elvpm_backend.api.schemas import OpenPositionsResponse, Paginated_TradeRow
from elvpm_backend.api.transform import build_positions, build_trades
from elvpm_backend.db.repository import Repository

router = APIRouter(prefix="/api", tags=["trades"])


@router.get("/trades", response_model=Paginated_TradeRow)
def trades(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    category: str | None = None,
    side: Literal["BUY", "SELL"] | None = None,
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
    status: Literal["open", "closed"] | None = None,
    search: str | None = None,
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> Paginated_TradeRow:
    def produce() -> Paginated_TradeRow:
        rows, total = repo.list_trades(
            limit=limit,
            offset=offset,
            side=side,
            category=category,
            date_from=from_,
            date_to=to,
            status=status,
            search=search,
        )
        meta = repo.get_markets_meta()
        return build_trades(rows, total, limit=limit, offset=offset, markets_meta=meta)

    key = f"trades:{limit}:{offset}:{category}:{side}:{from_}:{to}:{status}:{search}"
    return cache.get_or_set(key, produce)


@router.get("/positions", response_model=OpenPositionsResponse)
def positions(
    sort: Literal["value", "pnl", "end_date"] = "value",
    redeemable_only: bool = False,
    repo: Repository = Depends(get_repository),
    cache: TTLCache = Depends(get_cache),
) -> OpenPositionsResponse:
    def produce() -> OpenPositionsResponse:
        rows = repo.list_open_positions(sort=sort, redeemable_only=redeemable_only)
        meta = repo.get_markets_meta()
        return build_positions(rows, meta, now=datetime.now(UTC))

    return cache.get_or_set(f"positions:{sort}:{redeemable_only}", produce)

"""Read-only Polymarket connector.

Fetches raw JSON from data-api / clob / gamma (+ Polygonscan for external USDC
flows) and parses it into typed Pydantic models. This package is strictly
READ-ONLY: it imports no order-signing code, defines no place/cancel methods,
and never loads POLYMARKET_PRIVATE_KEY.

Transport note (verified, spec §3 / docs/research/polymarket-live-shapes.md):
plain Python httpx/urllib is Cloudflare-blocked (`error code: 1010`, JA3). The
client sends an explicit browser-like User-Agent defensively.
"""

from elvpm_backend.polymarket.auth import build_l2_headers
from elvpm_backend.polymarket.client import PolymarketReadClient
from elvpm_backend.polymarket.models import (
    ActivityEvent,
    ActivityKind,
    ClobTrade,
    ClosedPosition,
    GammaMarket,
    Position,
    PricePoint,
    Side,
    UsdcTransfer,
    ValueResp,
)
from elvpm_backend.polymarket.polygonscan import PolygonscanReadClient

__all__ = [
    "build_l2_headers",
    "PolymarketReadClient",
    "PolygonscanReadClient",
    "ActivityEvent",
    "ActivityKind",
    "ClobTrade",
    "ClosedPosition",
    "GammaMarket",
    "Position",
    "PricePoint",
    "Side",
    "UsdcTransfer",
    "ValueResp",
]

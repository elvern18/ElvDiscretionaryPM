"""Read-only Polymarket HTTP client (httpx async) over three hosts.

- data-api.polymarket.com : public, keyed on the FUNDER address (?user=)
- clob.polymarket.com      : L2-HMAC for /data/trades; public /prices-history
- gamma-api.polymarket.com : public market metadata

ALL methods are GET reads. There is no order placement, cancel, or signing here
(spec §2.2/§2.4). Transport: an explicit browser-like User-Agent is set on every
client defensively — plain httpx/urllib is Cloudflare-blocked (`error code:
1010`, JA3) on these hosts (verified, docs/research/polymarket-live-shapes.md).
"""

from __future__ import annotations

from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from elvpm_backend.config import Settings
from elvpm_backend.polymarket.auth import build_l2_headers
from elvpm_backend.polymarket.models import (
    ActivityEvent,
    ClobTrade,
    ClosedPosition,
    GammaMarket,
    Position,
    PricePoint,
    ValueResp,
    parse_activity_event,
)

# Browser-like UA — defensive Cloudflare JA3/1010 guard (spec §3, §10).
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)
_CLOB_TRADES_PATH = "/data/trades"
_CURSOR_END = "LTE="  # CLOB pagination end sentinel


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


_retry_gets = retry(
    reraise=True,
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=0.5, max=8),
    retry=retry_if_exception(_is_retryable),
)


class PolymarketReadClient:
    """Async, read-only connector. Use as an async context manager."""

    def __init__(
        self,
        settings: Settings,
        *,
        data_http: httpx.AsyncClient | None = None,
        clob_http: httpx.AsyncClient | None = None,
        gamma_http: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._funder = settings.polymarket_funder_address
        self._signer = settings.polymarket_wallet_address
        headers = {"User-Agent": BROWSER_USER_AGENT, "Accept": "application/json"}
        self._data = data_http or httpx.AsyncClient(
            base_url=settings.polymarket_data_api_url,
            headers=headers,
            timeout=_DEFAULT_TIMEOUT,
        )
        self._clob = clob_http or httpx.AsyncClient(
            base_url=settings.polymarket_rest_url,
            headers=headers,
            timeout=_DEFAULT_TIMEOUT,
        )
        self._gamma = gamma_http or httpx.AsyncClient(
            base_url=settings.polymarket_gamma_api_url,
            headers=headers,
            timeout=_DEFAULT_TIMEOUT,
        )

    # --- lifecycle ---------------------------------------------------------

    async def aclose(self) -> None:
        await self._data.aclose()
        await self._clob.aclose()
        await self._gamma.aclose()

    async def __aenter__(self) -> PolymarketReadClient:
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.aclose()

    # --- internals ---------------------------------------------------------

    @_retry_gets
    async def _get(
        self,
        client: httpx.AsyncClient,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        resp = await client.get(path, params=params, headers=headers)
        resp.raise_for_status()
        return resp.json()

    @staticmethod
    def _as_list(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, list):
                return data
        return []

    def _clob_auth_headers(self) -> dict[str, str]:
        """L2-HMAC headers for /data/trades, signing the BARE path (no query)."""
        return build_l2_headers(
            "GET",
            _CLOB_TRADES_PATH,
            api_key=self._settings.polymarket_api_key.get_secret_value(),
            api_secret=self._settings.polymarket_api_secret.get_secret_value(),
            passphrase=self._settings.polymarket_passphrase.get_secret_value(),
            address=self._signer,
        )

    # --- data-api (public, ?user=FUNDER) -----------------------------------

    async def get_positions(self, *, size_threshold: int = 0, limit: int = 500) -> list[Position]:
        payload = await self._get(
            self._data,
            "/positions",
            params={"user": self._funder, "sizeThreshold": size_threshold, "limit": limit},
        )
        return [Position.model_validate(p) for p in self._as_list(payload)]

    async def get_closed_positions(self, *, limit: int = 50) -> list[ClosedPosition]:
        """Crawl /closed-positions (page size <=50) until a short page."""
        out: list[ClosedPosition] = []
        offset = 0
        while True:
            payload = await self._get(
                self._data,
                "/closed-positions",
                params={"user": self._funder, "limit": limit, "offset": offset},
            )
            rows = self._as_list(payload)
            out.extend(ClosedPosition.model_validate(r) for r in rows)
            if len(rows) < limit:
                return out
            offset += limit

    async def get_activity(self, *, limit: int = 500, offset: int = 0) -> list[ActivityEvent]:
        """Fetch one page of the activity ledger spine.

        An unrecognized activity `type` raises `ActivityParseError` (naming the
        type + event) rather than being skipped — see `parse_activity_event`.
        """
        payload = await self._get(
            self._data,
            "/activity",
            params={"user": self._funder, "limit": limit, "offset": offset},
        )
        return [parse_activity_event(e) for e in self._as_list(payload)]

    async def get_all_activity(self, *, page_size: int = 500) -> list[ActivityEvent]:
        """Full-history crawl via limit+offset until a short page."""
        out: list[ActivityEvent] = []
        offset = 0
        while True:
            page = await self.get_activity(limit=page_size, offset=offset)
            out.extend(page)
            if len(page) < page_size:
                return out
            offset += page_size

    async def get_value(self) -> ValueResp:
        payload = await self._get(self._data, "/value", params={"user": self._funder})
        rows = self._as_list(payload)
        return ValueResp.model_validate(rows[0]) if rows else ValueResp(user=self._funder)

    # --- CLOB --------------------------------------------------------------

    async def get_clob_trades(self) -> list[ClobTrade]:
        """Authoritative fills (L2 auth; sign bare path). Cursor-crawl to 'LTE='."""
        out: list[ClobTrade] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            payload = await self._get(
                self._clob,
                _CLOB_TRADES_PATH,
                params=params or None,
                headers=self._clob_auth_headers(),
            )
            rows = self._as_list(payload)
            out.extend(ClobTrade.model_validate(r) for r in rows)
            next_cursor = payload.get("next_cursor") if isinstance(payload, dict) else None
            if not next_cursor or next_cursor == _CURSOR_END or not rows:
                return out
            cursor = next_cursor

    async def get_prices_history(
        self, token_id: str, *, interval: str = "max", fidelity: int = 1440
    ) -> list[PricePoint]:
        """Per-token mark series (public). Resolved markets return empty."""
        payload = await self._get(
            self._clob,
            "/prices-history",
            params={"market": token_id, "interval": interval, "fidelity": fidelity},
        )
        history = payload.get("history", []) if isinstance(payload, dict) else []
        return [PricePoint.model_validate(pt) for pt in history]

    # --- gamma (public) ----------------------------------------------------

    async def get_markets(
        self,
        *,
        condition_ids: list[str] | None = None,
        clob_token_ids: list[str] | None = None,
    ) -> list[GammaMarket]:
        """Market metadata + resolution. Pass condition_ids OR clob_token_ids.

        gamma /markets matches these as REPEATED query params
        (``?condition_ids=a&condition_ids=b``); a comma-joined single value
        (``?condition_ids=a,b``) is treated as one literal id and matches
        nothing, silently returning [] for any multi-id request.
        """
        params: list[tuple[str, str]] = []
        if condition_ids:
            params.extend(("condition_ids", cid) for cid in condition_ids)
        if clob_token_ids:
            params.extend(("clob_token_ids", tid) for tid in clob_token_ids)
        payload = await self._get(self._gamma, "/markets", params=params or None)
        return [GammaMarket.model_validate(m) for m in self._as_list(payload)]

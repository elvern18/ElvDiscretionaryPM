"""Polygonscan read client — external USDC.e cash flows on the funder address.

`/activity` only captures INTERNAL movements; external deposits/withdrawals
(USDC in/out of the Safe) come from Polygonscan `account&action=tokentx` for the
USDC.e contract. Gated on POLYGONSCAN_API_KEY: if unset, skip gracefully
(return []) — the rest of the pipeline tolerates missing external flows.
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
from elvpm_backend.polymarket.models import UsdcTransfer

# USDC.e on Polygon (spec §3 / docs/research/polymarket-live-shapes.md).
USDC_CONTRACT_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
POLYGONSCAN_API_URL = "https://api.polygonscan.com/api"
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


class PolygonscanReadClient:
    """Async, read-only Polygonscan client. Use as an async context manager."""

    def __init__(self, settings: Settings, *, http: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http or httpx.AsyncClient(
            headers={"User-Agent": _BROWSER_USER_AGENT, "Accept": "application/json"},
            timeout=_DEFAULT_TIMEOUT,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> PolygonscanReadClient:
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.aclose()

    @retry(
        reraise=True,
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=0.5, max=8),
        retry=retry_if_exception(_is_retryable),
    )
    async def get_usdc_transfers(self, address: str) -> list[UsdcTransfer]:
        """USDC.e ERC-20 transfers for `address`. [] if no key or none found."""
        if not self._settings.polygonscan_enabled:
            return []
        params = {
            "module": "account",
            "action": "tokentx",
            "contractaddress": USDC_CONTRACT_ADDRESS,
            "address": address,
            "sort": "asc",
            "apikey": self._settings.polygonscan_api_key.get_secret_value(),
        }
        resp = await self._http.get(POLYGONSCAN_API_URL, params=params)
        resp.raise_for_status()
        payload = resp.json()
        # status "1" = OK; "0" with "No transactions found" is a normal empty result.
        if not isinstance(payload, dict) or payload.get("status") != "1":
            return []
        result = payload.get("result")
        if not isinstance(result, list):
            return []
        return [UsdcTransfer.model_validate(row) for row in result]

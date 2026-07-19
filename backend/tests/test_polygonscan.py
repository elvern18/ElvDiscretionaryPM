"""PolygonscanReadClient tests — gated on the API key; respx-mocked."""

from __future__ import annotations

from decimal import Decimal

import httpx
import respx

from elvpm_backend.config import Settings
from elvpm_backend.polymarket.polygonscan import (
    POLYGONSCAN_API_URL,
    USDC_CONTRACT_ADDRESS,
    PolygonscanReadClient,
)
from tests.conftest import TEST_FUNDER, load_fixture


def _settings(api_key: str) -> Settings:
    return Settings(
        polymarket_api_key="k",
        polymarket_api_secret="MTIzNDU2",
        polymarket_passphrase="p",
        polymarket_wallet_address="0xsigner",
        polymarket_funder_address=TEST_FUNDER,
        polygonscan_api_key=api_key,
    )


async def test_skips_gracefully_when_key_unset():
    settings = _settings("")
    assert settings.polygonscan_enabled is False
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(POLYGONSCAN_API_URL)
        async with PolygonscanReadClient(settings) as client:
            transfers = await client.get_usdc_transfers(TEST_FUNDER)
        assert transfers == []
        assert route.called is False  # no network call when ungated


async def test_parses_usdc_transfers_when_key_present():
    settings = _settings("PSCAN_KEY")
    assert settings.polygonscan_enabled is True
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(POLYGONSCAN_API_URL).mock(
            return_value=httpx.Response(200, json=load_fixture("polygonscan_tokentx.json"))
        )
        async with PolygonscanReadClient(settings) as client:
            transfers = await client.get_usdc_transfers(TEST_FUNDER)
        assert [t.value_usdc for t in transfers] == [Decimal("1000"), Decimal("250")]
        params = route.calls.last.request.url.params
        assert params["contractaddress"] == USDC_CONTRACT_ADDRESS
        assert params["address"] == TEST_FUNDER
        assert params["action"] == "tokentx"


async def test_empty_result_returns_empty_list():
    settings = _settings("PSCAN_KEY")
    with respx.mock(assert_all_called=True) as mock:
        mock.get(POLYGONSCAN_API_URL).mock(
            return_value=httpx.Response(
                200, json={"status": "0", "message": "No transactions found", "result": []}
            )
        )
        async with PolygonscanReadClient(settings) as client:
            transfers = await client.get_usdc_transfers(TEST_FUNDER)
        assert transfers == []

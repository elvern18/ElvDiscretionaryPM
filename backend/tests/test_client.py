"""PolymarketReadClient tests — respx-mocked, no live network."""

from __future__ import annotations

from decimal import Decimal

import httpx
import respx

from elvpm_backend.polymarket.client import BROWSER_USER_AGENT, PolymarketReadClient
from elvpm_backend.polymarket.models import Side
from tests.conftest import TEST_FUNDER, TEST_SIGNER, load_fixture

DATA = "https://data-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
GAMMA = "https://gamma-api.polymarket.com"


async def test_get_positions_keys_on_funder_and_sets_browser_ua(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(f"{DATA}/positions").mock(
            return_value=httpx.Response(200, json=load_fixture("positions.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            positions = await client.get_positions()
        assert len(positions) == 1
        assert positions[0].size == Decimal("11.36")
        req = route.calls.last.request
        assert req.url.params["user"] == TEST_FUNDER
        assert req.url.params["sizeThreshold"] == "0"
        assert req.headers["user-agent"] == BROWSER_USER_AGENT


async def test_get_value(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{DATA}/value").mock(
            return_value=httpx.Response(200, json=load_fixture("value.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            value = await client.get_value()
        assert value.value == Decimal("1450.20")


async def test_get_activity_single_page(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{DATA}/activity").mock(
            return_value=httpx.Response(200, json=load_fixture("activity.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            events = await client.get_activity(limit=500, offset=0)
        assert len(events) == len(load_fixture("activity.json"))


async def test_get_all_activity_paginates_until_short_page(test_settings):
    full = load_fixture("activity.json")

    def _pages(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params.get("offset", "0"))
        limit = int(request.url.params.get("limit", "2"))
        return httpx.Response(200, json=full[offset : offset + limit])

    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{DATA}/activity").mock(side_effect=_pages)
        async with PolymarketReadClient(test_settings) as client:
            events = await client.get_all_activity(page_size=2)
        # Crawls page_size chunks until a short/empty page triggers the stop.
        assert len(events) == len(full)


async def test_get_clob_trades_uses_l2_auth_on_bare_path(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(f"{CLOB}/data/trades").mock(
            return_value=httpx.Response(200, json=load_fixture("clob_trades.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            trades = await client.get_clob_trades()
        assert len(trades) == 1
        assert trades[0].side == Side.BUY
        assert trades[0].size == Decimal("11.36")
        headers = route.calls.last.request.headers
        assert headers["poly_address"] == TEST_SIGNER  # signer EOA, not funder
        assert headers["poly_api_key"] == "api-key-uuid"
        assert headers["poly_signature"]
        assert headers["poly_timestamp"]


async def test_get_prices_history(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(f"{CLOB}/prices-history").mock(
            return_value=httpx.Response(200, json=load_fixture("prices_history.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            points = await client.get_prices_history("98995001883", interval="max", fidelity=1440)
        assert len(points) == 3
        assert points[1].p == Decimal("0.064")
        params = route.calls.last.request.url.params
        assert params["market"] == "98995001883"
        assert params["fidelity"] == "1440"


async def test_get_markets_by_condition_ids(test_settings):
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(f"{GAMMA}/markets").mock(
            return_value=httpx.Response(200, json=load_fixture("gamma_markets.json"))
        )
        async with PolymarketReadClient(test_settings) as client:
            markets = await client.get_markets(condition_ids=["0x9ad70669"])
        assert markets[0].outcome_prices == ["1", "0"]
        assert route.calls.last.request.url.params["condition_ids"] == "0x9ad70669"


async def test_get_retries_on_500_then_succeeds(test_settings):
    calls = {"n": 0}

    def _flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={})
        return httpx.Response(200, json=load_fixture("value.json"))

    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{DATA}/value").mock(side_effect=_flaky)
        async with PolymarketReadClient(test_settings) as client:
            value = await client.get_value()
        assert value.value == Decimal("1450.20")
        assert calls["n"] == 2

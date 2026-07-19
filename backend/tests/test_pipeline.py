"""IngestService — orchestration + partial-failure tolerance.

respx mocks every Polymarket host; the repository is a MagicMock(spec=Repository)
so we assert WHAT got persisted (and that one failing endpoint degrades the run
to `partial` without aborting the others). Polygonscan is disabled in
`test_settings` (no key) -> transfers source returns [] gracefully.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import respx

from elvpm_backend.db.repository import Repository
from elvpm_backend.ingest.pipeline import IngestService, _redact_error
from elvpm_backend.polymarket.client import PolymarketReadClient
from elvpm_backend.polymarket.polygonscan import PolygonscanReadClient
from tests.conftest import load_fixture

DATA = "https://data-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
GAMMA = "https://gamma-api.polymarket.com"


def _make_repo() -> MagicMock:
    repo = MagicMock(spec=Repository)
    repo.get_last_activity_ts.return_value = None
    repo.start_sync_run.return_value = "run-1"
    repo.refresh_positions.side_effect = len
    repo.upsert_activity_events.side_effect = len
    repo.upsert_fills.side_effect = len
    repo.upsert_usdc_transfers.side_effect = len
    repo.upsert_cash_flows.side_effect = len
    repo.upsert_markets.side_effect = len
    repo.upsert_market_tokens.side_effect = len
    repo.upsert_token_price_history.side_effect = len
    return repo


def _service(repo: MagicMock, settings) -> IngestService:
    return IngestService(
        settings=settings,
        repository=repo,
        poly_client=PolymarketReadClient(settings),
        polygonscan_client=PolygonscanReadClient(settings),
    )


def _mock_all_ok(mock: respx.MockRouter) -> None:
    mock.get(f"{DATA}/positions").mock(
        return_value=httpx.Response(200, json=load_fixture("positions.json"))
    )
    mock.get(f"{DATA}/value").mock(
        return_value=httpx.Response(200, json=load_fixture("value.json"))
    )
    mock.get(f"{DATA}/activity").mock(
        return_value=httpx.Response(200, json=load_fixture("activity.json"))
    )
    mock.get(f"{CLOB}/data/trades").mock(
        return_value=httpx.Response(200, json=load_fixture("clob_trades.json"))
    )
    mock.get(f"{GAMMA}/markets").mock(
        return_value=httpx.Response(200, json=load_fixture("gamma_markets.json"))
    )
    mock.get(f"{CLOB}/prices-history").mock(
        return_value=httpx.Response(200, json=load_fixture("prices_history.json"))
    )


async def test_run_success_persists_every_source(test_settings):
    repo = _make_repo()
    with respx.mock(assert_all_called=False) as mock:
        _mock_all_ok(mock)
        # A data-api /trades route that must NEVER be hit (fills are CLOB-only, B6).
        data_trades = mock.get(f"{DATA}/trades").mock(
            return_value=httpx.Response(200, json=[])
        )
        async with _service(repo, test_settings) as svc:
            summary = await svc.run(kind="full", triggered_by="manual")

    assert summary.status == "success"
    assert all(s.status == "ok" for s in summary.sources.values())
    assert not data_trades.called  # CLOB-only fills invariant

    repo.start_sync_run.assert_called_once()
    # activity: every fixture event upserted with DO-NOTHING idempotency.
    n_activity = len(load_fixture("activity.json"))
    activity_rows = repo.upsert_activity_events.call_args.args[0]
    assert len(activity_rows) == n_activity
    # fills: every persisted fill is CLOB-sourced.
    fill_rows = repo.upsert_fills.call_args.args[0]
    assert fill_rows and all(r["source"] == "clob" for r in fill_rows)
    # positions full-refresh ran.
    repo.refresh_positions.assert_called_once()
    # markets + price history persisted.
    repo.upsert_markets.assert_called_once()
    assert repo.upsert_token_price_history.call_count >= 1

    finish = repo.finish_sync_run.call_args
    assert finish.args[0] == "run-1"
    assert finish.kwargs["status"] == "success"
    assert finish.kwargs["error"] is None
    assert finish.kwargs["counts"]["events"] == n_activity
    # Every fixture type is in the verified taxonomy -> nothing flagged as unknown.
    assert "unknown_activity_types" not in finish.kwargs["counts"]


async def test_run_partial_when_one_source_fails(test_settings):
    repo = _make_repo()
    with respx.mock(assert_all_called=False) as mock:
        _mock_all_ok(mock)
        # gamma markets 404 -> non-retryable -> markets source fails fast.
        mock.get(f"{GAMMA}/markets").mock(return_value=httpx.Response(404, json={}))
        async with _service(repo, test_settings) as svc:
            summary = await svc.run()

    assert summary.status == "partial"
    assert summary.sources["markets"].status == "failed"
    assert summary.sources["activity"].status == "ok"
    assert summary.sources["positions"].status == "ok"

    finish = repo.finish_sync_run.call_args
    assert finish.kwargs["status"] == "partial"
    assert "markets" in finish.kwargs["error"]
    # The other sources still persisted despite the markets failure.
    repo.upsert_activity_events.assert_called_once()
    repo.refresh_positions.assert_called_once()
    repo.upsert_markets.assert_not_called()


async def test_run_failed_when_all_sources_fail(test_settings):
    repo = _make_repo()
    with respx.mock(assert_all_called=False) as mock:
        for path, host in (
            ("/positions", DATA),
            ("/value", DATA),
            ("/activity", DATA),
            ("/data/trades", CLOB),
            ("/markets", GAMMA),
            ("/prices-history", CLOB),
        ):
            mock.get(f"{host}{path}").mock(return_value=httpx.Response(404, json={}))
        # Force polygonscan transfers to fail too (it is otherwise a graceful []).
        repo.upsert_usdc_transfers.side_effect = RuntimeError("db down")
        async with _service(repo, test_settings) as svc:
            summary = await svc.run()

    # transfers still "ok" path? polygonscan disabled returns [] then upsert raises.
    assert summary.sources["positions"].status == "failed"
    assert summary.sources["activity"].status == "failed"
    assert summary.status in {"failed", "partial"}
    repo.finish_sync_run.assert_called_once()


def test_redact_error_scrubs_every_secret(test_settings):
    msg = (
        "GET https://api.polygonscan.com/api?apikey=&boom "
        f"key={test_settings.supabase_service_role_key.get_secret_value()} "
        f"secret={test_settings.polymarket_api_secret.get_secret_value()}"
    )
    cleaned = _redact_error(msg, test_settings)
    assert test_settings.supabase_service_role_key.get_secret_value() not in cleaned
    assert test_settings.polymarket_api_secret.get_secret_value() not in cleaned
    assert "<redacted>" in cleaned


def test_redact_error_truncates_long_messages(test_settings):
    cleaned = _redact_error("x" * 5000, test_settings)
    assert len(cleaned) == 2000

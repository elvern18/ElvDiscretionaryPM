"""Shared worker test fixtures: a backend Settings factory, worker settings, and
in-memory fakes (repository + read-only connectors) so no test touches the network
or Supabase.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from elvpm_backend.config import Settings
from elvpm_backend.polymarket.models import ActivityEvent, ActivityKind, Side, ValueResp

from elvpm_worker.config import WorkerSettings

TEST_FUNDER = "0xf5fdDBCe123348"
TEST_SIGNER = "0x494Eb2A462902"


@pytest.fixture
def backend_settings() -> Settings:
    return Settings(
        polymarket_api_key="api-key-uuid",
        polymarket_api_secret="MTIzNDU2Nzg5MGFiY2RlZw==",
        polymarket_passphrase="pass-phrase",
        polymarket_wallet_address=TEST_SIGNER,
        polymarket_funder_address=TEST_FUNDER,
        polymarket_signature_type=1,
        polygonscan_api_key="",
        supabase_url="http://localhost:54321",
        supabase_service_role_key="service-role-secret",
        log_level="INFO",
    )


@pytest.fixture
def worker_settings_enabled() -> WorkerSettings:
    return WorkerSettings(
        sync_interval_seconds=900,
        revalidate_url="http://localhost:3000/api/internal/revalidate",
        revalidate_secret="reval-shared-secret",
        revalidate_tags="analytics,history",
    )


@pytest.fixture
def worker_settings_disabled() -> WorkerSettings:
    return WorkerSettings(sync_interval_seconds=900, revalidate_url="", revalidate_secret="")


# --- in-memory fakes ---------------------------------------------------------


class FakeRepository:
    """Minimal owner-scoped repository fake used by the watermark/idempotency test.

    Stores activity by `event_key` so re-ingesting the same data is idempotent, and
    derives the high-watermark from the newest stored `ts` (mirroring the real query).
    """

    def __init__(self) -> None:
        self.activity: dict[str, dict[str, Any]] = {}
        self.runs: list[dict[str, Any]] = []
        self.finished: list[dict[str, Any]] = []
        self._run_seq = 0

    # watermark ---------------------------------------------------------------
    def get_last_activity_ts(self) -> datetime | None:
        if not self.activity:
            return None
        return max(datetime.fromisoformat(r["ts"]) for r in self.activity.values())

    # sync_runs ---------------------------------------------------------------
    def start_sync_run(self, kind, *, cursor_from=None, triggered_by="scheduler") -> str:
        self._run_seq += 1
        run_id = f"run-{self._run_seq}"
        self.runs.append(
            {"id": run_id, "kind": kind, "cursor_from": cursor_from, "triggered_by": triggered_by}
        )
        return run_id

    def finish_sync_run(self, run_id, *, status, cursor_to=None, counts=None, error=None) -> None:
        self.finished.append(
            {
                "id": run_id, "status": status, "cursor_to": cursor_to,
                "counts": counts, "error": error,
            }
        )

    # upserts -----------------------------------------------------------------
    def upsert_activity_events(self, rows: list[dict[str, Any]]) -> int:
        for row in rows:
            self.activity[row["event_key"]] = row
        return len(rows)

    def refresh_positions(self, rows): return len(rows)
    def upsert_fills(self, rows): return len(rows)
    def upsert_usdc_transfers(self, rows): return len(rows)
    def upsert_cash_flows(self, rows): return len(rows)
    def upsert_markets(self, rows): return len(rows)
    def upsert_market_tokens(self, rows): return len(rows)
    def upsert_token_price_history(self, rows): return len(rows)


class FakePolyClient:
    """Read-only connector fake returning a fixed two-event activity history."""

    def __init__(self, activity: list[ActivityEvent]) -> None:
        self._activity = activity
        self.closed = False

    async def get_positions(self, **_): return []
    async def get_value(self): return ValueResp(value=Decimal("100"))
    async def get_all_activity(self, **_): return list(self._activity)
    async def get_clob_trades(self): return []
    async def get_markets(self, **_): return []
    async def get_prices_history(self, _token_id, **__): return []
    async def aclose(self) -> None: self.closed = True


class FakePolygonscanClient:
    async def get_usdc_transfers(self, _address): return []
    async def aclose(self) -> None: return None


@pytest.fixture
def fake_activity() -> list[ActivityEvent]:
    return [
        ActivityEvent(
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            type=ActivityKind.TRADE,
            side=Side.BUY,
            condition_id="cond-1",
            asset="tok-1",
            size=Decimal("10"),
            usdc_size=Decimal("1"),
            price=Decimal("0.10"),
            outcome_index=0,
            transaction_hash="0xaaa",
        ),
        ActivityEvent(
            timestamp=datetime(2026, 1, 2, tzinfo=UTC),
            type=ActivityKind.TRADE,
            side=Side.SELL,
            condition_id="cond-1",
            asset="tok-1",
            size=Decimal("4"),
            usdc_size=Decimal("0.6"),
            price=Decimal("0.15"),
            outcome_index=0,
            transaction_hash="0xbbb",
        ),
    ]

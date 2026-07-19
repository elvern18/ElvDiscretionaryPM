"""IngestService — one partial-failure-tolerant ingestion run (spec §8).

Crawls the read-only connectors (PolymarketReadClient + PolygonscanReadClient),
normalizes, and persists via the Repository using the §6 idempotency keys. Each
source is isolated: one endpoint failing degrades that source to `failed` and is
recorded per-source, but never aborts the rest. The whole run is wrapped in a
single `sync_runs` row whose status is success / partial / failed.

Secret-safety: any error string written to `sync_runs.error` is scrubbed of every
configured credential value first (httpx errors can echo the Polygonscan apikey
query param), so no secret can ever land in the audit log.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypeVar

from elvpm_backend.ingest import normalize
from elvpm_backend.logging import get_logger

if TYPE_CHECKING:
    from elvpm_backend.config import Settings
    from elvpm_backend.db.repository import Repository
    from elvpm_backend.polymarket.client import PolymarketReadClient
    from elvpm_backend.polymarket.polygonscan import PolygonscanReadClient

_log = get_logger(__name__)

T = TypeVar("T")

# Verified activity taxonomy (spec §4.2). A type outside this set cannot reach here —
# parsing hard-fails first (models.parse_activity_event) — so this is a belt-and-braces
# flag that surfaces in sync_runs.counts if the enum is ever widened without triage.
_VERIFIED_TYPES = frozenset(
    {"TRADE", "REDEEM", "YIELD", "MAKER_REBATE", "TAKER_REBATE", "REWARD"}
)


@dataclass(slots=True)
class SourceStatus:
    """Per-source outcome for one ingestion run."""

    name: str
    status: str  # 'ok' | 'failed'
    count: int = 0
    error: str | None = None


@dataclass(slots=True)
class SyncSummary:
    """Outcome of one ingestion run (mirrors the persisted sync_runs row)."""

    run_id: str | None
    status: str  # 'success' | 'partial' | 'failed'
    counts: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, SourceStatus] = field(default_factory=dict)
    error: str | None = None


def _redact_error(message: str, settings: Settings) -> str:
    """Scrub every configured credential value out of an error message."""
    secrets = [
        settings.polymarket_api_key.get_secret_value(),
        settings.polymarket_api_secret.get_secret_value(),
        settings.polymarket_passphrase.get_secret_value(),
        settings.polygonscan_api_key.get_secret_value(),
        settings.supabase_service_role_key.get_secret_value(),
    ]
    cleaned = message
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "<redacted>")
    return cleaned[:2000]


class IngestService:
    """Orchestrates a single ingestion run. Inject connectors + repository
    (tests pass fakes); use `from_settings` to build the production wiring.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        repository: Repository,
        poly_client: PolymarketReadClient,
        polygonscan_client: PolygonscanReadClient,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._poly = poly_client
        self._polygonscan = polygonscan_client
        self._funder = settings.polymarket_funder_address
        self._sources: dict[str, SourceStatus] = {}

    # --- lifecycle ---------------------------------------------------------

    async def aclose(self) -> None:
        """Close the owned read-only connectors."""
        await self._poly.aclose()
        await self._polygonscan.aclose()

    async def __aenter__(self) -> IngestService:
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.aclose()

    # --- per-source isolation ----------------------------------------------

    async def _run_source(
        self, name: str, fn: Callable[[], Awaitable[tuple[int, T]]]
    ) -> T | None:
        """Run one source, recording ok/failed; never propagates the exception."""
        try:
            count, payload = await fn()
            self._sources[name] = SourceStatus(name, "ok", count)
            return payload
        except Exception as exc:  # noqa: BLE001 - partial-failure tolerance is the point
            message = _redact_error(f"{type(exc).__name__}: {exc}", self._settings)
            self._sources[name] = SourceStatus(name, "failed", 0, message)
            _log.warning("ingest_source_failed", source=name, error=message)
            return None

    # --- the run -----------------------------------------------------------

    async def run(
        self, *, kind: str = "incremental", triggered_by: str = "scheduler"
    ) -> SyncSummary:
        cursor_from = self._repo.get_last_activity_ts()
        run_id = self._repo.start_sync_run(
            kind, cursor_from=cursor_from, triggered_by=triggered_by
        )

        counts: dict[str, Any] = {}
        condition_ids: set[str] = set()
        token_ids: set[str] = set()
        internal_tx: set[str] = set()
        cursor_to: datetime | None = cursor_from
        unknown_types: set[str] = set()

        # 2. positions snapshot (full-refresh) + /value (R4 target)
        async def _positions() -> tuple[int, None]:
            positions = await self._poly.get_positions()
            rows = [
                normalize.normalize_position(p, sync_run_id=run_id) for p in positions
            ]
            for p in positions:
                if p.condition_id:
                    condition_ids.add(p.condition_id)
                if p.asset:
                    token_ids.add(p.asset)
            n = self._repo.refresh_positions(rows)
            counts["positions"] = n
            return n, None

        await self._run_source("positions", _positions)

        async def _value() -> tuple[int, None]:
            value = await self._poly.get_value()
            counts["portfolio_value"] = normalize._dec_str(value.value)
            return 1, None

        await self._run_source("value", _value)

        # 3. incremental activity ledger (DO NOTHING on event_key)
        async def _activity() -> tuple[int, None]:
            nonlocal cursor_to
            events = await self._poly.get_all_activity()
            rows = [
                normalize.normalize_activity_event(
                    e, wallet=self._funder, sync_run_id=run_id
                )
                for e in events
            ]
            for e in events:
                if e.condition_id:
                    condition_ids.add(e.condition_id)
                if e.asset:
                    token_ids.add(e.asset)
                if e.transaction_hash:
                    internal_tx.add(e.transaction_hash)
                if e.type.value not in _VERIFIED_TYPES:
                    unknown_types.add(e.type.value)
            n = self._repo.upsert_activity_events(rows)
            counts["events"] = n
            if events:
                latest = max(e.timestamp for e in events)
                if cursor_to is None or latest > cursor_to:
                    cursor_to = latest
            return n, None

        await self._run_source("activity", _activity)

        # 4. fills enrichment — CLOB /data/trades ONLY (B6)
        async def _fills() -> tuple[int, None]:
            trades = await self._poly.get_clob_trades()
            rows = [
                normalize.normalize_fill(t, funder=self._funder, sync_run_id=run_id)
                for t in trades
            ]
            for t in trades:
                if t.market:
                    condition_ids.add(t.market)
                if t.asset_id:
                    token_ids.add(t.asset_id)
            n = self._repo.upsert_fills(rows)
            counts["fills"] = n
            return n, None

        await self._run_source("fills", _fills)

        # 5. external cash transfers (Polygonscan) -> usdc_transfers + cash_flows
        async def _transfers() -> tuple[int, None]:
            transfers = await self._polygonscan.get_usdc_transfers(self._funder)
            rows = [
                normalize.normalize_usdc_transfer(tr, sync_run_id=run_id)
                for tr in transfers
            ]
            n = self._repo.upsert_usdc_transfers(rows)
            counts["transfers"] = n
            flow_rows = normalize.classify_cash_flows(
                transfers, funder=self._funder, internal_tx_hashes=internal_tx
            )
            counts["cash_flows"] = self._repo.upsert_cash_flows(flow_rows)
            return n, None

        await self._run_source("transfers", _transfers)

        # 6. gamma market metadata (resolution) for every referenced condition_id
        async def _markets() -> tuple[int, None]:
            if not condition_ids:
                counts["markets"] = 0
                counts["market_tokens"] = 0
                return 0, None
            markets = await self._poly.get_markets(condition_ids=sorted(condition_ids))
            market_rows = [normalize.normalize_market(m) for m in markets]
            token_rows: list[dict[str, Any]] = []
            for m in markets:
                token_rows.extend(normalize.normalize_market_tokens(m))
                for tok in m.clob_token_ids:
                    if tok:
                        token_ids.add(tok)
            n = self._repo.upsert_markets(market_rows)
            counts["markets"] = n
            counts["market_tokens"] = self._repo.upsert_market_tokens(token_rows)
            return n, None

        await self._run_source("markets", _markets)

        # 7. price history per held/recently-held token (per-token isolation)
        async def _prices() -> tuple[int, None]:
            total_points = 0
            failed_tokens = 0
            for token_id in sorted(token_ids):
                try:
                    points = await self._poly.get_prices_history(token_id)
                    rows = normalize.normalize_price_points(token_id, points)
                    total_points += self._repo.upsert_token_price_history(rows)
                except Exception as exc:  # noqa: BLE001 - skip one token, keep going
                    failed_tokens += 1
                    _log.warning(
                        "prices_history_token_failed",
                        token_id=token_id,
                        error=_redact_error(str(exc), self._settings),
                    )
            counts["price_points"] = total_points
            if failed_tokens:
                counts["price_history_failed_tokens"] = failed_tokens
            return total_points, None

        await self._run_source("prices", _prices)

        # --- finalize ------------------------------------------------------
        if unknown_types:
            counts["unknown_activity_types"] = sorted(unknown_types)
        counts["sources"] = {
            name: s.status for name, s in self._sources.items()
        }

        status = self._overall_status()
        errors = [
            f"{s.name}: {s.error}"
            for s in self._sources.values()
            if s.status == "failed" and s.error
        ]
        error = "; ".join(errors) if errors else None

        self._repo.finish_sync_run(
            run_id,
            status=status,
            cursor_to=cursor_to,
            counts=counts,
            error=error,
        )

        summary = SyncSummary(
            run_id=run_id,
            status=status,
            counts=counts,
            sources=dict(self._sources),
            error=error,
        )
        _log.info("ingest_run_complete", run_id=run_id, status=status)
        return summary

    def _overall_status(self) -> str:
        statuses = [s.status for s in self._sources.values()]
        if not statuses:
            return "failed"
        if all(s == "ok" for s in statuses):
            return "success"
        if all(s == "failed" for s in statuses):
            return "failed"
        return "partial"

    # --- production wiring -------------------------------------------------

    @classmethod
    def from_settings(cls, settings: Settings) -> IngestService:
        """Build the production wiring (real connectors + repository)."""
        from elvpm_backend.db.repository import build_repository
        from elvpm_backend.polymarket.client import PolymarketReadClient
        from elvpm_backend.polymarket.polygonscan import PolygonscanReadClient

        return cls(
            settings=settings,
            repository=build_repository(settings),
            poly_client=PolymarketReadClient(settings),
            polygonscan_client=PolygonscanReadClient(settings),
        )

"""`run_sync()` — one orchestrated ingest -> recon -> metrics -> upsert run (spec §8, §12).

The worker is a THIN orchestrator: each phase is a module-level seam
(`run_ingest`/`run_recon`/`run_metrics`) so tests can patch them and assert ordering,
idempotency, partial-failure handling, and watermark advance without touching the
network or Supabase.

Lifecycle / status rules (spec §8):
- `run_ingest` (an `elvpm_backend.IngestService` run) OPENS and CLOSES the `sync_runs`
  row, advancing the watermark (`cursor_from`/`cursor_to`) and recording per-source
  ok/failed. It returns a `SyncSummary` (status: success | partial | failed).
- If ingest fully failed (or never opened a row) compute is skipped.
- Otherwise recon then metrics run. Recon stays deterministic and runs even on a
  PARTIAL ingest (computes on available data). A recon/metrics exception is non-fatal:
  it downgrades a `success` to `partial` and is recorded as a redacted message.
- The same `sync_runs` row is then re-finalized with the merged ingest+recon+metrics
  counts and the combined status.
- The web revalidate route is pinged ONLY on a clean `success` (avoid busting caches
  with half-updated analytics), and only when a URL + secret are configured.

Secret-safety: any error string written to `sync_runs.error` or logged is scrubbed of
every configured credential value first; the private key is never loaded at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
from elvpm_backend.db.repository import build_repository
from elvpm_backend.ingest.pipeline import IngestService, SyncSummary
from elvpm_backend.logging import get_logger
from elvpm_backend.metrics.engine import compute_metrics, to_metrics_rows
from elvpm_backend.recon import (
    build_events,
    fee_map_from_fills,
    fills_by_token_from_models,
    flows_from_cash_flow_rows,
    positions_oracle_from_models,
    resolutions_from_markets,
    to_daily_equity_rows,
    to_lifecycle_rows,
)
from elvpm_backend.recon import run_recon as reconstruct

from elvpm_worker.config import get_backend_settings, get_worker_settings

if TYPE_CHECKING:
    from elvpm_backend.config import Settings
    from elvpm_backend.recon import ReconResult

    from elvpm_worker.config import WorkerSettings

_log = get_logger(__name__)


# --- result types ------------------------------------------------------------


@dataclass(slots=True)
class ReconStepResult:
    """Output of the recon phase, threaded into the metrics phase."""

    recon: ReconResult
    as_of: datetime
    positions: list[Any]
    counts: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MetricsStepResult:
    """Output of the metrics phase."""

    counts: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SyncResult:
    """Outcome of one full orchestrated sync (the worker's return value)."""

    run_id: str | None
    status: str  # 'success' | 'partial' | 'failed'
    counts: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


# --- secret-safety -----------------------------------------------------------


def _redact_error(message: str, settings: Settings, worker_settings: WorkerSettings) -> str:
    """Scrub every configured credential value out of an error message."""
    secrets = [
        settings.polymarket_api_key.get_secret_value(),
        settings.polymarket_api_secret.get_secret_value(),
        settings.polymarket_passphrase.get_secret_value(),
        settings.polygonscan_api_key.get_secret_value(),
        settings.supabase_service_role_key.get_secret_value(),
        worker_settings.revalidate_secret.get_secret_value(),
    ]
    cleaned = message
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "<redacted>")
    return cleaned[:2000]


def _downgrade(status: str) -> str:
    """A non-fatal compute failure cannot UPGRADE a status; it pulls success -> partial."""
    return "partial" if status == "success" else status


def _truncated_as_of(now: datetime, interval_seconds: int) -> datetime:
    """Floor `now` to the sync cadence so re-runs in one window UPSERT in place (§6)."""
    interval = max(interval_seconds, 1)
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % interval), tz=UTC)


# --- phase seams (patched in tests) ------------------------------------------


async def run_ingest(
    settings: Settings,
    *,
    kind: str = "incremental",
    triggered_by: str = "scheduler",
    service: IngestService | None = None,
) -> SyncSummary:
    """Phase 1: crawl connectors -> normalize -> upsert; owns the `sync_runs` row.

    Delegates wholesale to `elvpm_backend.IngestService`, which manages the watermark
    (`cursor_from` from the last activity ts, `cursor_to` to the newest) and per-source
    isolation. `service` is injectable for tests; otherwise built from settings.
    """
    owned = service is None
    svc = service or IngestService.from_settings(settings)
    try:
        return await svc.run(kind=kind, triggered_by=triggered_by)
    finally:
        if owned:
            await svc.aclose()


async def run_recon(
    settings: Settings,
    *,
    run_id: str,
    as_of: datetime,
) -> ReconStepResult:
    """Phase 2: deterministic event replay -> persist daily_equity + lifecycles (§4, §8.8).

    Sources the verified models from the read-only connector and builds recon inputs via
    the backend adapters (the recon engine itself never imports the connector — strict
    layering §2.2; the worker is the only place connector + recon are wired together).
    """
    from elvpm_backend.ingest.normalize import classify_cash_flows
    from elvpm_backend.polymarket.client import PolymarketReadClient
    from elvpm_backend.polymarket.polygonscan import PolygonscanReadClient

    repo = build_repository(settings)
    funder = settings.polymarket_funder_address
    poly = PolymarketReadClient(settings)
    pgs = PolygonscanReadClient(settings)
    try:
        activity = await poly.get_all_activity()
        fills = await poly.get_clob_trades()
        positions = await poly.get_positions()
        value = await poly.get_value()

        condition_ids = {a.condition_id for a in activity if a.condition_id}
        condition_ids |= {p.condition_id for p in positions if p.condition_id}
        condition_ids |= {f.market for f in fills if f.market}
        markets = (
            await poly.get_markets(condition_ids=sorted(condition_ids))
            if condition_ids
            else []
        )

        transfers = await pgs.get_usdc_transfers(funder)
        internal_tx = {a.transaction_hash for a in activity if a.transaction_hash}
        flow_rows = classify_cash_flows(
            transfers, funder=funder, internal_tx_hashes=internal_tx
        )

        token_ids = {a.asset for a in activity if a.asset}
        token_ids |= {p.asset for p in positions if p.asset}
        token_ids |= {f.asset_id for f in fills if f.asset_id}
        price_series: dict[str, list[tuple[datetime, Any]]] = {}
        for token_id in sorted(token_ids):
            points = await poly.get_prices_history(token_id)
            if points:
                price_series[token_id] = [(pt.t, pt.p) for pt in points]

        result = reconstruct(
            events=build_events(activity),
            flows=flows_from_cash_flow_rows(flow_rows),
            resolutions=resolutions_from_markets(markets),
            price_series=price_series,
            fee_by_key=fee_map_from_fills(fills),
            fills_by_token=fills_by_token_from_models(fills),
            positions=positions_oracle_from_models(positions),
            value=value.value,
            as_of=as_of,
        )
    finally:
        await poly.aclose()
        await pgs.aclose()

    n_equity = repo.upsert_daily_equity(to_daily_equity_rows(result.points))
    n_lifecycles = repo.upsert_position_lifecycles(to_lifecycle_rows(result.lifecycles))
    counts: dict[str, Any] = {"daily_equity": n_equity, "lifecycles": n_lifecycles}
    breaches = result.breaches()
    if breaches:
        counts["recon_breaches"] = breaches
    return ReconStepResult(recon=result, as_of=as_of, positions=positions, counts=counts)


async def run_metrics(
    settings: Settings,
    *,
    run_id: str,
    recon_result: ReconStepResult,
    as_of: datetime,
) -> MetricsStepResult:
    """Phase 3: compute the §5 metrics catalog per scope -> upsert metrics_snapshot (§8.9)."""
    repo = build_repository(settings)
    blobs = compute_metrics(
        recon_result.recon, as_of=as_of, positions=recon_result.positions
    )
    rows = to_metrics_rows(blobs, sync_run_id=run_id)
    n = repo.upsert_metrics_snapshot(rows)
    return MetricsStepResult(counts={"metrics_snapshots": n})


async def finalize_run(
    settings: Settings,
    *,
    run_id: str,
    status: str,
    counts: dict[str, Any],
    error: str | None,
) -> None:
    """Re-finalize the `sync_runs` row opened by ingest with merged counts + status.

    `cursor_to` was already stamped by ingest; passing it as None here preserves it.
    """
    repo = build_repository(settings)
    repo.finish_sync_run(run_id, status=status, counts=counts, error=error)


async def revalidate_web(worker_settings: WorkerSettings) -> bool:
    """Ping the web revalidate route (§8.11). Bearer-authed; carries only cache tags.

    Returns False (no-op) when not configured. Never sends account data or secrets in
    the body — only the tag list.
    """
    if not worker_settings.revalidate_enabled:
        return False
    headers = {
        "Authorization": f"Bearer {worker_settings.revalidate_secret.get_secret_value()}"
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            worker_settings.revalidate_url,
            json={"tags": worker_settings.tags_list},
            headers=headers,
        )
        resp.raise_for_status()
    return True


# --- orchestrator ------------------------------------------------------------


async def run_sync(
    settings: Settings | None = None,
    worker_settings: WorkerSettings | None = None,
    *,
    kind: str = "incremental",
    triggered_by: str = "scheduler",
    revalidate: bool = True,
) -> SyncResult:
    """Run one full ingest -> recon -> metrics -> finalize (-> revalidate) cycle."""
    settings = settings or get_backend_settings()
    worker_settings = worker_settings or get_worker_settings()
    as_of = _truncated_as_of(
        datetime.now(tz=UTC), worker_settings.sync_interval_seconds
    )
    log = _log.bind(kind=kind, triggered_by=triggered_by)

    summary = await run_ingest(settings, kind=kind, triggered_by=triggered_by)
    run_id = summary.run_id
    counts: dict[str, Any] = dict(summary.counts)
    status = summary.status
    errors: list[str] = [summary.error] if summary.error else []

    compute_ok = status != "failed" and run_id is not None
    if not compute_ok:
        log.warning("sync_skip_compute", status=status, run_id=run_id)

    recon_result: ReconStepResult | None = None
    if compute_ok:
        try:
            recon_result = await run_recon(settings, run_id=run_id, as_of=as_of)
            counts.update(recon_result.counts)
        except Exception as exc:  # noqa: BLE001 - non-fatal: degrade, don't crash the loop
            status = _downgrade(status)
            msg = _redact_error(
                f"recon: {type(exc).__name__}: {exc}", settings, worker_settings
            )
            errors.append(msg)
            log.warning("sync_recon_failed", error=msg)

    if recon_result is not None:
        try:
            metrics = await run_metrics(
                settings, run_id=run_id, recon_result=recon_result, as_of=as_of
            )
            counts.update(metrics.counts)
        except Exception as exc:  # noqa: BLE001 - non-fatal
            status = _downgrade(status)
            msg = _redact_error(
                f"metrics: {type(exc).__name__}: {exc}", settings, worker_settings
            )
            errors.append(msg)
            log.warning("sync_metrics_failed", error=msg)

    error = "; ".join(e for e in errors if e) or None
    if run_id is not None:
        await finalize_run(
            settings, run_id=run_id, status=status, counts=counts, error=error
        )

    if revalidate and status == "success" and worker_settings.revalidate_enabled:
        try:
            await revalidate_web(worker_settings)
        except Exception as exc:  # noqa: BLE001 - revalidation is best-effort
            log.warning(
                "sync_revalidate_failed",
                error=_redact_error(
                    f"{type(exc).__name__}: {exc}", settings, worker_settings
                ),
            )

    log.info("sync_complete", run_id=run_id, status=status)
    return SyncResult(run_id=run_id, status=status, counts=counts, error=error)

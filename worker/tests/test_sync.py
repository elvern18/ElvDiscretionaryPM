"""run_sync orchestration: ordering, idempotency, partial-failure, watermark advance.

The three backend phases are patched (the worker is a thin orchestrator), so these
tests assert the SEQUENCING contract, not recon/metrics math. A separate watermark test
drives the REAL `run_ingest` against in-memory fakes.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from elvpm_backend.ingest.pipeline import IngestService, SyncSummary

from elvpm_worker import sync
from elvpm_worker.sync import (
    MetricsStepResult,
    ReconStepResult,
    _redact_error,
    _truncated_as_of,
    run_ingest,
    run_sync,
)
from tests.conftest import FakePolyClient, FakePolygonscanClient, FakeRepository


def _patch_phases(monkeypatch, calls, *, ingest, recon=None, metrics=None):
    """Patch the phase seams + finalize/revalidate, recording call order into `calls`."""
    record: dict[str, object] = {}

    async def fake_ingest(settings, *, kind, triggered_by, service=None):
        calls.append("ingest")
        record["ingest_kind"] = kind
        return ingest

    async def fake_recon(settings, *, run_id, as_of):
        calls.append("recon")
        if isinstance(recon, Exception):
            raise recon
        return recon

    async def fake_metrics(settings, *, run_id, recon_result, as_of):
        calls.append("metrics")
        if isinstance(metrics, Exception):
            raise metrics
        return metrics

    async def fake_finalize(settings, *, run_id, status, counts, error):
        calls.append("finalize")
        record["finalize"] = {"run_id": run_id, "status": status, "counts": counts, "error": error}

    async def fake_revalidate(worker_settings):
        calls.append("revalidate")
        record["revalidate"] = True
        return True

    monkeypatch.setattr(sync, "run_ingest", fake_ingest)
    monkeypatch.setattr(sync, "run_recon", fake_recon)
    monkeypatch.setattr(sync, "run_metrics", fake_metrics)
    monkeypatch.setattr(sync, "finalize_run", fake_finalize)
    monkeypatch.setattr(sync, "revalidate_web", fake_revalidate)
    return record


def _recon_result():
    return ReconStepResult(
        recon=object(), as_of=datetime.now(tz=UTC), positions=[],
        counts={"daily_equity": 5, "lifecycles": 2},
    )


async def test_runs_phases_in_order_and_merges_counts(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={"events": 3, "positions": 2}),
        recon=_recon_result(),
        metrics=MetricsStepResult(counts={"metrics_snapshots": 5}),
    )

    result = await run_sync(backend_settings, worker_settings_enabled, kind="incremental")

    assert calls == ["ingest", "recon", "metrics", "finalize", "revalidate"]
    assert result.status == "success"
    assert rec["finalize"]["status"] == "success"
    # ingest + recon + metrics counts are merged into the single sync_runs row.
    assert rec["finalize"]["counts"] == {
        "events": 3, "positions": 2, "daily_equity": 5, "lifecycles": 2, "metrics_snapshots": 5,
    }
    assert rec.get("revalidate") is True


async def test_partial_ingest_still_computes_but_skips_revalidate(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="partial", counts={"events": 1},
                           error="transfers: RateLimit"),
        recon=_recon_result(),
        metrics=MetricsStepResult(counts={"metrics_snapshots": 5}),
    )

    result = await run_sync(backend_settings, worker_settings_enabled)

    # recon still runs on available data (spec §8); status stays partial.
    assert calls == ["ingest", "recon", "metrics", "finalize"]
    assert result.status == "partial"
    assert "transfers: RateLimit" in rec["finalize"]["error"]
    assert "revalidate" not in calls  # only a clean success busts caches


async def test_recon_failure_downgrades_and_skips_metrics(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={"events": 3}),
        recon=RuntimeError("boom in replay"),
    )

    result = await run_sync(backend_settings, worker_settings_enabled)

    assert calls == ["ingest", "recon", "finalize"]  # metrics skipped, no revalidate
    assert result.status == "partial"
    assert rec["finalize"]["error"].startswith("recon: RuntimeError")
    assert rec["finalize"]["counts"] == {"events": 3}  # no recon/metrics counts merged


async def test_metrics_failure_downgrades_but_keeps_recon_counts(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={"events": 3}),
        recon=_recon_result(),
        metrics=ValueError("bad blob"),
    )

    result = await run_sync(backend_settings, worker_settings_enabled)

    assert calls == ["ingest", "recon", "metrics", "finalize"]
    assert result.status == "partial"
    assert rec["finalize"]["error"].startswith("metrics: ValueError")
    assert rec["finalize"]["counts"] == {"events": 3, "daily_equity": 5, "lifecycles": 2}


async def test_ingest_failure_skips_all_compute(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="failed", counts={}, error="all sources failed"),
    )

    result = await run_sync(backend_settings, worker_settings_enabled)

    assert calls == ["ingest", "finalize"]  # row still finalized, no compute, no revalidate
    assert result.status == "failed"
    assert rec["finalize"]["status"] == "failed"


async def test_no_run_id_skips_finalize(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id=None, status="failed", counts={}),
    )

    result = await run_sync(backend_settings, worker_settings_enabled)

    assert calls == ["ingest"]  # nothing to finalize when no row opened
    assert result.run_id is None
    assert result.status == "failed"


async def test_revalidate_disabled_is_not_called(
    monkeypatch, backend_settings, worker_settings_disabled
):
    calls: list[str] = []
    _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={"events": 1}),
        recon=_recon_result(),
        metrics=MetricsStepResult(counts={"metrics_snapshots": 5}),
    )

    await run_sync(backend_settings, worker_settings_disabled)

    assert "revalidate" not in calls  # no URL/secret -> hook disabled


async def test_revalidate_flag_off_is_not_called(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={"events": 1}),
        recon=_recon_result(),
        metrics=MetricsStepResult(counts={"metrics_snapshots": 5}),
    )

    await run_sync(backend_settings, worker_settings_enabled, revalidate=False)

    assert "revalidate" not in calls


async def test_kind_is_forwarded_to_ingest(
    monkeypatch, backend_settings, worker_settings_enabled
):
    calls: list[str] = []
    rec = _patch_phases(
        monkeypatch, calls,
        ingest=SyncSummary(run_id="R", status="success", counts={}),
        recon=_recon_result(),
        metrics=MetricsStepResult(counts={}),
    )

    await run_sync(backend_settings, worker_settings_enabled, kind="full")
    assert rec["ingest_kind"] == "full"


# --- watermark advance + idempotency via the REAL ingest path ----------------


async def test_watermark_advances_and_ingest_is_idempotent(
    backend_settings, fake_activity
):
    repo = FakeRepository()
    poly = FakePolyClient(fake_activity)
    pgs = FakePolygonscanClient()

    def make_service():
        return IngestService(
            settings=backend_settings, repository=repo, poly_client=poly, polygonscan_client=pgs
        )

    # First incremental run: no prior data -> cursor_from is None.
    s1 = await run_ingest(backend_settings, kind="incremental", service=make_service())
    # Second run over the SAME data: watermark now points at the newest event.
    s2 = await run_ingest(backend_settings, kind="incremental", service=make_service())

    newest = datetime(2026, 1, 2, tzinfo=UTC)
    assert repo.runs[0]["cursor_from"] is None
    assert repo.runs[1]["cursor_from"] == newest          # watermark advanced
    assert repo.finished[0]["cursor_to"] == newest        # cursor_to = max activity ts
    assert repo.finished[1]["cursor_to"] == newest
    # Idempotent: re-ingesting the same two events stores exactly two rows (deduped).
    assert len(repo.activity) == 2
    assert s1.status == s2.status == "success"


# --- unit helpers ------------------------------------------------------------


def test_redact_error_scrubs_all_secrets(backend_settings, worker_settings_enabled):
    raw = (
        "boom MTIzNDU2Nzg5MGFiY2RlZw== and service-role-secret "
        "and reval-shared-secret leaked"
    )
    cleaned = _redact_error(raw, backend_settings, worker_settings_enabled)
    assert "MTIzNDU2Nzg5MGFiY2RlZw==" not in cleaned
    assert "service-role-secret" not in cleaned
    assert "reval-shared-secret" not in cleaned
    assert cleaned.count("<redacted>") == 3


@pytest.mark.parametrize(
    "epoch, interval, expected_epoch",
    [
        (1_700_000_123, 900, 1_700_000_123 - (1_700_000_123 % 900)),
        (1_700_000_000, 60, 1_700_000_000 - (1_700_000_000 % 60)),
    ],
)
def test_truncated_as_of_floors_to_cadence(epoch, interval, expected_epoch):
    now = datetime.fromtimestamp(epoch, tz=UTC)
    out = _truncated_as_of(now, interval)
    assert int(out.timestamp()) == expected_epoch
    assert out.tzinfo is not None

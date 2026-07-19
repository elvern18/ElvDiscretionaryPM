"""elvpm_worker — the scheduled ingestion + recon/metrics refresh orchestrator.

A thin layer over `elvpm_backend`: it sequences ingest -> recon -> metrics, owns the
`sync_runs` lifecycle, advances watermarks, tolerates partial failure, and (optionally)
pings the web revalidate route. READ-ONLY; the Polymarket private key is never loaded.
"""

from __future__ import annotations

from elvpm_worker.config import WorkerSettings, get_backend_settings, get_worker_settings
from elvpm_worker.sync import SyncResult, run_sync

__version__ = "0.0.0"

__all__ = [
    "SyncResult",
    "WorkerSettings",
    "__version__",
    "get_backend_settings",
    "get_worker_settings",
    "run_sync",
]

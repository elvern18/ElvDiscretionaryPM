"""Ingestion: pure normalizers (connector models -> DB row dicts) + the worker
pipeline that crawls the read-only connectors and persists via the repository.

`normalize` is side-effect-free and owns the ONLY `event_key` canonicalizer
(spec §4.12). `pipeline` orchestrates one partial-failure-tolerant `sync_runs`.
"""

from __future__ import annotations

from elvpm_backend.ingest.pipeline import IngestService, SourceStatus, SyncSummary

__all__ = ["IngestService", "SourceStatus", "SyncSummary"]

"""Sync routes: POST /api/sync (enqueue only), GET /api/sync, GET /api/sync/{id}.

POST is the SOLE write in the API — it inserts a `sync_runs` row to signal the
worker and returns immediately. It NEVER runs ingestion or reconstruction inline.
There are no order/cancel/mutation endpoints anywhere (read-only is structural).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from elvpm_backend.api.deps import get_repository
from elvpm_backend.api.schemas import SyncRun, SyncTriggerResponse
from elvpm_backend.api.transform import build_sync_run
from elvpm_backend.db.repository import Repository

router = APIRouter(prefix="/api", tags=["sync"])


class SyncTriggerRequest(BaseModel):
    kind: Literal["full", "incremental"] = "incremental"


@router.post("/sync", response_model=SyncTriggerResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_sync(
    body: SyncTriggerRequest,
    repo: Repository = Depends(get_repository),
) -> SyncTriggerResponse:
    row = repo.enqueue_sync(body.kind, triggered_by="api")
    return SyncTriggerResponse(
        run_id=row["id"], status=row["status"], triggered_by=row["triggered_by"]
    )


@router.get("/sync", response_model=list[SyncRun])
def list_sync(
    limit: int = Query(20, ge=1, le=100),
    repo: Repository = Depends(get_repository),
) -> list[SyncRun]:
    return [build_sync_run(r) for r in repo.list_sync_runs(limit)]


@router.get("/sync/{run_id}", response_model=SyncRun)
def get_sync(
    run_id: UUID,
    repo: Repository = Depends(get_repository),
) -> SyncRun:
    row = repo.get_sync_run(str(run_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="sync run not found")
    return build_sync_run(row)

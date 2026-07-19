"""GET /health — liveness + DB connectivity + last sync summary (unauthenticated)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from elvpm_backend import __version__
from elvpm_backend.api.deps import get_repository
from elvpm_backend.api.schemas import Health
from elvpm_backend.api.transform import build_health
from elvpm_backend.db.repository import Repository

router = APIRouter(tags=["health"])


@router.get("/health", response_model=Health)
def health(repo: Repository = Depends(get_repository)) -> Health:
    db_ok = False
    sync_row = None
    try:
        db_ok = repo.ping()
        sync_row = repo.get_latest_sync_run()
    except Exception:  # connectivity failure → report degraded, never 500
        db_ok, sync_row = False, None
    return build_health(db_ok=db_ok, version=__version__, sync_row=sync_row)

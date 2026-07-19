"""FastAPI app factory (spec §7).

Read-only analytics API over precomputed Supabase tables. The app holds ONE
owner-scoped service-role repository on `app.state` (built in the lifespan) plus a
small in-process TTL cache. CORS is locked to `ALLOWED_ORIGINS`. All `/api/*` routes
carry optional defense-in-depth JWT auth; `/health` is open. A catch-all exception
handler returns a generic 500 so no internal detail, secret, or PII ever leaks.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.api.deps import require_auth
from elvpm_backend.api.routers import analytics, health, overview, series, sync, trades
from elvpm_backend.config import get_settings
from elvpm_backend.db.repository import Repository, build_repository, get_supabase
from elvpm_backend.logging import configure_logging, get_logger

log = get_logger("elvpm_backend.api")


def _init_repository(settings) -> Repository | None:
    """Build the owner-scoped repository; degrade gracefully if the DB is down."""
    try:
        return build_repository(settings)
    except Exception as exc:  # owner unresolved / DB unreachable
        log.warning("repository_init_degraded", error_type=type(exc).__name__)
        try:
            return Repository(get_supabase(settings), owner_id="")
        except Exception as inner:
            log.error("repository_init_failed", error_type=type(inner).__name__)
            return None


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.settings = settings
    app.state.repository = _init_repository(settings) if app.state.init_db else None
    log.info("api_startup", db_ready=app.state.repository is not None)
    yield


def create_app(*, cache_ttl: float = 30.0, init_db: bool = True) -> FastAPI:
    """Construct the FastAPI app. Tests pass `cache_ttl=0, init_db=False`."""
    app = FastAPI(title="ElvDiscretionaryPM API", version="1", lifespan=_lifespan)
    app.state.init_db = init_db
    app.state.cache = TTLCache(cache_ttl)

    settings = get_settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Log the TYPE only — never the message (it may carry data) — and return a
        # generic body so no secret/PII/stacktrace reaches the client.
        log.error("unhandled_exception", path=request.url.path, error_type=type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "internal server error"})

    app.include_router(health.router)
    protected = [Depends(require_auth)]
    for module in (overview, series, trades, analytics, sync):
        app.include_router(module.router, dependencies=protected)
    return app


app = create_app()

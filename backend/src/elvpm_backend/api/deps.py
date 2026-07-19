"""FastAPI dependencies: request-scoped repository, cache, optional JWT auth.

The API runs with the service-role Supabase client (BYPASSRLS), so the repository
is constructed with an EXPLICIT `owner_id` and every read filters on it — RLS is not
the guard here, the owner stamp is. JWT verification is DEFENSE-IN-DEPTH: it is only
enforced when BOTH a `SUPABASE_JWT_SECRET` is configured AND a Bearer token is
present, so single-owner local use is never blocked. Secrets are read via
`get_secret_value()` only here and never logged or returned.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time

from fastapi import Depends, HTTPException, Request, status

from elvpm_backend.api.cache import TTLCache
from elvpm_backend.config import Settings, get_settings
from elvpm_backend.db.repository import Repository

_CREDENTIALS_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="invalid authentication token",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_settings_dep() -> Settings:
    """Indirection so tests can override settings (e.g. to set a JWT secret)."""
    return get_settings()


def get_repository(request: Request) -> Repository:
    """Owner-scoped Repository for this request (built once on app.state)."""
    repo = getattr(request.app.state, "repository", None)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database unavailable",
        )
    return repo


def get_cache(request: Request) -> TTLCache:
    return request.app.state.cache


# --- JWT (HS256) defense-in-depth ------------------------------------------------


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_supabase_jwt(token: str, secret: str) -> dict:
    """Verify an HS256 Supabase JWT; return its claims or raise 401.

    This is only invoked when a `SUPABASE_JWT_SECRET` is configured. The shared secret
    can only verify HS256 signatures, so a token advertising any other algorithm cannot
    be authenticated and is REJECTED (401). Returning empty claims for non-HS256 here
    would be an algorithm-confusion hole: a forged RS256 token would sail past the owner
    guard as if anonymous.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise _CREDENTIALS_EXC
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
    except (ValueError, binascii.Error) as exc:
        raise _CREDENTIALS_EXC from exc
    if header.get("alg") != "HS256":
        raise _CREDENTIALS_EXC
    expected = hmac.new(
        secret.encode(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256
    ).digest()
    try:
        actual = _b64url_decode(sig_b64)
        claims = json.loads(_b64url_decode(payload_b64))
    except (ValueError, binascii.Error) as exc:
        raise _CREDENTIALS_EXC from exc
    if not hmac.compare_digest(expected, actual):
        raise _CREDENTIALS_EXC
    exp = claims.get("exp")
    if isinstance(exp, (int, float)) and time.time() > exp:
        raise _CREDENTIALS_EXC
    return claims


def require_auth(
    request: Request,
    settings: Settings = Depends(get_settings_dep),
    repo: Repository = Depends(get_repository),
) -> None:
    """Enforce JWT only when configured + presented (otherwise non-blocking)."""
    secret = settings.supabase_jwt_secret.get_secret_value()
    header = request.headers.get("authorization")
    if not secret or not header:
        return
    token = header[7:].strip() if header.lower().startswith("bearer ") else header.strip()
    claims = verify_supabase_jwt(token, secret)
    sub = claims.get("sub")
    if sub and repo.owner_id and sub != repo.owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")

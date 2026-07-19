"""FastAPI contract tests (spec §7): every route's shape + read-only + no-leak.

The repository is a STUB returning fixture rows (no Supabase, no network). Each test
builds its own app with caching disabled (`cache_ttl=0`) and `init_db=False` so the
lifespan never touches a DB. We assert: exact §7.1 response shapes, owner-scoped
read-only behaviour (the only write is POST /api/sync), optional JWT defense-in-depth,
and that unhandled errors never leak secrets/PII/stack traces.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from elvpm_backend.api.deps import get_repository, get_settings_dep
from elvpm_backend.api.main import create_app
from elvpm_backend.config import Settings

OWNER = "11111111-1111-1111-1111-111111111111"
RUN_ID = "22222222-2222-2222-2222-222222222222"


# --- fixture data ---------------------------------------------------------------


def _metrics_blob() -> dict[str, Any]:
    return {
        "scope": "all",
        "as_of": "2026-06-26T00:00:00+00:00",
        "schema_version": 1,
        "pnl": {
            "realized_pnl": "100.000000",
            "unrealized_pnl": "50.000000",
            "total_pnl": "150.000000",
            "income": "5.000000",
            "net_deposits": "1000.000000",
            "equity": "1450.200000",
            "cash": "450.200000",
            "positions_value": "1000.000000",
            "avg_capital_at_risk": "800.000000",
            "roi_pct": "0.187500",
            "total_return_pct": "0.150000",
        },
        "returns": {
            "twr_pct": "0.150000",
            "xirr_pct": 0.32,
            "annualized_return": 0.30,
            "cum_return_pct": "0.150000",
        },
        "risk": {
            "risk_universe_n": 120,
            "n_active": 120,
            "n_calendar": 210,
            "annualization_factor": 208.5,
            "marking_fallback_days": 3,
            "volatility": {"sigma": 0.02, "sigma_ann": 0.28, "ewma_sigma": 0.019},
            "sharpe": {"naive": 1.1, "lo": 0.95, "geometric": 1.05, "sr_period": 0.07},
            "sortino": 1.4,
            "omega": 1.6,
            "drawdown": {
                "max_drawdown_pct": -0.22,
                "current_drawdown_pct": -0.05,
                "ulcer_index": 0.08,
                "longest_duration_days": 14,
                "current_underwater_days": 3,
            },
            "calmar": 1.36,
            "martin": 3.75,
            "var": {
                "historical": {"var_95": 0.04, "var_99": 0.07, "cvar_95": 0.05, "cvar_99": 0.09},
                "cornish_fisher": {"var_95": 0.045, "var_99": 0.075},
                "var_95_usd": "58.008000",
                "var_99_usd": "101.514000",
                "cvar_95_usd": "72.510000",
                "cvar_99_usd": "130.518000",
            },
        },
        "winloss": {
            "closed_trips": 20,
            "wins": 12,
            "losses": 8,
            "win_rate": 0.6,
            "avg_win": "40.000000",
            "avg_loss": "25.000000",
            "payoff": 1.6,
            "profit_factor": 2.4,
            "expectancy": "14.000000",
        },
        "exposure": {
            "gross_exposure": "1000.000000",
            "net_exposure": "600.000000",
            "deployment_ratio": 0.69,
            "exposure_pct_equity": 0.6896,
            "hhi": 0.25,
            "effective_positions": 4.0,
            "top5_concentration_pct": 0.9,
            "largest_position_pct": 0.4,
            "num_positions": 6,
            "by_category": {"Sports": "600.000000", "Politics": "400.000000"},
            "by_resolution_date": {},
            "event_cluster_worst_day_loss": "400.000000",
        },
        "sizing": {},
        "calibration": {
            "n_resolved": 15,
            "brier_score": 0.21,
            "log_loss": 0.61,
            "ece": 0.07,
            "mean_edge": 0.03,
            "bins": [
                {
                    "p_lower": 0.5,
                    "p_upper": 0.6,
                    "mean_pred": 0.55,
                    "empirical_freq": 0.6,
                    "n": 5,
                    "wilson_low": 0.30,
                    "wilson_high": 0.80,
                }
            ],
        },
    }


def _daily_equity() -> list[dict[str, Any]]:
    return [
        {"day": "2026-06-20", "equity": "1000.000000", "net_flow": "1000.000000",
         "daily_return": None, "cum_return": None, "realized_pnl": "0.000000"},
        {"day": "2026-06-21", "equity": "1100.000000", "net_flow": "0",
         "daily_return": 0.10, "cum_return": 0.10, "realized_pnl": "20.000000"},
        {"day": "2026-06-22", "equity": "1050.000000", "net_flow": "0",
         "daily_return": -0.0454, "cum_return": 0.05, "realized_pnl": "10.000000"},
        {"day": "2026-06-23", "equity": "1200.000000", "net_flow": "0",
         "daily_return": 0.1428, "cum_return": 0.20, "realized_pnl": "60.000000"},
        {"day": "2026-06-24", "equity": "1150.000000", "net_flow": "0",
         "daily_return": -0.0416, "cum_return": 0.15, "realized_pnl": "55.000000"},
    ]


def _lifecycles() -> list[dict[str, Any]]:
    return [
        {"condition_id": "0xc1", "num_fills": 2, "cost_basis": "100.000000",
         "realized_pnl": "40.000000", "is_win": True, "return_pct": 0.4, "status": "closed"},
        {"condition_id": "0xc1", "num_fills": 1, "cost_basis": "50.000000",
         "realized_pnl": "-25.000000", "is_win": False, "return_pct": -0.5, "status": "closed"},
        {"condition_id": "0xc2", "num_fills": 3, "cost_basis": "200.000000",
         "realized_pnl": "60.000000", "is_win": True, "return_pct": 0.3, "status": "closed"},
    ]


def _positions() -> list[dict[str, Any]]:
    return [
        {"token_id": "t1", "condition_id": "0xc2", "outcome": "YES", "size": "100.00000000",
         "avg_price": "0.500000", "cur_price": "0.600000", "current_value": "60.000000",
         "cash_pnl": "10.000000", "percent_pnl": "0.200000", "redeemable": False,
         "as_of": "2026-06-26T00:00:00+00:00", "end_date": "2026-07-01T00:00:00+00:00"},
        {"token_id": "t2", "condition_id": "0xc1", "outcome": "NO", "size": "50.00000000",
         "avg_price": "0.400000", "cur_price": "0.300000", "current_value": "15.000000",
         "cash_pnl": "-5.000000", "percent_pnl": "-0.250000", "redeemable": True,
         "as_of": "2026-06-26T00:00:00+00:00", "end_date": None},
    ]


def _trades() -> list[dict[str, Any]]:
    return [
        {"id": 1, "ts": "2026-06-21T10:00:00+00:00", "condition_id": "0xc1", "outcome": "YES",
         "side": "BUY", "price": "0.500000", "size": "100.00000000", "usdc_amount": "50.000000",
         "transaction_hash": "0xabc", "realized_pnl": None},
        {"id": 2, "ts": "2026-06-23T09:00:00+00:00", "condition_id": "0xc2", "outcome": "YES",
         "side": "SELL", "price": "0.600000", "size": "50.00000000", "usdc_amount": "30.000000",
         "transaction_hash": "0xdef", "realized_pnl": "5.000000"},
    ]


def _markets_meta() -> dict[str, dict[str, Any]]:
    return {
        "0xc1": {"title": "Will X win?", "category": "Sports", "resolved": True,
                 "closed": True, "end_date": None},
        "0xc2": {"title": "Election?", "category": "Politics", "resolved": False,
                 "closed": False, "end_date": "2026-07-01T00:00:00+00:00"},
    }


def _sync_run() -> dict[str, Any]:
    return {
        "id": RUN_ID, "kind": "incremental", "status": "success",
        "started_at": "2026-06-26T00:00:00+00:00", "finished_at": "2026-06-26T00:05:00+00:00",
        "counts": {"events": 243}, "error": None,
    }


# --- stub repository ------------------------------------------------------------


class StubRepository:
    """Mocked repository: returns fixture rows, records read-only intent."""

    def __init__(self, *, ping_ok: bool = True, fail_metrics: bool = False) -> None:
        self.owner_id = OWNER
        self._ping_ok = ping_ok
        self._fail_metrics = fail_metrics
        self.list_trades_kwargs: dict[str, Any] | None = None
        self.enqueued: list[tuple[str, str]] = []

    def ping(self) -> bool:
        if not self._ping_ok:
            raise RuntimeError("connection refused")
        return True

    def get_latest_sync_run(self) -> dict[str, Any] | None:
        return _sync_run()

    def list_sync_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        return [_sync_run()]

    def get_sync_run(self, run_id: str) -> dict[str, Any] | None:
        return _sync_run() if run_id == RUN_ID else None

    def enqueue_sync(self, kind: str, *, triggered_by: str = "api") -> dict[str, Any]:
        self.enqueued.append((kind, triggered_by))
        return {"id": RUN_ID, "status": "running", "triggered_by": triggered_by}

    def get_latest_metrics(self, scope: str) -> dict[str, Any] | None:
        if self._fail_metrics:
            raise RuntimeError(f"boom service_role_key=SUPERSECRET owner={OWNER}")
        return _metrics_blob()

    def get_overview_counts(self) -> dict[str, int]:
        return {"open_positions": 6, "trades_count": 42, "markets_traded": 18}

    def get_daily_equity(self, *, start=None, end=None) -> list[dict[str, Any]]:
        return _daily_equity()

    def get_lifecycles(self, *, start=None, end=None) -> list[dict[str, Any]]:
        return _lifecycles()

    def list_open_positions(self, *, sort="value", redeemable_only=False) -> list[dict[str, Any]]:
        rows = _positions()
        if redeemable_only:
            rows = [r for r in rows if r["redeemable"]]
        return rows

    def get_markets_meta(self) -> dict[str, dict[str, Any]]:
        return _markets_meta()

    def get_fills_timestamps(self, *, start=None, end=None) -> list[str]:
        return ["2026-06-21T10:00:00+00:00", "2026-06-21T11:00:00+00:00",
                "2026-06-23T09:00:00+00:00"]

    def list_trades(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        self.list_trades_kwargs = kwargs
        return _trades(), 2


# --- app / client fixtures ------------------------------------------------------


def _make_client(stub: StubRepository, *, settings: Settings | None = None) -> TestClient:
    app = create_app(cache_ttl=0, init_db=False)
    app.dependency_overrides[get_repository] = lambda: stub
    if settings is not None:
        app.dependency_overrides[get_settings_dep] = lambda: settings
    return TestClient(app)


@pytest.fixture
def stub() -> StubRepository:
    return StubRepository()


@pytest.fixture
def client(stub: StubRepository):
    with _make_client(stub) as c:
        yield c


# --- health ---------------------------------------------------------------------


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db_ok"] is True
    assert body["last_sync_status"] == "success"
    assert set(body) == {"status", "version", "db_ok", "last_sync_at", "last_sync_status"}


def test_health_degraded_when_db_down():
    with _make_client(StubRepository(ping_ok=False)) as c:
        body = c.get("/health").json()
    assert body["status"] == "degraded"
    assert body["db_ok"] is False
    assert body["last_sync_at"] is None


# --- overview -------------------------------------------------------------------


def test_overview_shape_and_values(client):
    body = client.get("/api/overview").json()
    assert body["equity"] == 1450.2
    assert body["cash"] == 450.2
    assert body["total_realized_pnl"] == 100.0
    assert body["twr_pct"] == 0.15
    assert body["xirr_pct"] == 0.32
    assert body["win_rate"] == 0.6
    assert body["profit_factor"] == 2.4
    assert body["sharpe"] == 0.95  # Lo-corrected headline
    assert body["sortino"] == 1.4
    assert body["max_drawdown_pct"] == -0.22
    assert body["open_positions"] == 6
    assert body["trades_count"] == 42
    assert body["markets_traded"] == 18


@pytest.mark.parametrize("rng", ["7d", "30d", "90d", "ytd", "all"])
def test_overview_accepts_all_ranges(client, rng):
    assert client.get(f"/api/overview?range={rng}").status_code == 200


def test_overview_rejects_bad_range(client):
    assert client.get("/api/overview?range=bogus").status_code == 422


# --- equity / drawdown ----------------------------------------------------------


def test_equity_curve(client):
    body = client.get("/api/equity").json()
    assert body["resolution"] == "daily"
    assert len(body["points"]) == 5
    assert body["points"][0]["daily_return"] is None
    assert body["points"][1]["daily_return"] == 0.10
    assert body["points"][0]["equity"] == 1000.0


def test_drawdown(client):
    body = client.get("/api/drawdown").json()
    assert body["max_drawdown_pct"] < 0
    assert body["points"][-1]["peak"] == 1200.0  # running peak holds at the high
    assert body["current_drawdown_pct"] == pytest.approx(1150 / 1200 - 1, rel=1e-6)
    assert body["longest_recovery_days"] == 2  # underwater day22 → recovered day23


# --- returns histogram ----------------------------------------------------------


def test_histogram_daily(client):
    body = client.get("/api/returns/histogram?bins=4").json()
    assert body["basis"] == "daily"
    assert len(body["bins"]) == 4
    assert sum(b["count"] for b in body["bins"]) == 4  # 4 non-null daily returns


def test_histogram_per_trade(client):
    body = client.get("/api/returns/histogram?basis=per_trade&bins=5").json()
    assert body["basis"] == "per_trade"
    assert sum(b["count"] for b in body["bins"]) == 3  # 3 closed lifecycles


# --- trades / positions ---------------------------------------------------------


def test_trades_pagination_and_enrichment(client):
    body = client.get("/api/trades?limit=50").json()
    assert body["total"] == 2
    assert body["limit"] == 50 and body["offset"] == 0
    assert body["next_offset"] is None
    first = body["items"][0]
    assert first["title"] == "Will X win?"  # enriched from markets meta
    assert first["category"] == "Sports"
    assert first["side"] == "BUY"
    assert first["realized_pnl"] is None
    assert body["items"][1]["realized_pnl"] == 5.0


def test_trades_filters_passthrough(client, stub):
    client.get("/api/trades?side=BUY&category=Sports&status=closed&search=win&from=2026-06-01&to=2026-06-30")
    kw = stub.list_trades_kwargs
    assert kw["side"] == "BUY"
    assert kw["category"] == "Sports"
    assert kw["status"] == "closed"
    assert kw["search"] == "win"
    assert kw["date_from"] == "2026-06-01"
    assert kw["date_to"] == "2026-06-30"


def test_trades_limit_cap(client):
    assert client.get("/api/trades?limit=201").status_code == 422


def test_positions(client):
    body = client.get("/api/positions").json()
    assert body["count"] == 2
    assert body["total_value"] == 75.0
    assert body["total_unrealized_pnl"] == 5.0
    assert body["positions"][0]["title"] == "Election?"


def test_positions_redeemable_only(client):
    body = client.get("/api/positions?redeemable_only=true").json()
    assert body["count"] == 1
    assert body["positions"][0]["token_id"] == "t2"
    assert body["positions"][0]["redeemable"] is True


# --- breakdown / risk / calibration / calendar ----------------------------------


def test_category_breakdown(client):
    body = client.get("/api/breakdown/category").json()
    cats = {i["category"]: i for i in body["items"]}
    assert set(cats) == {"Sports", "Politics"}
    assert cats["Sports"]["realized_pnl"] == 15.0  # 40 + (-25)
    assert cats["Sports"]["trades"] == 3
    assert cats["Sports"]["win_rate"] == 0.5
    assert cats["Sports"]["exposure"] == 15.0  # open position t2
    assert cats["Politics"]["realized_pnl"] == 60.0
    assert cats["Politics"]["pnl_share_pct"] == pytest.approx(80.0)
    assert body["items"][0]["category"] == "Politics"  # sorted by realized desc


def test_risk_panel(client):
    body = client.get("/api/risk").json()
    assert body["var_95"] == 58.008
    assert body["var_method"] == "historical"
    assert body["horizon"] == "active_exposure_day"
    assert body["num_positions"] == 6
    assert body["herfindahl_index"] == 0.25
    assert body["category_concentration"]["Sports"] == pytest.approx(0.6)
    assert body["category_concentration"]["Politics"] == pytest.approx(0.4)


def test_calibration(client):
    body = client.get("/api/calibration").json()
    assert body["brier_score"] == 0.21
    assert body["n_resolved"] == 15
    assert len(body["bins"]) == 1
    assert body["bins"][0]["mean_pred"] == 0.55


def test_calendar(client):
    body = client.get("/api/calendar?year=2026").json()
    assert body["year"] == 2026
    assert body["total_pnl"] == 55.0  # per-day diffs sum
    assert len(body["cells"]) == 5
    assert body["best_day"]["realized_pnl"] == 50.0
    assert body["worst_day"]["realized_pnl"] == -10.0
    by_day = {c["day"]: c for c in body["cells"]}
    assert by_day["2026-06-21"]["trades"] == 2
    assert by_day["2026-06-23"]["trades"] == 1


# --- sync (the only write path) -------------------------------------------------


def test_sync_trigger_enqueues_only(client, stub):
    r = client.post("/api/sync", json={"kind": "full"})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "running"
    assert body["triggered_by"] == "api"
    assert UUID(body["run_id"]) == UUID(RUN_ID)
    assert stub.enqueued == [("full", "api")]  # signalled the worker, nothing more


def test_sync_list(client):
    body = client.get("/api/sync").json()
    assert isinstance(body, list)
    assert body[0]["status"] == "success"
    assert body[0]["counts"] == {"events": 243}


def test_sync_get_found_and_missing(client):
    assert client.get(f"/api/sync/{RUN_ID}").status_code == 200
    missing = "33333333-3333-3333-3333-333333333333"
    assert client.get(f"/api/sync/{missing}").status_code == 404


# --- read-only invariant --------------------------------------------------------


def _walk_routes(routes):
    for route in routes:
        yield route
        nested = getattr(route, "routes", None)
        if nested is None:
            orig = getattr(route, "original_router", None)
            nested = getattr(orig, "routes", None) if orig is not None else None
        yield from _walk_routes(nested or [])


def test_only_write_route_is_sync_trigger():
    app = create_app(cache_ttl=0, init_db=False)
    mutating = set()
    for route in _walk_routes(app.routes):
        path = getattr(route, "path", None)
        for method in getattr(route, "methods", set()) or set():
            if method in {"POST", "PUT", "PATCH", "DELETE"} and path:
                mutating.add((method, path))
    assert mutating == {("POST", "/api/sync")}


# --- error hygiene: no secret/PII/stacktrace leak -------------------------------


def test_unhandled_error_returns_generic_body():
    app = create_app(cache_ttl=0, init_db=False)
    app.dependency_overrides[get_repository] = lambda: StubRepository(fail_metrics=True)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/overview")
    assert r.status_code == 500
    body = r.json()
    assert body == {"detail": "internal server error"}
    raw = r.text
    assert "SUPERSECRET" not in raw
    assert "service_role_key" not in raw
    assert OWNER not in raw
    assert "Traceback" not in raw


# --- optional JWT defense-in-depth ----------------------------------------------


def _settings_with_jwt(secret: str) -> Settings:
    return Settings(supabase_jwt_secret=secret)


def _make_jwt(claims: dict[str, Any], secret: str) -> str:
    def seg(obj: dict[str, Any]) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    signing_input = f"{seg({'alg': 'HS256', 'typ': 'JWT'})}.{seg(claims)}"
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{base64.urlsafe_b64encode(sig).rstrip(b'=').decode()}"


def test_auth_non_blocking_without_secret(client):
    # default settings have no JWT secret → no token required (single-owner local)
    assert client.get("/api/overview").status_code == 200


def test_auth_rejects_invalid_token_when_secret_set(stub):
    with _make_client(stub, settings=_settings_with_jwt("topsecret")) as c:
        r = c.get("/api/overview", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401


def test_auth_accepts_valid_owner_token(stub):
    token = _make_jwt({"sub": OWNER, "exp": int(time.time()) + 3600}, "topsecret")
    with _make_client(stub, settings=_settings_with_jwt("topsecret")) as c:
        r = c.get("/api/overview", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


def test_auth_forbids_mismatched_subject(stub):
    token = _make_jwt({"sub": "99999999-9999-9999-9999-999999999999",
                       "exp": int(time.time()) + 3600}, "topsecret")
    with _make_client(stub, settings=_settings_with_jwt("topsecret")) as c:
        r = c.get("/api/overview", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_health_open_even_with_secret(stub):
    with _make_client(stub, settings=_settings_with_jwt("topsecret")) as c:
        assert c.get("/health").status_code == 200


def _forged_token(alg: str, claims: dict[str, Any]) -> str:
    """A token advertising `alg` with the owner's sub but no valid HS256 signature."""
    def seg(obj: dict[str, Any]) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = seg({"alg": alg, "typ": "JWT"})
    payload = seg(claims)
    forged_sig = base64.urlsafe_b64encode(b"not-a-real-signature").rstrip(b"=").decode()
    return f"{header}.{payload}.{forged_sig}"


def test_auth_rejects_forged_rs256_token_when_secret_set(stub):
    # Algorithm-confusion guard: an attacker-crafted RS256 token carrying the owner's
    # own `sub` must NOT slip past as anonymous (claims={}); it must be REJECTED (401).
    forged = _forged_token("RS256", {"sub": OWNER, "exp": int(time.time()) + 3600})
    with _make_client(stub, settings=_settings_with_jwt("topsecret")) as c:
        r = c.get("/api/overview", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401

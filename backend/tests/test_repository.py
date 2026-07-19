"""Repository — idempotent owner-scoped upserts over a FAKE supabase client.

The fake records every chained query so we can assert the exact idempotency key
(`on_conflict`), DO-NOTHING flag (`ignore_duplicates`), owner stamping, and the
positions full-refresh reconciliation — without any network or real database.
"""

from __future__ import annotations

from typing import Any

import pytest

from elvpm_backend.db import repository as repo_mod
from elvpm_backend.db.repository import Repository, build_repository, get_supabase

OWNER = "11111111-1111-1111-1111-111111111111"


class FakeResponse:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class FakeQuery:
    def __init__(self, client: FakeSupabase, table: str) -> None:
        self.client = client
        self.table = table
        self.op: str | None = None
        self.payload: Any = None
        self.kwargs: dict[str, Any] = {}
        self.filters: list[tuple] = []
        self._negate = False

    def upsert(self, json: Any, **kwargs: Any) -> FakeQuery:
        self.op, self.payload, self.kwargs = "upsert", json, kwargs
        return self

    def insert(self, json: Any, **kwargs: Any) -> FakeQuery:
        self.op, self.payload, self.kwargs = "insert", json, kwargs
        return self

    def update(self, json: Any, **kwargs: Any) -> FakeQuery:
        self.op, self.payload, self.kwargs = "update", json, kwargs
        return self

    def select(self, *cols: Any, **_kw: Any) -> FakeQuery:
        self.op = "select"
        return self

    def eq(self, col: str, val: Any) -> FakeQuery:
        self.filters.append(("not_eq" if self._negate else "eq", col, val))
        self._negate = False
        return self

    def in_(self, col: str, vals: Any) -> FakeQuery:
        self.filters.append(("not_in" if self._negate else "in", col, list(vals)))
        self._negate = False
        return self

    @property
    def not_(self) -> FakeQuery:
        self._negate = True
        return self

    def order(self, col: str, desc: bool = False) -> FakeQuery:
        self.filters.append(("order", col, desc))
        return self

    def limit(self, n: int) -> FakeQuery:
        self.filters.append(("limit", n))
        return self

    def execute(self) -> FakeResponse:
        self.client.calls.append(self)
        return FakeResponse(self.client.response_for(self.table, self.op))


class FakeSupabase:
    def __init__(self) -> None:
        self.calls: list[FakeQuery] = []
        self._responses: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def set_response(self, table: str, op: str, data: list[dict[str, Any]]) -> None:
        self._responses[(table, op)] = data

    def response_for(self, table: str, op: str | None) -> list[dict[str, Any]]:
        return self._responses.get((table, op or ""), [])

    def calls_for(self, table: str, op: str) -> list[FakeQuery]:
        return [c for c in self.calls if c.table == table and c.op == op]


@pytest.fixture
def fake() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def repo(fake: FakeSupabase) -> Repository:
    return Repository(fake, owner_id=OWNER)


# --- get_supabase factory ----------------------------------------------------


def test_get_supabase_uses_service_role_secret(test_settings, monkeypatch):
    captured: dict[str, Any] = {}

    def _fake_create(url: str, key: str) -> str:
        captured["url"] = url
        captured["key"] = key
        return "client"

    monkeypatch.setattr(repo_mod, "create_client", _fake_create)
    client = get_supabase(test_settings)
    assert client == "client"
    assert captured["url"] == test_settings.supabase_url
    assert captured["key"] == "service-role-secret"  # secret value, not the SecretStr


# --- DO-NOTHING idempotency keys --------------------------------------------


def test_activity_events_do_nothing_on_event_key(repo: Repository, fake: FakeSupabase):
    rows = [{"event_key": "k1"}, {"event_key": "k2"}]
    n = repo.upsert_activity_events(rows)
    assert n == 2
    call = fake.calls_for("activity_events", "upsert")[0]
    assert call.kwargs["on_conflict"] == "event_key"
    assert call.kwargs["ignore_duplicates"] is True
    assert all(r["owner_id"] == OWNER for r in call.payload)  # owner stamped


def test_fills_do_nothing_on_dedup_key(repo: Repository, fake: FakeSupabase):
    repo.upsert_fills([{"dedup_key": "trade-1", "source": "clob"}])
    call = fake.calls_for("fills", "upsert")[0]
    assert call.kwargs["on_conflict"] == "dedup_key"
    assert call.kwargs["ignore_duplicates"] is True


def test_usdc_transfers_do_nothing_on_transfer_key(repo: Repository, fake: FakeSupabase):
    repo.upsert_usdc_transfers([{"transfer_key": "0xabc:1"}])
    call = fake.calls_for("usdc_transfers", "upsert")[0]
    assert call.kwargs["on_conflict"] == "transfer_key"
    assert call.kwargs["ignore_duplicates"] is True


# --- DO-UPDATE keys ----------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "rows", "table", "on_conflict", "owner_scoped"),
    [
        ("upsert_markets", [{"condition_id": "c"}], "markets", "condition_id", True),
        ("upsert_market_tokens", [{"token_id": "t"}], "market_tokens", "token_id", True),
        ("upsert_cash_flows", [{"transaction_hash": "h"}], "cash_flows", "transaction_hash", True),
        (
            "upsert_token_price_history",
            [{"token_id": "t", "ts": "x"}],
            "token_price_history",
            "token_id,ts",
            False,
        ),
        ("upsert_daily_equity", [{"day": "2026-01-01"}], "daily_equity", "owner_id,day", True),
        ("upsert_metrics_snapshot", [{"scope": "all"}], "metrics_snapshot", "scope,as_of", True),
        (
            "upsert_position_lifecycles",
            [{"token_id": "t", "lifecycle_index": 0}],
            "position_lifecycles",
            "token_id,lifecycle_index",
            True,
        ),
    ],
)
def test_do_update_keys(repo, fake, method, rows, table, on_conflict, owner_scoped):
    getattr(repo, method)(rows)
    call = fake.calls_for(table, "upsert")[0]
    assert call.kwargs["on_conflict"] == on_conflict
    assert call.kwargs.get("ignore_duplicates", False) is False
    if owner_scoped:
        assert all(r["owner_id"] == OWNER for r in call.payload)
    else:
        # token_price_history is shared market data — no owner_id column.
        assert all("owner_id" not in r for r in call.payload)


# --- empty input is a no-op --------------------------------------------------


def test_empty_rows_skip_db(repo: Repository, fake: FakeSupabase):
    assert repo.upsert_activity_events([]) == 0
    assert fake.calls == []


# --- positions full-refresh reconciliation ----------------------------------


def test_refresh_positions_upserts_then_closes_absent_tokens(repo, fake):
    repo.refresh_positions([{"token_id": "tok-A"}, {"token_id": "tok-B"}])
    upsert = fake.calls_for("positions", "upsert")[0]
    assert upsert.kwargs["on_conflict"] == "token_id"
    update = fake.calls_for("positions", "update")[0]
    assert update.payload["is_open"] is False
    assert ("eq", "owner_id", OWNER) in update.filters
    assert ("not_in", "token_id", ["tok-A", "tok-B"]) in update.filters


def test_refresh_positions_empty_closes_all_open(repo, fake):
    repo.refresh_positions([])
    # No upsert (empty), but the reconcile UPDATE still runs to close everything.
    assert fake.calls_for("positions", "upsert") == []
    update = fake.calls_for("positions", "update")[0]
    assert update.payload["is_open"] is False
    assert ("eq", "owner_id", OWNER) in update.filters
    assert not any(f[0] == "not_in" for f in update.filters)  # no token exclusion


# --- watermark read ----------------------------------------------------------


def test_get_last_activity_ts_is_owner_scoped(repo, fake):
    fake.set_response("activity_events", "select", [{"ts": "2026-06-01T00:00:00+00:00"}])
    ts = repo.get_last_activity_ts()
    assert ts is not None and ts.year == 2026
    call = fake.calls_for("activity_events", "select")[0]
    assert ("eq", "owner_id", OWNER) in call.filters


def test_get_last_activity_ts_none_when_empty(repo, fake):
    assert repo.get_last_activity_ts() is None


# --- sync_runs audit ---------------------------------------------------------


def test_start_sync_run_returns_id_and_scopes_owner(repo, fake):
    fake.set_response("sync_runs", "insert", [{"id": "run-123"}])
    run_id = repo.start_sync_run("incremental", triggered_by="manual")
    assert run_id == "run-123"
    insert = fake.calls_for("sync_runs", "insert")[0]
    assert insert.payload["owner_id"] == OWNER
    assert insert.payload["status"] == "running"
    assert insert.payload["triggered_by"] == "manual"


def test_finish_sync_run_writes_status_and_owner_filter(repo, fake):
    repo.finish_sync_run(
        "run-123", status="partial", counts={"events": 5}, error="markets: boom"
    )
    update = fake.calls_for("sync_runs", "update")[0]
    assert update.payload["status"] == "partial"
    assert update.payload["counts"] == {"events": 5}
    assert update.payload["error"] == "markets: boom"
    assert ("eq", "id", "run-123") in update.filters
    assert ("eq", "owner_id", OWNER) in update.filters


# --- build_repository resolves owner from app_settings -----------------------


def test_build_repository_resolves_owner(test_settings, monkeypatch):
    fake = FakeSupabase()
    fake.set_response("app_settings", "select", [{"owner_id": OWNER}])
    monkeypatch.setattr(repo_mod, "create_client", lambda *a, **k: fake)
    repo = build_repository(test_settings)
    assert repo.owner_id == OWNER


def test_build_repository_errors_without_owner(test_settings, monkeypatch):
    monkeypatch.setattr(repo_mod, "create_client", lambda *a, **k: FakeSupabase())
    with pytest.raises(RuntimeError):
        build_repository(test_settings)

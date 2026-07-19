"""Supabase persistence layer — idempotent, owner-scoped, batched UPSERTs.

The worker uses the service-role key, which BYPASSES RLS. Therefore EVERY read
and write here filters `owner_id` explicitly (writes stamp it onto each row;
reads `.eq("owner_id", ...)`). Idempotency keys mirror supabase/migrations/
0001_init.sql exactly:

  activity_events     ON CONFLICT (event_key)        DO NOTHING
  fills               ON CONFLICT (dedup_key)        DO NOTHING
  usdc_transfers      ON CONFLICT (transfer_key)     DO NOTHING
  markets             ON CONFLICT (condition_id)     DO UPDATE
  market_tokens       ON CONFLICT (token_id)         DO UPDATE
  positions           ON CONFLICT (token_id)         DO UPDATE  (+ full-refresh reconcile)
  token_price_history ON CONFLICT (token_id, ts)     DO UPDATE  (no owner_id — shared)
  cash_flows          ON CONFLICT (transaction_hash) DO UPDATE
  daily_equity        ON CONFLICT (owner_id, day)    DO UPDATE
  metrics_snapshot    ON CONFLICT (scope, as_of)     DO UPDATE
  position_lifecycles ON CONFLICT (token_id, lifecycle_index) DO UPDATE

No secret is ever written to a row; `sync_runs.error` carries a message only.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from postgrest.types import ReturnMethod
from supabase import Client, create_client

if TYPE_CHECKING:
    from elvpm_backend.config import Settings

_BATCH_SIZE = 500


def get_supabase(settings: Settings) -> Client:
    """Factory: a service-role Supabase client (BYPASSRLS). Never logs the key."""
    return create_client(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )


def _chunks(rows: list[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def _now_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


class Repository:
    """Owner-scoped persistence over a Supabase service-role client.

    Construct directly with an explicit `owner_id` (tests inject a fake client),
    or via `build_repository(settings)` which resolves the owner from
    `app_settings`.
    """

    def __init__(self, client: Client, *, owner_id: str) -> None:
        self._client = client
        self._owner_id = owner_id

    @property
    def owner_id(self) -> str:
        return self._owner_id

    # --- internals ---------------------------------------------------------

    def _stamp_owner(self, rows: Iterable[dict[str, Any]]) -> None:
        """Force `owner_id` onto every row (never trust the caller / DB default)."""
        for row in rows:
            row["owner_id"] = self._owner_id

    def _upsert(
        self,
        table: str,
        rows: list[dict[str, Any]],
        *,
        on_conflict: str,
        ignore_duplicates: bool = False,
    ) -> int:
        """Batched UPSERT. Returns the number of rows submitted (idempotent)."""
        if not rows:
            return 0
        submitted = 0
        for chunk in _chunks(rows, _BATCH_SIZE):
            (
                self._client.table(table)
                .upsert(
                    chunk,
                    on_conflict=on_conflict,
                    ignore_duplicates=ignore_duplicates,
                    returning=ReturnMethod.minimal,
                )
                .execute()
            )
            submitted += len(chunk)
        return submitted

    # --- ledger / fills / transfers (DO NOTHING keys) ----------------------

    def upsert_activity_events(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert(
            "activity_events", rows, on_conflict="event_key", ignore_duplicates=True
        )

    def upsert_fills(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("fills", rows, on_conflict="dedup_key", ignore_duplicates=True)

    def upsert_usdc_transfers(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert(
            "usdc_transfers", rows, on_conflict="transfer_key", ignore_duplicates=True
        )

    # --- market metadata (DO UPDATE keys) ----------------------------------

    def upsert_markets(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("markets", rows, on_conflict="condition_id")

    def upsert_market_tokens(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("market_tokens", rows, on_conflict="token_id")

    def upsert_cash_flows(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("cash_flows", rows, on_conflict="transaction_hash")

    def upsert_token_price_history(self, rows: list[dict[str, Any]]) -> int:
        # Shared market data — token_price_history has NO owner_id column.
        return self._upsert("token_price_history", rows, on_conflict="token_id,ts")

    # --- positions snapshot (full-refresh) ---------------------------------

    def refresh_positions(self, rows: list[dict[str, Any]]) -> int:
        """Full-refresh: UPSERT the snapshot, then mark absent tokens closed.

        Tokens not present in the latest `/positions` pull are reconciled to
        `is_open = false` (owner-scoped). An empty snapshot closes every open row.
        """
        self._stamp_owner(rows)
        submitted = self._upsert("positions", rows, on_conflict="token_id")
        token_ids = [r["token_id"] for r in rows]
        query = (
            self._client.table("positions")
            .update({"is_open": False, "as_of": _now_iso()})
            .eq("owner_id", self._owner_id)
            .eq("is_open", True)
        )
        if token_ids:
            query = query.not_.in_("token_id", token_ids)
        query.execute()
        return submitted

    # --- computed outputs (recon/metrics use these later) ------------------

    def upsert_daily_equity(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("daily_equity", rows, on_conflict="owner_id,day")

    def upsert_position_lifecycles(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert(
            "position_lifecycles", rows, on_conflict="token_id,lifecycle_index"
        )

    def upsert_metrics_snapshot(self, rows: list[dict[str, Any]]) -> int:
        self._stamp_owner(rows)
        return self._upsert("metrics_snapshot", rows, on_conflict="scope,as_of")

    # --- watermarks / reads (owner-scoped) ---------------------------------

    def get_last_activity_ts(self) -> datetime | None:
        """High-watermark for the incremental ledger crawl (max activity ts)."""
        resp = (
            self._client.table("activity_events")
            .select("ts")
            .eq("owner_id", self._owner_id)
            .order("ts", desc=True)
            .limit(1)
            .execute()
        )
        data = resp.data or []
        if not data or not data[0].get("ts"):
            return None
        return datetime.fromisoformat(data[0]["ts"])

    # --- sync_runs audit ---------------------------------------------------

    def start_sync_run(
        self,
        kind: str,
        *,
        cursor_from: datetime | None = None,
        triggered_by: str = "scheduler",
    ) -> str:
        row: dict[str, Any] = {
            "owner_id": self._owner_id,
            "kind": kind,
            "status": "running",
            "triggered_by": triggered_by,
        }
        if cursor_from is not None:
            row["cursor_from"] = cursor_from.isoformat()
        resp = self._client.table("sync_runs").insert(row).execute()
        return resp.data[0]["id"]

    def finish_sync_run(
        self,
        run_id: str,
        *,
        status: str,
        cursor_to: datetime | None = None,
        counts: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        patch: dict[str, Any] = {
            "status": status,
            "finished_at": _now_iso(),
            "counts": counts or {},
        }
        if cursor_to is not None:
            patch["cursor_to"] = cursor_to.isoformat()
        if error:
            patch["error"] = error  # message only — never a credential value
        (
            self._client.table("sync_runs")
            .update(patch)
            .eq("id", run_id)
            .eq("owner_id", self._owner_id)
            .execute()
        )


    # --- API reads (owner-scoped pure fetchers; precomputed tables) --------
    # The FastAPI layer reads ONLY through these. Each filters owner_id
    # explicitly (service-role bypasses RLS, so the stamp is the guard) and
    # NEVER recomputes recon/metrics — it returns precomputed rows verbatim.

    def ping(self) -> bool:
        """Cheap connectivity probe (raises if the DB is unreachable)."""
        self._client.table("app_settings").select("owner_id").limit(1).execute()
        return True

    def get_latest_sync_run(self) -> dict[str, Any] | None:
        resp = (
            self._client.table("sync_runs")
            .select("*")
            .eq("owner_id", self._owner_id)
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )
        data = resp.data or []
        return data[0] if data else None

    def list_sync_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        resp = (
            self._client.table("sync_runs")
            .select("*")
            .eq("owner_id", self._owner_id)
            .order("started_at", desc=True)
            .limit(limit)
            .execute()
        )
        return resp.data or []

    def get_sync_run(self, run_id: str) -> dict[str, Any] | None:
        resp = (
            self._client.table("sync_runs")
            .select("*")
            .eq("owner_id", self._owner_id)
            .eq("id", run_id)
            .limit(1)
            .execute()
        )
        data = resp.data or []
        return data[0] if data else None

    def enqueue_sync(self, kind: str, *, triggered_by: str = "api") -> dict[str, Any]:
        """Signal the worker by inserting a sync_runs row. NEVER ingests inline."""
        run_id = self.start_sync_run(kind, triggered_by=triggered_by)
        return {"id": run_id, "status": "running", "triggered_by": triggered_by}

    def get_latest_metrics(self, scope: str) -> dict[str, Any] | None:
        """Latest precomputed metrics_snapshot blob for a window scope (§5)."""
        resp = (
            self._client.table("metrics_snapshot")
            .select("metrics")
            .eq("owner_id", self._owner_id)
            .eq("scope", scope)
            .order("as_of", desc=True)
            .limit(1)
            .execute()
        )
        data = resp.data or []
        return data[0]["metrics"] if data else None

    def get_daily_equity(
        self, *, start: date | None = None, end: date | None = None
    ) -> list[dict[str, Any]]:
        query = self._client.table("daily_equity").select("*").eq("owner_id", self._owner_id)
        if start is not None:
            query = query.gte("day", start.isoformat())
        if end is not None:
            query = query.lte("day", end.isoformat())
        return query.order("day", desc=False).execute().data or []

    def get_lifecycles(
        self, *, start: date | None = None, end: date | None = None
    ) -> list[dict[str, Any]]:
        """Closed round-trip lifecycles (the win/loss + per-trade-return unit)."""
        query = (
            self._client.table("position_lifecycles")
            .select("*")
            .eq("owner_id", self._owner_id)
            .eq("status", "closed")
        )
        if start is not None:
            query = query.gte("closed_at", start.isoformat())
        if end is not None:
            query = query.lte("closed_at", end.isoformat())
        return query.execute().data or []

    def list_open_positions(
        self, *, sort: str = "value", redeemable_only: bool = False
    ) -> list[dict[str, Any]]:
        sort_col = {"value": "current_value", "pnl": "cash_pnl", "end_date": "end_date"}.get(
            sort, "current_value"
        )
        query = (
            self._client.table("positions")
            .select("*")
            .eq("owner_id", self._owner_id)
            .eq("is_open", True)
        )
        if redeemable_only:
            query = query.eq("redeemable", True)
        descending = sort_col != "end_date"
        return query.order(sort_col, desc=descending).execute().data or []

    def get_markets_meta(self) -> dict[str, dict[str, Any]]:
        """{condition_id: {title, category, resolved, closed, end_date}} lookup."""
        resp = (
            self._client.table("markets")
            .select("condition_id,question,category,resolved,closed,end_date")
            .eq("owner_id", self._owner_id)
            .execute()
        )
        return {
            r["condition_id"]: {
                "title": r.get("question"),
                "category": r.get("category"),
                "resolved": r.get("resolved"),
                "closed": r.get("closed"),
                "end_date": r.get("end_date"),
            }
            for r in (resp.data or [])
        }

    def _count(self, table: str, refine) -> int:
        query = self._client.table(table).select("*", count="exact").eq(
            "owner_id", self._owner_id
        )
        if refine is not None:
            query = refine(query)
        resp = query.execute()
        return getattr(resp, "count", None) or 0

    def get_overview_counts(self) -> dict[str, int]:
        return {
            "open_positions": self._count("positions", lambda q: q.eq("is_open", True)),
            "trades_count": self._count("fills", None),
            "markets_traded": self._count("markets", None),
        }

    def get_fills_timestamps(
        self, *, start: date | None = None, end: date | None = None
    ) -> list[str]:
        query = self._client.table("fills").select("ts").eq("owner_id", self._owner_id)
        if start is not None:
            query = query.gte("ts", start.isoformat())
        if end is not None:
            query = query.lte("ts", end.isoformat())
        return [r["ts"] for r in (query.execute().data or []) if r.get("ts")]

    def list_trades(
        self,
        *,
        limit: int,
        offset: int,
        side: str | None = None,
        category: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Paginated fills, filterable. Returns (page_rows, total_matching)."""
        condition_ids = self._trade_condition_filter(category, status, search)
        if condition_ids is not None and not condition_ids:
            return [], 0
        query = self._client.table("fills").select("*", count="exact").eq(
            "owner_id", self._owner_id
        )
        if side is not None:
            query = query.eq("side", side)
        if date_from is not None:
            query = query.gte("ts", date_from)
        if date_to is not None:
            query = query.lte("ts", date_to)
        if condition_ids is not None:
            query = query.in_("condition_id", condition_ids)
        resp = query.order("ts", desc=True).range(offset, offset + limit - 1).execute()
        return (resp.data or [], getattr(resp, "count", None) or 0)

    def _trade_condition_filter(
        self, category: str | None, status: str | None, search: str | None
    ) -> list[str] | None:
        """Resolve condition_ids matching market-level filters, or None if no filter."""
        if not (category or status or search):
            return None
        needle = search.lower() if search else None
        out: list[str] = []
        for cid, m in self.get_markets_meta().items():
            settled = bool(m.get("resolved") or m.get("closed"))
            if category and m.get("category") != category:
                continue
            if status == "open" and settled:
                continue
            if status == "closed" and not settled:
                continue
            if needle and needle not in (m.get("title") or "").lower():
                continue
            out.append(cid)
        return out


def build_repository(settings: Settings) -> Repository:
    """Construct a Repository, resolving `owner_id` from the single app_settings row."""
    client = get_supabase(settings)
    resp = client.table("app_settings").select("owner_id").limit(1).execute()
    data = resp.data or []
    if not data:
        raise RuntimeError("app_settings has no owner row; seed it before ingesting.")
    return Repository(client, owner_id=data[0]["owner_id"])

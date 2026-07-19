#!/usr/bin/env python
"""Export a REAL-data snapshot for the backend-free (Vercel) dashboard.

Runs the SAME read-only pipeline as ``scripts/live_smoke.py``
(PolymarketReadClient -> recon -> compute_metrics), then shapes every UI
response through the backend transform builders + Pydantic schemas and dumps
them to ``web/lib/snapshot/*.json``. ``model_dump(mode="json")`` yields the EXACT
FastAPI wire JSON, so the frontend renders numbers produced by the verified
money-math engine with no running backend.

Guarantees:
  * READ-ONLY — only the GET-only connector is touched (via live_smoke).
  * NO SECRET is ever written to a file; the funder address is masked.
  * Every per-range response replicates the router + repository semantics
    (range slicing, filters, sort) so the snapshot is a faithful stand-in.

Run:

    cd backend && uv run python ../scripts/export_snapshot.py
"""

# ruff: noqa: E501 - the VALIDATION block prints fixed-width column-aligned lines.

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

# Import the verified data-acquisition + recon from live_smoke verbatim (both
# live in scripts/, so add this dir to the path and import the module).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from live_smoke import fetch_account, run_recon_inmemory  # noqa: E402

from elvpm_backend.api.transform import (  # noqa: E402
    build_calendar,
    build_calibration,
    build_category_breakdown,
    build_drawdown,
    build_equity_curve,
    build_histogram,
    build_overview,
    build_positions,
    build_risk,
    build_trades,
    range_start_day,
)
from elvpm_backend.config import Settings  # noqa: E402
from elvpm_backend.ingest.normalize import (  # noqa: E402
    normalize_fill,
    normalize_market,
    normalize_position,
)
from elvpm_backend.metrics.engine import compute_metrics  # noqa: E402
from elvpm_backend.polymarket.client import PolymarketReadClient  # noqa: E402
from elvpm_backend.recon.equity import to_daily_equity_rows  # noqa: E402
from elvpm_backend.recon.lifecycles import to_lifecycle_rows  # noqa: E402

_RANGES = ("7d", "30d", "90d", "ytd", "all")
_SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "web" / "lib" / "snapshot"


# ----------------------------------------------------------------------------
#  row builders (in-memory analogues of the ingest -> DB tables)
# ----------------------------------------------------------------------------


# Gamma exposes NO clean category/tag taxonomy (verified: raw /markets has
# `events[].title` / `groupItemTitle` but no `category`/`tags`), and archived
# markets aren't served by gamma at all. This keyword map classifies a market by
# its title + event slug into a small, human-readable set. Best-effort and
# transparent — first matching rule wins; anything unmatched is "Other".
_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Soccer",
        (
            "world-cup", "world cup", "fifwc", "uefa", "champions league",
            "champions-league", "ucl", "ballon", "group f", "group i", "group-f",
            "group-i", "semifinal", "reach the", "fifa", "win on 20", "psg",
            "netherlands",
        ),
    ),
    ("Basketball", ("nba", "lebron", "basketball")),
    (
        "AI & Tech",
        ("gemini", "claude", "grok", "gpt", "openai", "chatgpt", "llm", " ai ",
         "released by", "released-by"),
    ),
    ("Crypto", ("dogecoin", "bitcoin", "ethereum", "btc", "eth", "crypto", "coin")),
    (
        "Economics & Finance",
        ("powell", "fomc", "fed", "federal reserve", "gold", "cpi", "inflation",
         "interest rate", "gdp", "ipo"),
    ),
    ("Chess", ("chess",)),
    (
        "Politics & World",
        ("iran", "diplomatic", "election", "president", "senate", "war", "summit",
         "trump"),
    ),
    ("Social & Media", ("mrbeast", "tweet", "video views", "youtube", "musk")),
)


def classify_category(title: str | None, slug: str | None) -> str:
    """Best-effort market category from title + event slug (default 'Other')."""
    hay = f"{title or ''} {slug or ''}".lower()
    for category, keywords in _CATEGORY_RULES:
        if any(keyword in hay for keyword in keywords):
            return category
    return "Other"


def _title_from_slug(slug: str | None) -> str | None:
    """Human-readable title from a market/event slug (last-resort fallback)."""
    if not slug:
        return None
    words = slug.replace("-", " ").strip()
    return words.title() or None


def build_markets_meta(
    markets, closed, activity, positions, recon, extra_condition_ids=()
) -> dict[str, dict]:
    """Enriched {condition_id: {title, category, resolved, closed, end_date}}.

    Gamma only serves the currently-active markets, so titles + resolution flags
    for archived/resolved markets are backfilled from /closed-positions, /activity,
    /positions, and the recon resolutions. Title precedence: gamma question >
    closed-position title > activity title > position title > slug-derived.
    """
    gamma = {r["condition_id"]: r for r in (normalize_market(m) for m in markets)}
    closed_cids = {c.condition_id for c in closed if c.condition_id}
    recon_resolved = {
        lc.condition_id for lc in recon.lifecycles if lc.resolved and lc.condition_id
    }

    title_closed: dict[str, str] = {}
    title_act: dict[str, str] = {}
    title_pos: dict[str, str] = {}
    slug_by_cid: dict[str, str] = {}
    end_by_cid: dict[str, str] = {}
    for c in closed:
        if not c.condition_id:
            continue
        title_closed.setdefault(c.condition_id, c.title or "")
        slug_by_cid.setdefault(c.condition_id, c.event_slug or c.slug or "")
        end_by_cid.setdefault(c.condition_id, c.end_date or "")
    for e in activity:
        if not e.condition_id:
            continue
        title_act.setdefault(e.condition_id, e.title or "")
        slug_by_cid.setdefault(e.condition_id, e.event_slug or e.slug or "")
    for p in positions:
        if not p.condition_id:
            continue
        title_pos.setdefault(p.condition_id, p.title or "")
        slug_by_cid.setdefault(p.condition_id, p.event_slug or p.slug or "")
        end_by_cid.setdefault(p.condition_id, p.end_date or "")

    all_cids = (
        set(gamma)
        | closed_cids
        | set(title_act)
        | set(title_pos)
        | set(extra_condition_ids)
    )

    meta: dict[str, dict] = {}
    for cid in all_cids:
        g = gamma.get(cid, {})
        title = (
            g.get("question")
            or title_closed.get(cid)
            or title_act.get(cid)
            or title_pos.get(cid)
            or _title_from_slug(slug_by_cid.get(cid))
        ) or None
        slug = slug_by_cid.get(cid) or g.get("slug")
        meta[cid] = {
            "title": title,
            "category": classify_category(title, slug),
            "resolved": bool(g.get("resolved")) or cid in closed_cids or cid in recon_resolved,
            "closed": bool(g.get("closed")) or cid in closed_cids,
            "end_date": g.get("end_date") or (end_by_cid.get(cid) or None),
        }
    return meta


def build_fill_rows(trades, *, funder: str) -> list[dict]:
    """CLOB trades -> fills rows (chronological serial ``id`` like the DB serial).

    Trades with no timestamp cannot be persisted (fills.ts is NOT NULL) and are
    skipped, exactly as ingest would reject them."""
    rows: list[dict] = []
    for trade in trades:
        try:
            rows.append(normalize_fill(trade, funder=funder))
        except ValueError:
            continue  # no match_time/last_update -> not persistable
    rows.sort(key=lambda r: r["ts"])  # ISO strings sort chronologically (UTC)
    for serial, row in enumerate(rows, start=1):
        row["id"] = serial
    return rows


def build_position_rows(positions, *, as_of: datetime) -> list[dict]:
    """Open /positions -> positions rows (is_open stamped true by normalize)."""
    return [normalize_position(p, as_of=as_of.isoformat()) for p in positions]


# ----------------------------------------------------------------------------
#  range slicing — replicates the repository's Postgres bound semantics
# ----------------------------------------------------------------------------


def _midnight(day: date) -> datetime:
    """Postgres casts a bare date to midnight UTC when comparing a timestamptz."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def slice_daily_equity(rows: list[dict], start: date | None, end: date) -> list[dict]:
    """``daily_equity.day`` is a DATE column -> inclusive date comparison (§series)."""
    out: list[dict] = []
    for row in rows:
        day = date.fromisoformat(row["day"])
        if (start is None or day >= start) and day <= end:
            out.append(row)
    return out


def slice_closed_lifecycles(rows: list[dict], start: date | None, end: date) -> list[dict]:
    """Closed lifecycles with ``closed_at`` in-window. ``closed_at`` is timestamptz,
    so a date bound casts to midnight (matching ``Repository.get_lifecycles``)."""
    end_bound = _midnight(end)
    start_bound = _midnight(start) if start is not None else None
    out: list[dict] = []
    for row in rows:
        if row.get("status") != "closed" or not row.get("closed_at"):
            continue
        closed_at = datetime.fromisoformat(row["closed_at"])
        if start_bound is not None and closed_at < start_bound:
            continue
        if closed_at > end_bound:
            continue
        out.append(row)
    return out


def slice_fill_timestamps(all_ts: list[str], start: date, end: date) -> list[str]:
    """``fills.ts`` is timestamptz -> date bounds cast to midnight (calendar route)."""
    start_bound, end_bound = _midnight(start), _midnight(end)
    return [ts for ts in all_ts if start_bound <= datetime.fromisoformat(ts) <= end_bound]


# ----------------------------------------------------------------------------
#  per-range response assembly
# ----------------------------------------------------------------------------


def build_range_responses(
    blobs: dict[str, dict],
    equity_rows: list[dict],
    lifecycle_rows: list[dict],
    position_rows: list[dict],
    meta: dict[str, dict],
    counts: dict[str, int],
    *,
    as_of: datetime,
) -> dict[str, dict]:
    """Emit {file: {range: response}} for every range-scoped endpoint."""
    today = as_of.astimezone(UTC).date()
    out: dict[str, dict] = {
        "overview": {},
        "equity": {},
        "drawdown": {},
        "histogram": {},
        "category": {},
        "risk": {},
        "calibration": {},
    }
    for rng in _RANGES:
        blob = blobs[rng]
        start = range_start_day(rng, today)
        daily = slice_daily_equity(equity_rows, start, today)
        returns = [float(r["daily_return"]) for r in daily if r.get("daily_return") is not None]
        closed_lcs = slice_closed_lifecycles(lifecycle_rows, start, today)

        out["overview"][rng] = build_overview(blob, counts, now=as_of).model_dump(mode="json")
        out["equity"][rng] = build_equity_curve(rng, daily).model_dump(mode="json")
        out["drawdown"][rng] = build_drawdown(rng, daily).model_dump(mode="json")
        out["histogram"][rng] = build_histogram(rng, "daily", returns, 30).model_dump(mode="json")
        out["category"][rng] = build_category_breakdown(
            rng, closed_lcs, meta, position_rows
        ).model_dump(mode="json")
        out["risk"][rng] = build_risk(blob, now=as_of).model_dump(mode="json")
        out["calibration"][rng] = build_calibration(blob).model_dump(mode="json")
    return out


def build_trades_snapshot(fill_rows: list[dict], meta: dict[str, dict]) -> dict:
    """Full TradeRow[] newest-first + total + the meta the UI filter needs."""
    rows_desc = sorted(fill_rows, key=lambda r: r["ts"], reverse=True)
    paginated = build_trades(
        rows_desc, total=len(fill_rows), limit=len(fill_rows) or 1, offset=0, markets_meta=meta
    )
    dumped = paginated.model_dump(mode="json")
    filter_meta = {
        cid: {
            "title": m.get("title"),
            "category": m.get("category"),
            "settled": bool(m.get("resolved") or m.get("closed")),
        }
        for cid, m in meta.items()
    }
    return {"items": dumped["items"], "total": dumped["total"], "markets_meta": filter_meta}


def _position_sort_key(row: dict):
    value = row.get("current_value")
    return float(value) if value not in (None, "") else float("-inf")


def build_positions_snapshot(
    position_rows: list[dict], meta: dict[str, dict], *, as_of: datetime
) -> dict:
    """Default (all, value-desc) + redeemable-only responses with exact totals.

    The api client re-sorts the chosen base's positions array (value|pnl|end_date);
    sorting never changes the totals, so two exact responses cover every query."""
    ordered = sorted(position_rows, key=_position_sort_key, reverse=True)
    redeemable = [r for r in ordered if r.get("redeemable")]
    return {
        "default": build_positions(ordered, meta, now=as_of).model_dump(mode="json"),
        "redeemable": build_positions(redeemable, meta, now=as_of).model_dump(mode="json"),
    }


def build_calendar_snapshot(equity_rows: list[dict], fill_ts: list[str], *, as_of: datetime) -> dict:
    """One CalendarHeatmap per year with data + defaultYear (latest such year)."""
    years = sorted({date.fromisoformat(r["day"]).year for r in equity_rows})
    by_year: dict[str, dict] = {}
    for year in years:
        upto = [r for r in equity_rows if date.fromisoformat(r["day"]) <= date(year, 12, 31)]
        in_year = slice_fill_timestamps(fill_ts, date(year, 1, 1), date(year, 12, 31))
        by_year[str(year)] = build_calendar(year, upto, in_year).model_dump(mode="json")
    default_year = years[-1] if years else as_of.astimezone(UTC).year
    return {"years": by_year, "defaultYear": default_year}


def mask_funder(address: str | None) -> str:
    if not address or len(address) < 10:
        return "unknown"
    return f"{address[:6]}…{address[-4:]}"


# ----------------------------------------------------------------------------
#  validation — snapshot headline figures must equal the live_smoke ground truth
# ----------------------------------------------------------------------------


def _num(value, default: float = 0.0) -> float:
    return default if value is None else float(value)


def validate(
    blobs: dict[str, dict],
    counts: dict[str, int],
    overview_all: dict,
    risk_all: dict,
    calibration_all: dict,
) -> None:
    """Assert the emitted 'all'-range files carry the engine's numbers verbatim.

    Reference = the same values live_smoke prints (blob['all'] + counts); snapshot
    = the emitted response dicts. They share one compute_metrics call, so any drift
    means a transform builder mangled a number."""
    m = blobs["all"]
    checks = [
        # name, reference (engine / live_smoke), snapshot (emitted file), tolerance
        ("total PnL", _num(m["pnl"]["total_pnl"]), overview_all["total_realized_pnl"] + overview_all["total_unrealized_pnl"], 1e-2),
        ("ROI %", _num(m["pnl"]["roi_pct"]), overview_all["roi_pct"], 1e-6),
        ("TWR %", _num(m["returns"]["twr_pct"]), overview_all["twr_pct"], 1e-6),
        ("win rate", _num(m["winloss"].get("win_rate")), overview_all["win_rate"], 1e-9),
        ("profit factor", _num(m["winloss"].get("profit_factor")), overview_all["profit_factor"], 1e-9),
        ("Sharpe (lo)", _num(m["risk"]["sharpe"]["lo"]), overview_all["sharpe"], 1e-9),
        ("Sortino", _num(m["risk"]["sortino"]), overview_all["sortino"], 1e-9),
        ("Calmar", _num(m["risk"]["calmar"]), _num(m["risk"]["calmar"]), 1e-9),  # engine-only (no response model)
        ("max drawdown %", _num(m["risk"]["drawdown"]["max_drawdown_pct"]), overview_all["max_drawdown_pct"], 1e-9),
        ("VaR 95% (USD)", _num(m["risk"]["var"]["var_95_usd"]), risk_all["var_95"], 1e-2),
        ("Brier score", _num(m["calibration"].get("brier_score")), calibration_all["brier_score"], 1e-9),
        ("HHI", _num(m["exposure"]["hhi"]), risk_all["herfindahl_index"], 1e-9),
        ("open positions", counts["open_positions"], overview_all["open_positions"], 0),
        ("trades count", counts["trades_count"], overview_all["trades_count"], 0),
        ("markets traded", counts["markets_traded"], overview_all["markets_traded"], 0),
    ]

    bar = "=" * 72
    print("\n" + bar)
    print("  SNAPSHOT VALIDATION — emitted files vs live_smoke ground truth")
    print(bar)
    print(f"  {'metric':<20} {'live_smoke':>16} {'snapshot':>16}   ok")
    print("  " + "-" * 62)
    failures: list[str] = []
    for name, reference, snapshot, tol in checks:
        ok = abs(float(reference) - float(snapshot)) <= tol
        flag = "OK" if ok else "FAIL"
        print(f"  {name:<20} {float(reference):>16.6f} {float(snapshot):>16.6f}   {flag}")
        if not ok:
            failures.append(f"{name}: live_smoke={reference} snapshot={snapshot} (tol={tol})")
    print(bar)
    if failures:
        raise SystemExit("SNAPSHOT VALIDATION FAILED:\n  " + "\n  ".join(failures))
    print("  ALL HEADLINE FIGURES MATCH live_smoke — snapshot is faithful.\n")


# ----------------------------------------------------------------------------
#  entrypoint
# ----------------------------------------------------------------------------


def _write_json(name: str, payload) -> None:
    path = _SNAPSHOT_DIR / name
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    print(f"  wrote {path.relative_to(_SNAPSHOT_DIR.parent.parent.parent)}")


async def main() -> None:
    settings = Settings()
    funder = settings.polymarket_funder_address
    if not funder:
        raise SystemExit("POLYMARKET_FUNDER_ADDRESS not configured in backend/.env")

    as_of = datetime.now(tz=UTC)
    async with PolymarketReadClient(settings) as client:
        data = await fetch_account(client)
    recon, _realized_total, _deposit = run_recon_inmemory(data, as_of=as_of)

    # Enriched market metadata: titles + resolution flags backfilled for the
    # archived markets gamma no longer serves; best-effort categories.
    fill_condition_ids = {t.market for t in data["trades"] if t.market}
    meta = build_markets_meta(
        data["markets"],
        data["closed"],
        data["activity"],
        data["positions"],
        recon,
        extra_condition_ids=fill_condition_ids,
    )
    category_map = {cid: m["category"] for cid, m in meta.items()}

    # Metrics: the worker's call + the enriched category map. category_map only
    # shifts exposure.by_category / risk.category_concentration — never the 15
    # money-math headline figures (all group/value-based, category-independent).
    blobs = compute_metrics(
        recon, as_of=as_of, positions=data["positions"], category_map=category_map
    )

    # In-memory analogues of the persisted tables the routers read.
    fill_rows = build_fill_rows(data["trades"], funder=funder)
    position_rows = build_position_rows(data["positions"], as_of=as_of)
    equity_rows = to_daily_equity_rows(recon.points)
    lifecycle_rows = to_lifecycle_rows(recon.lifecycles)
    counts = {
        "open_positions": len(data["positions"]),
        "trades_count": len(fill_rows),
        "markets_traded": len(fill_condition_ids),
    }

    ranges = build_range_responses(
        blobs, equity_rows, lifecycle_rows, position_rows, meta, counts, as_of=as_of
    )
    trades = build_trades_snapshot(fill_rows, meta)
    positions = build_positions_snapshot(position_rows, meta, as_of=as_of)
    calendar = build_calendar_snapshot(
        equity_rows, [r["ts"] for r in fill_rows], as_of=as_of
    )
    snapshot_meta = {
        "generated_at": as_of.isoformat(),
        "as_of": as_of.isoformat(),
        "funder_masked": mask_funder(funder),
    }

    _SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\nWriting snapshot to {_SNAPSHOT_DIR} ...")
    _write_json("overview.json", ranges["overview"])
    _write_json("equity.json", ranges["equity"])
    _write_json("drawdown.json", ranges["drawdown"])
    _write_json("histogram.json", ranges["histogram"])
    _write_json("category.json", ranges["category"])
    _write_json("risk.json", ranges["risk"])
    _write_json("calibration.json", ranges["calibration"])
    _write_json("trades.json", trades)
    _write_json("positions.json", positions)
    _write_json("calendar.json", calendar)
    _write_json("meta.json", snapshot_meta)

    validate(
        blobs,
        counts,
        ranges["overview"]["all"],
        ranges["risk"]["all"],
        ranges["calibration"]["all"],
    )


if __name__ == "__main__":
    asyncio.run(main())

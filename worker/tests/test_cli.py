"""CLI: subcommand parsing + dispatch to run_sync / run_loop; exit codes."""

from __future__ import annotations

import pytest

from elvpm_worker import cli
from elvpm_worker.cli import build_parser, main
from elvpm_worker.sync import SyncResult


def test_parser_requires_a_subcommand():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_parser_sync_defaults():
    args = build_parser().parse_args(["sync"])
    assert args.command == "sync"
    assert args.kind == "incremental"
    assert args.no_revalidate is False


def test_parser_run_full_no_revalidate():
    args = build_parser().parse_args(["run", "--kind", "full", "--no-revalidate"])
    assert args.command == "run"
    assert args.kind == "full"
    assert args.no_revalidate is True


def test_sync_command_dispatches_to_run_sync(monkeypatch):
    captured: dict[str, object] = {}

    async def fake_run_sync(settings, ws, *, kind, triggered_by, revalidate):
        captured.update(kind=kind, triggered_by=triggered_by, revalidate=revalidate)
        return SyncResult(run_id="R", status="success", counts={})

    monkeypatch.setattr(cli, "run_sync", fake_run_sync)

    code = main(["sync", "--kind", "full", "--no-revalidate"])

    assert code == 0
    assert captured == {"kind": "full", "triggered_by": "cli", "revalidate": False}


def test_sync_command_nonzero_exit_on_failure(monkeypatch):
    async def fake_run_sync(*_a, **_k):
        return SyncResult(run_id="R", status="failed", counts={})

    monkeypatch.setattr(cli, "run_sync", fake_run_sync)
    assert main(["sync"]) == 1


def test_run_command_dispatches_to_run_loop(monkeypatch):
    captured: dict[str, object] = {}

    async def fake_run_loop(settings, ws, *, kind, triggered_by, revalidate):
        captured.update(kind=kind, triggered_by=triggered_by, revalidate=revalidate)
        return 0

    monkeypatch.setattr(cli, "run_loop", fake_run_loop)

    code = main(["run", "--kind", "incremental"])

    assert code == 0
    assert captured == {
        "kind": "incremental",
        "triggered_by": "scheduler",
        "revalidate": True,
    }


def test_run_command_threads_no_revalidate_to_run_loop(monkeypatch):
    # --no-revalidate on `run` must reach run_loop (it was previously dropped).
    captured: dict[str, object] = {}

    async def fake_run_loop(settings, ws, *, kind, triggered_by, revalidate):
        captured.update(kind=kind, triggered_by=triggered_by, revalidate=revalidate)
        return 0

    monkeypatch.setattr(cli, "run_loop", fake_run_loop)

    code = main(["run", "--no-revalidate"])

    assert code == 0
    assert captured["revalidate"] is False

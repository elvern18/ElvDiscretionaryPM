"""`elvpm-worker` entrypoint.

Subcommands:
  elvpm-worker sync   one-shot ingest -> recon -> metrics -> upsert, then exit.
  elvpm-worker run    the interval loop (the documented default scheduler, §8).

Both accept `--kind {incremental,full}` (full re-pages from genesis; incremental uses
watermarks) and `--no-revalidate`.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence

from elvpm_backend.logging import configure_logging, get_logger

from elvpm_worker.config import get_backend_settings, get_worker_settings
from elvpm_worker.loop import run_loop
from elvpm_worker.sync import run_sync

_log = get_logger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="elvpm-worker", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("sync", "Run one ingest/recon/metrics cycle and exit."),
        ("run", "Run the interval sync loop until interrupted."),
    ):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument(
            "--kind",
            choices=("incremental", "full"),
            default="incremental",
            help="full re-pages from genesis; incremental uses watermarks (default).",
        )
        sp.add_argument(
            "--no-revalidate",
            action="store_true",
            help="Skip the web revalidate ping after the run.",
        )
    return parser


async def _dispatch(args: argparse.Namespace) -> int:
    settings = get_backend_settings()
    worker_settings = get_worker_settings()
    revalidate = not args.no_revalidate

    if args.command == "sync":
        result = await run_sync(
            settings,
            worker_settings,
            kind=args.kind,
            triggered_by="cli",
            revalidate=revalidate,
        )
        return 0 if result.status != "failed" else 1

    await run_loop(
        settings,
        worker_settings,
        kind=args.kind,
        triggered_by="scheduler",
        revalidate=revalidate,
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(get_backend_settings().log_level)
    try:
        return asyncio.run(_dispatch(args))
    except KeyboardInterrupt:  # pragma: no cover - interactive Ctrl-C
        _log.info("worker_interrupted")
        return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

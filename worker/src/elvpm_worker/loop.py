"""The long-running interval loop (spec §8 default scheduler).

`run_loop` runs `run_sync` every `SYNC_INTERVAL_SECONDS`. Each iteration is wrapped so a
sync exception (which `run_sync` already tolerates internally) can never kill the loop;
the worst case is a logged, redacted error and a retry next interval. `max_iterations`
and the `sleep` seam exist so tests can drive a bounded loop without real sleeping.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from elvpm_backend.logging import get_logger

from elvpm_worker.config import get_backend_settings, get_worker_settings
from elvpm_worker.sync import run_sync

if TYPE_CHECKING:
    from elvpm_backend.config import Settings

    from elvpm_worker.config import WorkerSettings

_log = get_logger(__name__)

Sleeper = Callable[[float], Awaitable[None]]


async def run_loop(
    settings: Settings | None = None,
    worker_settings: WorkerSettings | None = None,
    *,
    kind: str = "incremental",
    triggered_by: str = "scheduler",
    revalidate: bool = True,
    max_iterations: int | None = None,
    sleep: Sleeper = asyncio.sleep,
) -> int:
    """Sync on an interval until cancelled (or `max_iterations` reached). Returns count."""
    settings = settings or get_backend_settings()
    worker_settings = worker_settings or get_worker_settings()
    interval = worker_settings.sync_interval_seconds
    _log.info("worker_loop_start", interval_seconds=interval, kind=kind)

    iterations = 0
    while max_iterations is None or iterations < max_iterations:
        try:
            await run_sync(
                settings,
                worker_settings,
                kind=kind,
                triggered_by=triggered_by,
                revalidate=revalidate,
            )
        except Exception as exc:  # noqa: BLE001 - keep the loop alive across run failures
            _log.error("worker_loop_iteration_failed", error=f"{type(exc).__name__}: {exc}")

        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        await sleep(interval)

    return iterations

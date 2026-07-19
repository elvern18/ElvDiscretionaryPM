"""run_loop: bounded iteration, interval sleeping, and crash resilience."""

from __future__ import annotations

from elvpm_worker import loop as loop_mod
from elvpm_worker.loop import run_loop


async def test_loop_runs_n_iterations_and_sleeps_between(
    monkeypatch, backend_settings, worker_settings_enabled
):
    runs: list[str] = []
    revalidates: list[bool] = []
    sleeps: list[float] = []

    async def fake_run_sync(settings, ws, *, kind, triggered_by, revalidate):
        runs.append(kind)
        revalidates.append(revalidate)

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(loop_mod, "run_sync", fake_run_sync)

    n = await run_loop(
        backend_settings, worker_settings_enabled, max_iterations=3, sleep=fake_sleep
    )

    assert n == 3
    assert len(runs) == 3
    # run_loop defaults revalidate=True and threads it into every run_sync call.
    assert revalidates == [True, True, True]
    # Sleeps BETWEEN iterations only (not after the final one).
    assert sleeps == [900, 900]


async def test_loop_threads_revalidate_false_into_run_sync(
    monkeypatch, backend_settings, worker_settings_enabled
):
    seen: list[bool] = []

    async def fake_run_sync(settings, ws, *, kind, triggered_by, revalidate):
        seen.append(revalidate)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(loop_mod, "run_sync", fake_run_sync)

    await run_loop(
        backend_settings,
        worker_settings_enabled,
        revalidate=False,
        max_iterations=2,
        sleep=no_sleep,
    )

    assert seen == [False, False]


async def test_loop_survives_iteration_failure(
    monkeypatch, backend_settings, worker_settings_enabled
):
    attempts = {"n": 0}

    async def boom(settings, ws, *, kind, triggered_by, revalidate):
        attempts["n"] += 1
        raise RuntimeError("transient")

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(loop_mod, "run_sync", boom)

    n = await run_loop(
        backend_settings, worker_settings_enabled, max_iterations=2, sleep=no_sleep
    )

    # A failing run is logged, not propagated; the loop completes all iterations.
    assert n == 2
    assert attempts["n"] == 2

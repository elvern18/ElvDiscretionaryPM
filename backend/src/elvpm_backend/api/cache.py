"""Tiny in-process TTL cache for read routes (spec §7).

Single-user product → no Redis. One cache instance lives on `app.state` so each app
(and each test app) is isolated. Keys are `(path, query)`; values expire after `ttl`
seconds. A non-positive `ttl` disables caching entirely (tests pass `ttl=0` so route
behaviour is observed directly, never served stale across cases).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


class TTLCache:
    def __init__(self, ttl: float = 30.0) -> None:
        self._ttl = ttl
        self._store: dict[str, tuple[float, Any]] = {}

    @property
    def enabled(self) -> bool:
        return self._ttl > 0

    def get_or_set(self, key: str, producer: Callable[[], Any]) -> Any:
        """Return the cached value for `key`, or compute + store it (if enabled)."""
        if not self.enabled:
            return producer()
        now = time.monotonic()
        hit = self._store.get(key)
        if hit is not None and hit[0] > now:
            return hit[1]
        value = producer()
        self._store[key] = (now + self._ttl, value)
        return value

    def clear(self) -> None:
        self._store.clear()

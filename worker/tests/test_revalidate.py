"""revalidate_web: Bearer-authed POST carrying only cache tags; no-op when disabled."""

from __future__ import annotations

import httpx
import pytest
import respx

from elvpm_worker.sync import revalidate_web

_URL = "http://localhost:3000/api/internal/revalidate"


@respx.mock
async def test_revalidate_posts_bearer_and_tags(worker_settings_enabled):
    route = respx.post(_URL).mock(return_value=httpx.Response(200, json={"revalidated": True}))

    ok = await revalidate_web(worker_settings_enabled)

    assert ok is True
    assert route.called
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer reval-shared-secret"
    import json

    assert json.loads(request.content) == {"tags": ["analytics", "history"]}


@respx.mock
async def test_revalidate_disabled_makes_no_request(worker_settings_disabled):
    route = respx.post(_URL)
    ok = await revalidate_web(worker_settings_disabled)
    assert ok is False
    assert not route.called


@respx.mock
async def test_revalidate_raises_on_http_error(worker_settings_enabled):
    respx.post(_URL).mock(return_value=httpx.Response(401))
    with pytest.raises(httpx.HTTPStatusError):
        await revalidate_web(worker_settings_enabled)

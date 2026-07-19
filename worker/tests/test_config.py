"""WorkerSettings: defaults, validation, derived helpers; backend reuse + secret masking."""

from __future__ import annotations

import pytest
from elvpm_backend.config import Settings

from elvpm_worker.config import WorkerSettings, get_backend_settings


def test_defaults():
    ws = WorkerSettings(_env_file=None)
    assert ws.sync_interval_seconds == 900
    assert ws.revalidate_tags == "analytics,history"
    assert ws.revalidate_enabled is False  # no url/secret by default


def test_revalidate_enabled_requires_url_and_secret():
    assert WorkerSettings(revalidate_url="http://x", revalidate_secret="s").revalidate_enabled
    assert not WorkerSettings(revalidate_url="http://x", revalidate_secret="").revalidate_enabled
    assert not WorkerSettings(revalidate_url="", revalidate_secret="s").revalidate_enabled


def test_tags_list_trims_and_drops_blanks():
    ws = WorkerSettings(revalidate_tags=" analytics , , history ")
    assert ws.tags_list == ["analytics", "history"]


def test_interval_must_be_positive():
    with pytest.raises(ValueError):
        WorkerSettings(sync_interval_seconds=0)


def test_secret_is_masked_in_repr():
    ws = WorkerSettings(revalidate_secret="super-secret-token")
    assert "super-secret-token" not in repr(ws)


def test_backend_settings_reuse_returns_backend_type():
    assert isinstance(get_backend_settings(), Settings)

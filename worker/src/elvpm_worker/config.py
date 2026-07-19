"""Worker configuration: the worker-specific knobs + reuse of backend `Settings`.

The worker shares the backend's Polymarket + Supabase config verbatim (it imports
`elvpm_backend.config.Settings` via `get_backend_settings()`), and adds only the few
fields the orchestration loop needs: the sync cadence and the (optional) web revalidate
hook. `REVALIDATE_SECRET` is a `SecretStr` so it is masked in every repr/log; it is sent
only as a Bearer header at the point of use (spec §8.11, §10).
"""

from __future__ import annotations

from functools import lru_cache

from elvpm_backend.config import Settings, get_settings
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    """Worker-only settings (env-loaded). Backend creds live in `Settings`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # How often the loop re-syncs (seconds). Default 15 min (spec §8).
    sync_interval_seconds: int = Field(default=900)

    # ---- web revalidate hook (spec §8.11) — server-only on BOTH processes ----
    # Worker -> web POST that busts the analytics/history cache tags after a sync.
    revalidate_url: str = Field(default="")
    revalidate_secret: SecretStr = Field(default=SecretStr(""))
    revalidate_tags: str = Field(default="analytics,history")

    @field_validator("sync_interval_seconds")
    @classmethod
    def _validate_interval(cls, value: int) -> int:
        if value < 1:
            raise ValueError("SYNC_INTERVAL_SECONDS must be >= 1")
        return value

    @property
    def revalidate_enabled(self) -> bool:
        """True only when BOTH a URL and a shared secret are configured."""
        return bool(self.revalidate_url and self.revalidate_secret.get_secret_value())

    @property
    def tags_list(self) -> list[str]:
        """REVALIDATE_TAGS parsed to a trimmed list (CSV in env)."""
        return [t.strip() for t in self.revalidate_tags.split(",") if t.strip()]


@lru_cache
def get_worker_settings() -> WorkerSettings:
    """Process-wide cached worker settings."""
    return WorkerSettings()


def get_backend_settings() -> Settings:
    """Reuse the backend's `Settings` (Polymarket + Supabase creds, redaction)."""
    return get_settings()

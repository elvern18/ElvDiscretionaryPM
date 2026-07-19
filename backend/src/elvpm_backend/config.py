"""Runtime configuration via pydantic-settings.

Loads ONLY what the read-only backend needs. `POLYMARKET_PRIVATE_KEY` is
intentionally NOT a field on `Settings` — there is no code path that can read,
log, persist, or return it (spec §2.4, §10). L2-HMAC read auth uses the PUBLIC
signer address (`POLYMARKET_WALLET_ADDRESS`) directly as `POLY_ADDRESS`; we never
derive an address from a key, so `eth-account` is not a dependency.

Secrets are typed `SecretStr` so they are masked in every `repr`/`str`/log.
Call `.get_secret_value()` only at the point of use (HTTP header construction).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_VALID_SIGNATURE_TYPES = frozenset({0, 1, 2})


class Settings(BaseSettings):
    """Server-side configuration. Field names map case-insensitively to env vars."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- Polymarket L2-HMAC credentials (SECRET — never log/return/persist) ----
    polymarket_api_key: SecretStr = Field(default=SecretStr(""))
    polymarket_api_secret: SecretStr = Field(default=SecretStr(""))
    polymarket_passphrase: SecretStr = Field(default=SecretStr(""))

    # ---- Polymarket addresses (PUBLIC on-chain identifiers — safe to show) ----
    # Signer EOA → used as POLY_ADDRESS in L2 headers.
    polymarket_wallet_address: str = Field(default="")
    # Proxy/Safe wallet → the data-api `?user=` query key and maker_address.
    polymarket_funder_address: str = Field(default="")
    polymarket_signature_type: int = Field(default=1)

    # ---- Polymarket hosts (defaults from spec §3) ----
    polymarket_rest_url: str = Field(default="https://clob.polymarket.com")
    polymarket_data_api_url: str = Field(default="https://data-api.polymarket.com")
    polymarket_gamma_api_url: str = Field(default="https://gamma-api.polymarket.com")

    # ---- Polygonscan (low-sensitivity; external cash-flow source). Optional. ----
    polygonscan_api_key: SecretStr = Field(default=SecretStr(""))

    # ---- Supabase (service role bypasses RLS — backend/worker only) ----
    supabase_url: str = Field(default="http://localhost:54321")
    supabase_service_role_key: SecretStr = Field(default=SecretStr(""))
    # Optional HS256 secret for defense-in-depth JWT verification on the API
    # (single-owner local use leaves this empty → auth is non-blocking).
    supabase_jwt_secret: SecretStr = Field(default=SecretStr(""))

    # ---- App ----
    allowed_origins: str = Field(default="http://localhost:3000")
    log_level: str = Field(default="INFO")

    @field_validator("polymarket_signature_type")
    @classmethod
    def _validate_signature_type(cls, value: int) -> int:
        if value not in _VALID_SIGNATURE_TYPES:
            raise ValueError(
                f"POLYMARKET_SIGNATURE_TYPE must be one of {{0, 1, 2}}; got {value}"
            )
        return value

    @property
    def allowed_origins_list(self) -> list[str]:
        """ALLOWED_ORIGINS as a parsed, trimmed list (CSV in env)."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def polygonscan_enabled(self) -> bool:
        """True only when a Polygonscan API key is configured (else skip flows)."""
        return bool(self.polygonscan_api_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    """Process-wide cached Settings, loaded from env (+ optional .env file)."""
    return Settings()

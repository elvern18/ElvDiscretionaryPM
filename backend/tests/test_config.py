"""Config tests — secret redaction + private-key absence + validation."""

from __future__ import annotations

import pytest

from elvpm_backend.config import Settings, get_settings

_SECRET_VALUES = (
    "super-secret-key",
    "super-secret-api-secret",
    "super-secret-passphrase",
    "super-secret-service-role",
    "super-secret-polygonscan",
)


def _settings_with_secrets() -> Settings:
    return Settings(
        polymarket_api_key="super-secret-key",
        polymarket_api_secret="super-secret-api-secret",
        polymarket_passphrase="super-secret-passphrase",
        polymarket_wallet_address="0xsigner",
        polymarket_funder_address="0xfunder",
        supabase_service_role_key="super-secret-service-role",
        polygonscan_api_key="super-secret-polygonscan",
    )


def test_repr_and_str_contain_no_secret_values():
    settings = _settings_with_secrets()
    rendered = repr(settings) + str(settings) + settings.model_dump_json()
    for secret in _SECRET_VALUES:
        assert secret not in rendered


def test_config_has_no_private_key_attribute():
    settings = _settings_with_secrets()
    fields = set(Settings.model_fields)
    assert not any("private_key" in f for f in fields)
    assert not hasattr(settings, "polymarket_private_key")


def test_secret_values_recoverable_at_point_of_use():
    settings = _settings_with_secrets()
    assert settings.polymarket_api_secret.get_secret_value() == "super-secret-api-secret"
    assert settings.supabase_service_role_key.get_secret_value() == "super-secret-service-role"


def test_invalid_signature_type_rejected():
    with pytest.raises(ValueError):
        Settings(polymarket_signature_type=3)


def test_allowed_origins_parsed_to_list():
    settings = Settings(allowed_origins="http://a.com, http://b.com ,")
    assert settings.allowed_origins_list == ["http://a.com", "http://b.com"]


def test_polygonscan_enabled_reflects_key_presence():
    assert Settings(polygonscan_api_key="").polygonscan_enabled is False
    assert Settings(polygonscan_api_key="x").polygonscan_enabled is True


def test_get_settings_is_cached():
    assert get_settings() is get_settings()

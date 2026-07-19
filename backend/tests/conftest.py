"""Shared test fixtures: recorded API shapes + a Settings factory.

No live network — respx mocks every host in the client tests.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from elvpm_backend.config import Settings

FIXTURES_DIR = Path(__file__).parent / "fixtures"

# A urlsafe-base64 secret used across auth/client tests (matches test_auth golden).
TEST_API_SECRET = "MTIzNDU2Nzg5MGFiY2RlZw=="
TEST_SIGNER = "0x494Eb2A462902"
TEST_FUNDER = "0xf5fdDBCe123348"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES_DIR / name).read_text())


@pytest.fixture
def fixture():
    return load_fixture


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        polymarket_api_key="api-key-uuid",
        polymarket_api_secret=TEST_API_SECRET,
        polymarket_passphrase="pass-phrase",
        polymarket_wallet_address=TEST_SIGNER,
        polymarket_funder_address=TEST_FUNDER,
        polymarket_signature_type=1,
        polymarket_rest_url="https://clob.polymarket.com",
        polymarket_data_api_url="https://data-api.polymarket.com",
        polymarket_gamma_api_url="https://gamma-api.polymarket.com",
        polygonscan_api_key="",
        supabase_url="http://localhost:54321",
        supabase_service_role_key="service-role-secret",
        allowed_origins="http://localhost:3000",
        log_level="INFO",
    )

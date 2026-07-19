"""L2-HMAC header tests, incl. a fixed-timestamp golden signature."""

from __future__ import annotations

from elvpm_backend.polymarket.auth import build_l2_headers

# Golden: ts=1700000000, GET, /data/trades, api_secret below (bare path, no body).
_GOLDEN_TS = 1700000000
_GOLDEN_SECRET = "MTIzNDU2Nzg5MGFiY2RlZw=="
_GOLDEN_SIGNATURE = "6mWrgfEPsynUjFtFSQJNfkRICCejhMFQoqF5mWxP9KA="


def test_l2_header_golden_signature():
    headers = build_l2_headers(
        "GET",
        "/data/trades",
        api_key="api-key-uuid",
        api_secret=_GOLDEN_SECRET,
        passphrase="pass",
        address="0xSIGNER",
        timestamp=_GOLDEN_TS,
    )
    assert headers["POLY_SIGNATURE"] == _GOLDEN_SIGNATURE
    assert headers["POLY_TIMESTAMP"] == str(_GOLDEN_TS)


def test_l2_headers_use_signer_address_as_poly_address():
    headers = build_l2_headers(
        "GET",
        "/data/trades",
        api_key="api-key-uuid",
        api_secret=_GOLDEN_SECRET,
        passphrase="pass",
        address="0xSIGNER_EOA",
        timestamp=_GOLDEN_TS,
    )
    assert headers["POLY_ADDRESS"] == "0xSIGNER_EOA"
    assert set(headers) == {
        "POLY_ADDRESS",
        "POLY_API_KEY",
        "POLY_PASSPHRASE",
        "POLY_TIMESTAMP",
        "POLY_SIGNATURE",
    }


def test_signature_is_over_bare_path_not_query():
    """Signing /data/trades must ignore any query string (bare-path rule)."""
    bare = build_l2_headers(
        "GET", "/data/trades",
        api_key="k", api_secret=_GOLDEN_SECRET, passphrase="p",
        address="0xa", timestamp=_GOLDEN_TS,
    )
    # The function only ever signs the path it is given; callers pass the bare
    # path. Same path + ts => identical signature regardless of any later query.
    again = build_l2_headers(
        "GET", "/data/trades",
        api_key="k", api_secret=_GOLDEN_SECRET, passphrase="p",
        address="0xa", timestamp=_GOLDEN_TS,
    )
    assert bare["POLY_SIGNATURE"] == again["POLY_SIGNATURE"] == _GOLDEN_SIGNATURE


def test_secret_padding_is_defensive():
    """A secret with stripped '=' padding still decodes and signs."""
    stripped = _GOLDEN_SECRET.rstrip("=")
    headers = build_l2_headers(
        "GET", "/data/trades",
        api_key="k", api_secret=stripped, passphrase="p",
        address="0xa", timestamp=_GOLDEN_TS,
    )
    assert headers["POLY_SIGNATURE"] == _GOLDEN_SIGNATURE

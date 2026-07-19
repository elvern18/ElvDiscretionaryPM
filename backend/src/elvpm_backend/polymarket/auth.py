"""Polymarket L2-HMAC auth — pure function, no I/O, no state, no order signing.

Ported from `predictionMarket/lib/exchanges/polymarket/auth.py::build_l2_headers`
ONLY. The order-signing code (EIP-712 / `sign_order` / `build_order_struct` /
`eth_account`) is deliberately NOT ported — this product is read-only.

L2 HMAC authenticates the HTTP request itself: HMAC-SHA256 of
`timestamp + method + path`, base64-urlsafe-encoded. Read endpoints carry no
body, and the CLOB `/data/trades` signature is over the BARE path (no query
string), per docs/research/polymarket-live-shapes.md.

`POLY_ADDRESS` is the PUBLIC signer EOA address supplied from config — it is
never derived from a private key.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time


def _decode_api_secret(api_secret: str) -> bytes:
    """Decode a urlsafe-base64 CLOB secret, padding defensively if stripped."""
    padded = api_secret + "=" * (-len(api_secret) % 4)
    return base64.urlsafe_b64decode(padded)


def build_l2_headers(
    method: str,
    path: str,
    *,
    api_key: str,
    api_secret: str,
    passphrase: str,
    address: str,
    timestamp: int | None = None,
) -> dict[str, str]:
    """Build the five POLY_* headers for an authenticated read request.

    The signature is HMAC-SHA256 of ``timestamp + method + path`` (no body for
    reads), base64-urlsafe-encoded. ``path`` must be the BARE path with no query
    string (e.g. ``"/data/trades"``). ``address`` is the public signer EOA.

    ``timestamp`` is exposed for deterministic tests; production calls omit it
    and use the current Unix second.
    """
    ts = str(int(timestamp if timestamp is not None else time.time()))
    message = ts + method + path
    key = _decode_api_secret(api_secret)
    mac = hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()
    signature = base64.urlsafe_b64encode(mac).decode("utf-8")
    return {
        "POLY_ADDRESS": address,
        "POLY_API_KEY": api_key,
        "POLY_PASSPHRASE": passphrase,
        "POLY_TIMESTAMP": ts,
        "POLY_SIGNATURE": signature,
    }

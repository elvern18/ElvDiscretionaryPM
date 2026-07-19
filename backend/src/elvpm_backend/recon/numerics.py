"""Shared exact-Decimal numerics for the reconstruction engine (spec §4.1).

Money/share state is kept at FULL Decimal precision through the entire replay;
`Q_USD`/`Q_SHARE` quantization is applied ONLY at the persistence/presentation
boundary (the `to_*_rows` builders). Never round a running accumulator.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

# Quantization scales (persistence boundary only).
Q_USD = Decimal("0.000001")  # NUMERIC(_,6)
Q_SHARE = Decimal("0.00000001")  # NUMERIC(_,8) shares
Q_RETURN = Decimal("0.00000001")  # NUMERIC(_,8) daily_return / cum_return

# Dust thresholds (spec §4.1).
DUST_SHARES = Decimal("0.000001")
DUST_USD = Decimal("0.01")

ZERO = Decimal("0")
ONE = Decimal("1")

ROUNDING = ROUND_HALF_EVEN


def to_decimal(value: Any) -> Decimal:
    """Coerce any numeric/str -> Decimal via str() (never through float)."""
    if isinstance(value, Decimal):
        return value
    if value is None or value == "":
        return ZERO
    return Decimal(str(value))


def q_usd(value: Decimal | None) -> str | None:
    """Quantize a USD Decimal to 6 dp and render as a plain (no-exponent) string."""
    if value is None:
        return None
    return format(value.quantize(Q_USD, rounding=ROUNDING), "f")


def q_share(value: Decimal | None) -> str | None:
    """Quantize a share Decimal to 8 dp and render as a plain string."""
    if value is None:
        return None
    return format(value.quantize(Q_SHARE, rounding=ROUNDING), "f")


def q_return(value: Decimal | None) -> str | None:
    """Quantize a return Decimal to 8 dp and render as a plain string."""
    if value is None:
        return None
    return format(value.quantize(Q_RETURN, rounding=ROUNDING), "f")

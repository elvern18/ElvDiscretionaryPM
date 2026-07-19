"""Pydantic v2 models for the EMPIRICALLY VERIFIED Polymarket shapes.

Source of truth: docs/research/polymarket-live-shapes.md (verified 2026-06-26).

Units (verified): data-api + gamma return human decimals already (NO 1e6
scaling); CLOB `/data/trades` sizes/prices are STRINGS -> Decimal; Polygonscan
`value` is an integer in 1e-6 USDC. All Unix timestamps are SECONDS (10-digit,
UTC); gamma dates are ISO-8601 strings. Money math is exact Decimal, never float.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

# --- coercion helpers --------------------------------------------------------

def _to_decimal(value: Any) -> Any:
    """Coerce str/int/float -> Decimal via str() (no float artifacts). '' -> 0."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        return Decimal(stripped) if stripped else Decimal("0")
    return Decimal(str(value))


def _to_datetime_secs(value: Any) -> Any:
    """Coerce Unix SECONDS (int/str) -> timezone-aware UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromtimestamp(int(value), tz=UTC)


def _to_usdc_from_micros(value: Any) -> Any:
    """Coerce an integer 1e-6 USDC string/int -> Decimal USDC."""
    if value is None or value == "":
        return None
    return Decimal(str(value)) / Decimal(10**6)


def _json_str_list(value: Any) -> Any:
    """Parse a gamma JSON-string array (e.g. '["Yes","No"]') -> list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        if not value.strip():
            return []
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return []
        return parsed if isinstance(parsed, list) else []
    return []


Dec = Annotated[Decimal, BeforeValidator(_to_decimal)]
OptDec = Annotated[Decimal | None, BeforeValidator(_to_decimal)]
TsSecs = Annotated[datetime, BeforeValidator(_to_datetime_secs)]
OptTsSecs = Annotated[datetime | None, BeforeValidator(_to_datetime_secs)]
UsdcMicros = Annotated[Decimal, BeforeValidator(_to_usdc_from_micros)]
StrList = Annotated[list[str], BeforeValidator(_json_str_list)]


# --- enums -------------------------------------------------------------------

class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class ActivityKind(StrEnum):
    """Activity taxonomy. Unknown members are a HARD failure by design — see
    `parse_activity_event`; an unclassified type has no defined cash/PnL effect.
    """

    TRADE = "TRADE"
    REDEEM = "REDEEM"
    YIELD = "YIELD"
    MAKER_REBATE = "MAKER_REBATE"
    TAKER_REBATE = "TAKER_REBATE"
    REWARD = "REWARD"


def _opt_side(value: Any) -> Any:
    """REDEEM/YIELD rows carry side='' -> None."""
    if value is None or value == "":
        return None
    return value


OptSide = Annotated[Side | None, BeforeValidator(_opt_side)]


# --- base --------------------------------------------------------------------

class _ApiModel(BaseModel):
    """Permissive base: accept camelCase aliases, ignore unknown fields."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")


# --- data-api models ---------------------------------------------------------

class Position(_ApiModel):
    """Current OPEN position (data-api /positions). Ingest the FULL payload."""

    proxy_wallet: str = Field(default="", alias="proxyWallet")
    asset: str = ""  # tokenId
    condition_id: str = Field(default="", alias="conditionId")
    size: Dec = Decimal("0")
    avg_price: Dec = Field(default=Decimal("0"), alias="avgPrice")
    cur_price: Dec = Field(default=Decimal("0"), alias="curPrice")
    initial_value: Dec = Field(default=Decimal("0"), alias="initialValue")
    current_value: Dec = Field(default=Decimal("0"), alias="currentValue")
    cash_pnl: Dec = Field(default=Decimal("0"), alias="cashPnl")
    percent_pnl: Dec = Field(default=Decimal("0"), alias="percentPnl")
    realized_pnl: Dec = Field(default=Decimal("0"), alias="realizedPnl")
    percent_realized_pnl: Dec = Field(default=Decimal("0"), alias="percentRealizedPnl")
    total_bought: Dec = Field(default=Decimal("0"), alias="totalBought")
    redeemable: bool = False
    mergeable: bool = False
    negative_risk: bool = Field(default=False, alias="negativeRisk")
    outcome: str = ""
    outcome_index: int = Field(default=0, alias="outcomeIndex")
    opposite_outcome: str = Field(default="", alias="oppositeOutcome")
    opposite_asset: str = Field(default="", alias="oppositeAsset")
    end_date: str = Field(default="", alias="endDate")
    title: str = ""
    slug: str = ""
    icon: str = ""
    event_id: str = Field(default="", alias="eventId")
    event_slug: str = Field(default="", alias="eventSlug")


class ClosedPosition(_ApiModel):
    """Historical closed position with authoritative realizedPnl + close ts."""

    proxy_wallet: str = Field(default="", alias="proxyWallet")
    asset: str = ""
    condition_id: str = Field(default="", alias="conditionId")
    avg_price: Dec = Field(default=Decimal("0"), alias="avgPrice")
    total_bought: Dec = Field(default=Decimal("0"), alias="totalBought")
    realized_pnl: Dec = Field(default=Decimal("0"), alias="realizedPnl")
    cur_price: Dec = Field(default=Decimal("0"), alias="curPrice")
    outcome: str = ""
    outcome_index: int = Field(default=0, alias="outcomeIndex")
    opposite_outcome: str = Field(default="", alias="oppositeOutcome")
    opposite_asset: str = Field(default="", alias="oppositeAsset")
    title: str = ""
    slug: str = ""
    icon: str = ""
    event_slug: str = Field(default="", alias="eventSlug")
    end_date: str = Field(default="", alias="endDate")
    timestamp: OptTsSecs = None


class ActivityEvent(_ApiModel):
    """Canonical ledger spine row (data-api /activity). Verified 6-type taxonomy.

    Parse rows through `parse_activity_event` rather than `model_validate` so an
    unrecognized `type` fails with the offending type + event identity named.
    """

    timestamp: TsSecs
    type: ActivityKind
    side: OptSide = None
    condition_id: str = Field(default="", alias="conditionId")
    asset: str = ""  # tokenId ('' for REDEEM/income)
    size: Dec = Decimal("0")
    usdc_size: Dec = Field(default=Decimal("0"), alias="usdcSize")
    price: Dec = Decimal("0")
    outcome: str = ""
    outcome_index: int = Field(default=0, alias="outcomeIndex")
    transaction_hash: str = Field(default="", alias="transactionHash")
    title: str = ""
    slug: str = ""
    event_slug: str = Field(default="", alias="eventSlug")


class ValueResp(_ApiModel):
    """data-api /value -> [{user, value}]. Current open-position USD total."""

    user: str = ""
    value: Dec = Decimal("0")


# --- activity parse boundary -------------------------------------------------

_UNKNOWN_TYPE_HINT = (
    "an unclassified type has no defined cash/PnL effect, so it MUST NOT be "
    "skipped or defaulted. Verify the real payload, then add it to ActivityKind "
    "+ recon EventType and classify it (e.g. replay._INCOME_TYPES)"
)


class ActivityParseError(ValueError):
    """An `/activity` row could not be parsed into an `ActivityEvent`.

    Raised in place of a bare pydantic `ValidationError` so the offending `type`
    and the row's identity are named up front. This adds diagnosability ONLY —
    the failure is still hard, which is deliberate: silently dropping or
    defaulting an unrecognized activity type would corrupt the money math.
    """


def _row_identity(row: Mapping[str, Any]) -> str:
    """Public identifying fields of an activity row (never secrets)."""
    return f"tx={row.get('transactionHash')!r} ts={row.get('timestamp')!r}"


def parse_activity_event(row: Mapping[str, Any]) -> ActivityEvent:
    """Validate one `/activity` row, naming the offending type on failure."""
    try:
        return ActivityEvent.model_validate(row)
    except ValidationError as exc:
        if any(err.get("loc") == ("type",) for err in exc.errors()):
            raise ActivityParseError(
                f"unknown /activity type {row.get('type')!r} "
                f"({_row_identity(row)}): {_UNKNOWN_TYPE_HINT}"
            ) from exc
        raise ActivityParseError(
            f"unparseable /activity row type={row.get('type')!r} "
            f"({_row_identity(row)}): {exc}"
        ) from exc


# --- CLOB models -------------------------------------------------------------

class ClobTrade(_ApiModel):
    """Authoritative fill from CLOB /data/trades (sole-persisted fill source).

    size/price are strings on the wire -> Decimal. fee_rate_bps is a string too.
    """

    id: str = ""
    taker_order_id: str = ""
    market: str = ""  # conditionId
    asset_id: str = ""  # tokenId
    side: OptSide = None
    size: Dec = Decimal("0")
    price: Dec = Decimal("0")
    fee_rate_bps: Dec = Decimal("0")
    status: str = ""
    match_time: OptTsSecs = None
    last_update: OptTsSecs = None
    outcome: str = ""
    bucket_index: int | None = None
    owner: str = ""
    maker_address: str = ""
    transaction_hash: str = ""


class PricePoint(_ApiModel):
    """One point of CLOB /prices-history {history:[{t,p}]}. t=Unix secs."""

    t: TsSecs
    p: Dec


# --- gamma models ------------------------------------------------------------

class GammaMarket(_ApiModel):
    """gamma /markets object. JSON-string array fields parsed to lists."""

    id: str = ""
    question: str = ""
    condition_id: str = Field(default="", alias="conditionId")
    slug: str = ""
    end_date: str = Field(default="", alias="endDate")  # ISO-8601 string
    start_date: str = Field(default="", alias="startDate")
    closed: bool = False
    active: bool = False
    outcomes: StrList = Field(default_factory=list)
    outcome_prices: StrList = Field(default_factory=list, alias="outcomePrices")
    uma_resolution_status: str = Field(default="", alias="umaResolutionStatus")
    neg_risk: bool = Field(default=False, alias="negRisk")
    clob_token_ids: StrList = Field(default_factory=list, alias="clobTokenIds")
    volume: OptDec = None
    liquidity: OptDec = None
    resolution_source: str = Field(default="", alias="resolutionSource")


# --- Polygonscan models ------------------------------------------------------

class UsdcTransfer(_ApiModel):
    """An ERC-20 USDC.e transfer (Polygonscan tokentx) -> external cash flow.

    `value_usdc` is the human Decimal amount (raw `value` is an integer 1e-6 USDC).
    """

    block_number: str = Field(default="", alias="blockNumber")
    timestamp: TsSecs = Field(alias="timeStamp")
    hash: str = ""
    from_address: str = Field(default="", alias="from")
    to_address: str = Field(default="", alias="to")
    value_usdc: UsdcMicros = Field(alias="value")
    contract_address: str = Field(default="", alias="contractAddress")
    log_index: str = Field(default="", alias="logIndex")

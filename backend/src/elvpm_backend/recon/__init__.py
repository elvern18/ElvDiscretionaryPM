"""Equity-curve reconstruction engine (spec §4).

Deterministic, exact-Decimal event replay over the verified taxonomy
{TRADE, REDEEM, YIELD, MAKER_REBATE, TAKER_REBATE, REWARD} producing the position-lifecycle
ledger, the daily UTC equity series, the canonical Modified-Dietz return, and the
R1–R6 reconciliation gates.
"""

from __future__ import annotations

from elvpm_backend.recon.engine import (
    ReconResult,
    fee_map_from_fills,
    fills_by_token_from_models,
    flows_from_cash_flow_rows,
    positions_oracle_from_models,
    resolutions_from_markets,
    run_recon,
)
from elvpm_backend.recon.equity import (
    EquityPoint,
    modified_dietz,
    to_daily_equity_rows,
)
from elvpm_backend.recon.events import (
    Event,
    EventType,
    Flow,
    Leg,
    Resolution,
    build_events,
)
from elvpm_backend.recon.gates import GateResult, PositionOracle, run_gates
from elvpm_backend.recon.ledger import (
    ConservationError,
    LedgerRow,
    Lot,
    ReconError,
    State,
)
from elvpm_backend.recon.lifecycles import (
    Lifecycle,
    build_lifecycles,
    to_lifecycle_rows,
)
from elvpm_backend.recon.replay import apply

__all__ = [
    "ConservationError",
    "Event",
    "EventType",
    "EquityPoint",
    "Flow",
    "GateResult",
    "LedgerRow",
    "Leg",
    "Lifecycle",
    "Lot",
    "PositionOracle",
    "ReconError",
    "ReconResult",
    "Resolution",
    "State",
    "apply",
    "build_events",
    "build_lifecycles",
    "fee_map_from_fills",
    "fills_by_token_from_models",
    "flows_from_cash_flow_rows",
    "modified_dietz",
    "positions_oracle_from_models",
    "resolutions_from_markets",
    "run_recon",
    "run_gates",
    "to_daily_equity_rows",
    "to_lifecycle_rows",
]

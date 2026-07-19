"""Structural guarantees: the connector is READ-ONLY.

These tests fail loudly if any order-signing code or write/cancel method ever
leaks into the connector package, or if `eth_account` is ever imported (this
product never loads a private key — spec §2.4/§10).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import elvpm_backend.polymarket as connector_pkg
from elvpm_backend.polymarket import auth as auth_mod
from elvpm_backend.polymarket.client import PolymarketReadClient

_CONNECTOR_FILES = [
    Path(connector_pkg.__file__).parent / name
    for name in ("auth.py", "client.py", "polygonscan.py", "models.py", "__init__.py")
]

# Function/method names that would betray a write or signing path.
_FORBIDDEN_DEFS = frozenset(
    {
        "place_order",
        "place_orders",
        "cancel_order",
        "cancel_all",
        "cancel",
        "sign_order",
        "build_order_struct",
        "serialize_body",
        "sign_message",
        "post_order",
    }
)


def _defined_names(tree: ast.AST) -> set[str]:
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _imported_modules(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def test_connector_defines_no_write_or_signing_functions():
    for path in _CONNECTOR_FILES:
        tree = ast.parse(path.read_text())
        offending = _defined_names(tree) & _FORBIDDEN_DEFS
        assert not offending, f"{path.name} defines forbidden symbols: {offending}"


def test_connector_imports_no_eth_account_or_signing_modules():
    forbidden_modules = {"eth_account", "eth_keys", "web3"}
    for path in _CONNECTOR_FILES:
        tree = ast.parse(path.read_text())
        offending = _imported_modules(tree) & forbidden_modules
        assert not offending, f"{path.name} imports forbidden modules: {offending}"


def test_eth_account_not_loaded_by_importing_connector():
    assert "eth_account" not in sys.modules


def test_auth_module_exposes_only_l2_headers():
    assert hasattr(auth_mod, "build_l2_headers")
    for forbidden in ("sign_order", "build_order_struct", "Account", "encode_typed_data"):
        assert not hasattr(auth_mod, forbidden)


def test_read_client_has_no_write_methods():
    for forbidden in _FORBIDDEN_DEFS:
        assert not hasattr(PolymarketReadClient, forbidden)
    # Sanity: it does expose the read methods.
    for read_method in (
        "get_positions",
        "get_closed_positions",
        "get_activity",
        "get_value",
        "get_clob_trades",
        "get_prices_history",
        "get_markets",
    ):
        assert callable(getattr(PolymarketReadClient, read_method))

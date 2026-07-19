"""elvpm_backend — read-only analytics backend for the owner's Polymarket account.

Layering (strict, one-directional): connector -> ingest -> repository -> recon ->
metrics -> api. This package is READ-ONLY: there is no order-placement, cancel,
or EIP-712 signing code, and POLYMARKET_PRIVATE_KEY is never loaded.
"""

__all__ = ["__version__"]

__version__ = "0.0.0"

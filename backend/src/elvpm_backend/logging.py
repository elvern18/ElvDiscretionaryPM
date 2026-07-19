"""structlog JSON logging — IDs only, never secrets.

A redaction processor runs first in the chain so no downstream renderer can ever
emit a credential. It masks event-dict values whose key looks sensitive and any
``SecretStr`` value, regardless of key (spec §2.4 hard line).
"""

from __future__ import annotations

import logging
from typing import Any

import structlog
from pydantic import SecretStr

_REDACTED = "<redacted>"

# Substrings that mark a key as sensitive (case-insensitive). Exact-ish: we match
# on substrings so `poly_api_secret`, `service_role_key`, `authorization` all hit.
# `signature_type`/`signatureType` are NOT secret, so we deliberately key off
# `signature` only as a whole-ish token via the value check, not the key check —
# instead we list `poly_signature` explicitly to avoid masking signatureType.
_SENSITIVE_KEY_SUBSTRINGS: tuple[str, ...] = (
    "private_key",
    "api_secret",
    "passphrase",
    "api_key",
    "apikey",
    "service_role",
    "secret",
    "password",
    "authorization",
    "poly_signature",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(sub in lowered for sub in _SENSITIVE_KEY_SUBSTRINGS)


def _redact(value: Any) -> Any:
    if isinstance(value, SecretStr):
        return _REDACTED
    if isinstance(value, dict):
        return {
            k: (_REDACTED if _is_sensitive_key(str(k)) else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    return value


def redact_secrets(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """structlog processor: mask sensitive keys and any SecretStr value."""
    return {
        key: (_REDACTED if _is_sensitive_key(str(key)) else _redact(val))
        for key, val in event_dict.items()
    }


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog for JSON output with secret redaction."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", level=level)
    structlog.configure(
        processors=[
            redact_secrets,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> Any:
    """Return a bound structlog logger."""
    return structlog.get_logger(name)

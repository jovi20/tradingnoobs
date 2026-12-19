"""Managed Finnhub API key resolution for decision price evidence.

Keys are only read from managed sources (environment variable by default, or
a host-registered provider such as the personal vault). Plaintext user settings
are never consulted, and key material is never printed or included in errors.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import os
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


FinnhubKeyProvider = Callable[[Any], str | None]

FINNHUB_ENV_VAR = "FINNHUB_API_KEY"


@dataclass(frozen=True)
class FinnhubKeyResolution:
    """Result of resolving a Finnhub API key without exposing secret text in repr."""

    api_key: str | None = field(repr=False)
    error_code: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def __repr__(self) -> str:
        return (
            f"FinnhubKeyResolution(configured={self.configured!r}, "
            f"error_code={self.error_code!r})"
        )


def default_finnhub_key_provider(db: Session | None = None) -> str | None:
    """Fallback managed-environment provider reading ``FINNHUB_API_KEY``."""
    del db
    raw = os.environ.get(FINNHUB_ENV_VAR)
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    return cleaned or None


_provider_lock = threading.Lock()
_custom_key_provider: FinnhubKeyProvider | None = None


def set_finnhub_key_provider(provider: FinnhubKeyProvider | None) -> None:
    """Register a custom Finnhub key provider, or pass ``None`` to restore default."""
    global _custom_key_provider
    if provider is not None and not callable(provider):
        raise TypeError("finnhub key provider must be callable or None")
    with _provider_lock:
        _custom_key_provider = provider


def reset_finnhub_key_provider() -> None:
    """Restore the default managed-environment Finnhub key provider."""
    set_finnhub_key_provider(None)


def get_finnhub_key_provider() -> FinnhubKeyProvider:
    """Return the active Finnhub key provider."""
    with _provider_lock:
        return _custom_key_provider or default_finnhub_key_provider


def _safe_provider_error_code(exc: Exception) -> str:
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int) and not isinstance(status_code, bool):
        return f"CREDENTIAL_PROVIDER_HTTP_{status_code}"
    return f"CREDENTIAL_PROVIDER_{type(exc).__name__}"


def resolve_finnhub_api_key(db: Session | None = None) -> FinnhubKeyResolution:
    """Resolve the Finnhub API key, catching provider failures safely.

    If a registered provider raises (for example, ``HTTPException(503)`` when
    the personal vault cannot decrypt), this returns ``api_key=None`` with a
    sanitized ``error_code`` and never leaks key material or exception detail.
    """
    with _provider_lock:
        provider = _custom_key_provider

    if provider is None:
        return FinnhubKeyResolution(
            api_key=default_finnhub_key_provider(db),
            error_code=None,
        )

    try:
        raw = provider(db)
    except Exception as exc:
        return FinnhubKeyResolution(
            api_key=None,
            error_code=_safe_provider_error_code(exc),
        )

    if raw is None:
        return FinnhubKeyResolution(api_key=None, error_code=None)
    if not isinstance(raw, str):
        return FinnhubKeyResolution(
            api_key=None,
            error_code="CREDENTIAL_PROVIDER_INVALID_RETURN",
        )
    cleaned = raw.strip()
    return FinnhubKeyResolution(api_key=cleaned or None, error_code=None)


def get_finnhub_api_key(db: Session | None = None) -> str | None:
    """Convenience wrapper returning the resolved Finnhub API key or ``None``."""
    return resolve_finnhub_api_key(db).api_key

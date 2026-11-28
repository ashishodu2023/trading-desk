"""Symbol normalization for any-ticker chart/quote requests."""

from __future__ import annotations

import re

# US equity/ETF tickers plus common dotted/hyphenated forms (BRK.B, BTC-USD).
_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.\-]{0,11}$")


def normalize_symbol(raw: str | None, default: str | None = None) -> str | None:
    text = (raw or "").strip().upper()
    if not text:
        return default
    if not _SYMBOL_RE.match(text):
        return None
    return text


def require_symbol(raw: str | None, default: str = "SPY") -> str:
    symbol = normalize_symbol(raw, default=default)
    if symbol is None:
        raise ValueError("invalid symbol")
    return symbol

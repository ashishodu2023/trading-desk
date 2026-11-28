"""Demo instrument catalog. Prices are synthetic anchors, not a live feed."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Spec:
    symbol: str
    name: str
    asset_class: str
    currency: str
    exchange: str
    tick_size: Decimal
    multiplier: Decimal
    session_calendar: str
    base: Decimal
    profile: str
    drift: Decimal = Decimal("1")
    fractional: bool = False


def _s(
    symbol: str,
    name: str,
    asset_class: str,
    exchange: str,
    base: str,
    calendar: str,
    multiplier: str = "1",
    tick: str = "0.01",
    profile: str = "trend",
    drift: str = "1",
    fractional: bool = False,
    currency: str = "USD",
) -> Spec:
    return Spec(
        symbol=symbol,
        name=name,
        asset_class=asset_class,
        currency=currency,
        exchange=exchange,
        tick_size=Decimal(tick),
        multiplier=Decimal(multiplier),
        session_calendar=calendar,
        base=Decimal(base),
        profile=profile,
        drift=Decimal(drift),
        fractional=fractional,
    )


CATALOG: dict[str, Spec] = {
    spec.symbol: spec
    for spec in (
        _s("SPY", "SPDR S&P 500 ETF", "etf", "ARCA", "590", "us_cash"),
        _s("QQQ", "Invesco QQQ Trust", "etf", "NASDAQ", "520", "us_cash", drift="1.35"),
        _s("AAPL", "Apple Inc.", "equity", "NASDAQ", "230", "us_cash", drift="1.10"),
        _s("IWM", "iShares Russell 2000 ETF", "etf", "ARCA", "210", "us_cash", profile="reclaim"),
        _s("GLD", "SPDR Gold Shares", "etf", "ARCA", "240", "us_cash"),
        _s("GDX", "VanEck Gold Miners ETF", "etf", "ARCA", "40", "us_cash", profile="pair_lag"),
        _s("AAPL-250C", "AAPL demo 250 call", "option", "OPRA", "6.50", "us_options", multiplier="100", tick="0.01"),
        _s("MES", "Micro E-mini S&P 500", "future", "CME", "5900", "cme_futures", multiplier="5", tick="0.25"),
        _s("EURUSD", "Euro / US dollar", "forex", "FX", "1.0850", "fx_global", multiplier="1000", tick="0.0001", profile="revert"),
        _s("BTC-USD", "Bitcoin", "crypto", "CRYPTO", "65000", "crypto_24x7", tick="0.01", fractional=True),
    )
}

BASE_PRICES = {symbol: spec.base for symbol, spec in CATALOG.items()}

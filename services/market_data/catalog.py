"""Paper instrument catalog. Prices are synthetic anchors, not a live feed."""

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


# Real US stocks and ETFs only — no fake/placeholder tickers.
CATALOG: dict[str, Spec] = {
    spec.symbol: spec
    for spec in (
        _s("SPY", "SPDR S&P 500 ETF", "etf", "ARCA", "590", "us_cash"),
        _s("QQQ", "Invesco QQQ Trust", "etf", "NASDAQ", "520", "us_cash", drift="1.35"),
        _s("IWM", "iShares Russell 2000 ETF", "etf", "ARCA", "210", "us_cash", profile="reclaim"),
        _s("AAPL", "Apple Inc.", "equity", "NASDAQ", "230", "us_cash", drift="1.10"),
        _s("MSFT", "Microsoft Corporation", "equity", "NASDAQ", "430", "us_cash", drift="1.05"),
        _s("NVDA", "NVIDIA Corporation", "equity", "NASDAQ", "130", "us_cash", drift="1.45"),
        _s("TSLA", "Tesla, Inc.", "equity", "NASDAQ", "250", "us_cash", drift="1.55", profile="reclaim"),
        _s("AMZN", "Amazon.com, Inc.", "equity", "NASDAQ", "200", "us_cash", drift="1.20"),
        _s("META", "Meta Platforms, Inc.", "equity", "NASDAQ", "560", "us_cash", drift="1.25"),
        _s("GOOGL", "Alphabet Inc. Class A", "equity", "NASDAQ", "175", "us_cash", drift="1.15"),
        _s("GLD", "SPDR Gold Shares", "etf", "ARCA", "240", "us_cash"),
        _s("GDX", "VanEck Gold Miners ETF", "etf", "ARCA", "40", "us_cash", profile="pair_lag"),
    )
}

BASE_PRICES = {symbol: spec.base for symbol, spec in CATALOG.items()}

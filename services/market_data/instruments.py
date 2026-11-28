"""Ensure desk instruments exist for any typed US ticker."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Instrument
from services.market_data.catalog import CATALOG
from services.util import q_money


def normalize_symbol(symbol: str | None) -> str:
    return (symbol or "").strip().upper()


def ensure_instrument(session: Session, symbol: str) -> Instrument:
    """Return an Instrument row for symbol, creating a US equity stub when missing."""
    sym = normalize_symbol(symbol)
    if not sym:
        raise ValueError("symbol required")
    row = session.query(Instrument).filter_by(symbol=sym).one_or_none()
    if row is not None:
        return row
    spec = CATALOG.get(sym)
    if spec is not None:
        row = Instrument(
            symbol=spec.symbol,
            name=spec.name,
            asset_class=spec.asset_class,
            currency=spec.currency,
            exchange=spec.exchange,
            tick_size=q_money(spec.tick_size),
            multiplier=q_money(spec.multiplier),
            session_calendar=spec.session_calendar,
        )
    else:
        row = Instrument(
            symbol=sym,
            name=sym,
            asset_class="equity",
            currency="USD",
            exchange="US",
            tick_size=q_money(Decimal("0.01")),
            multiplier=q_money(Decimal("1")),
            session_calendar="us_cash",
        )
    session.add(row)
    session.flush()
    return row

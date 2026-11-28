"""Mark-to-market equity and today P&L from cash, positions, and demo quotes."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Account, Instrument, Position
from services.market_data.feed import latest_quote
from services.util import D, q_money


@dataclass(frozen=True)
class Mark:
    cash: Decimal
    equity: Decimal
    sod_equity: Decimal
    today_pnl: Decimal
    positions: list[dict]


def mark_to_market(session: Session, account: Account) -> Mark:
    rows = (
        session.query(Position, Instrument)
        .join(Instrument, Instrument.id == Position.instrument_id)
        .filter(Position.account_id == account.id)
        .all()
    )
    market_value = Decimal("0")
    detailed: list[dict] = []
    for position, instrument in rows:
        qty = D(position.quantity)
        if qty == 0:
            continue
        quote = latest_quote(session, instrument.id)
        mark = D(quote.last) if quote is not None else D(position.avg_price)
        multiplier = D(instrument.multiplier or 1)
        value = q_money(qty * mark * multiplier)
        unrealized = q_money((mark - D(position.avg_price)) * qty * multiplier)
        market_value += value
        detailed.append(
            {
                "symbol": instrument.symbol,
                "asset_class": instrument.asset_class,
                "multiplier": multiplier,
                "instrument_id": instrument.id,
                "quantity": qty,
                "avg_price": q_money(position.avg_price),
                "mark": q_money(mark),
                "market_value": value,
                "unrealized_pnl": unrealized,
                "realized_pnl": q_money(position.realized_pnl),
            }
        )
    equity = q_money(D(account.cash) + market_value)
    today = q_money(equity - D(account.sod_equity))
    return Mark(
        cash=q_money(account.cash),
        equity=equity,
        sod_equity=q_money(account.sod_equity),
        today_pnl=today,
        positions=detailed,
    )


def gross_exposure(session: Session, account: Account) -> Decimal:
    """Sum absolute notionals. Longs and shorts are not netted."""
    mark = mark_to_market(session, account)
    total = Decimal("0")
    for row in mark.positions:
        total += abs(D(row["market_value"]))
    return q_money(total)


def position_qty(session: Session, account_id: int, instrument_id: int) -> Decimal:
    row = (
        session.query(Position)
        .filter_by(account_id=account_id, instrument_id=instrument_id)
        .one_or_none()
    )
    if row is None:
        return Decimal("0")
    return D(row.quantity)

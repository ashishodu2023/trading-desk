"""Apply a paper fill to cash and positions. This is the reconciliation step."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Account, AuditEvent, Position
from services.util import D, jsonable, q_money, utcnow


class ExecutionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def apply_fill(
    session: Session,
    *,
    account_id: int,
    instrument_id: int,
    side: str,
    quantity: Decimal,
    price: Decimal,
    multiplier: Decimal = Decimal("1"),
    actor: str = "paper",
) -> Position:
    account = session.get(Account, account_id)
    if account is None:
        raise ExecutionError("NO_ACCOUNT", "Paper account was not found.")
    qty = D(quantity)
    px = q_money(price)
    mult = D(multiplier) if multiplier else Decimal("1")
    if qty <= 0 or px <= 0:
        raise ExecutionError("INVALID_FILL", "Fill quantity and price must be positive.")
    position = (
        session.query(Position)
        .filter_by(account_id=account_id, instrument_id=instrument_id)
        .one_or_none()
    )
    if position is None:
        position = Position(
            account_id=account_id,
            instrument_id=instrument_id,
            quantity=Decimal("0"),
            avg_price=q_money(0),
            realized_pnl=q_money(0),
            updated_at=utcnow(),
        )
        session.add(position)
        session.flush()

    side = side.upper()
    if side == "BUY":
        cost = q_money(qty * px * mult)
        if D(account.cash) < cost:
            raise ExecutionError("INSUFFICIENT_CASH", "Paper cash cannot fund this buy. Leverage is off.")
        new_qty = D(position.quantity) + qty
        position.avg_price = q_money(((D(position.avg_price) * D(position.quantity)) + (px * qty)) / new_qty)
        position.quantity = new_qty
        account.cash = q_money(D(account.cash) - cost)
    elif side == "SELL":
        if D(position.quantity) < qty:
            raise ExecutionError("SHORT_SALE", "Paper execution will not open a short.")
        realized = q_money((px - D(position.avg_price)) * qty * mult)
        position.quantity = D(position.quantity) - qty
        position.realized_pnl = q_money(D(position.realized_pnl) + realized)
        account.cash = q_money(D(account.cash) + q_money(qty * px * mult))
        if D(position.quantity) == 0:
            position.avg_price = q_money(0)
    else:
        raise ExecutionError("BAD_SIDE", f"Unsupported side {side}.")

    position.updated_at = utcnow()
    session.add(
        AuditEvent(
            actor=actor,
            action="reconcile_fill",
            entity_type="position",
            entity_id=str(position.id),
            payload=jsonable(
                {
                    "account_id": account_id,
                    "instrument_id": instrument_id,
                    "side": side,
                    "quantity": qty,
                    "price": px,
                    "cash": account.cash,
                    "position_qty": position.quantity,
                }
            ),
            created_at=utcnow(),
        )
    )
    session.flush()
    return position

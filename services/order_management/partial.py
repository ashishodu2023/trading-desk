"""Paper fills know the difference between a slice and a complete order.

Market orders on this desk fill in one slice. A later slice cannot exceed the
leaves, and cash moves only by the slice that just printed.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Fill, Instrument, Order
from services.order_management.reconcile import ExecutionError, apply_fill
from services.util import D, q_money, utcnow


def leaves_qty(order: Order) -> Decimal:
    return D(order.quantity) - D(order.filled_qty or 0)


def execution_state(order: Order) -> str:
    filled = D(order.filled_qty or 0)
    qty = D(order.quantity)
    if filled <= 0:
        return "accepted"
    if filled < qty:
        return "partial"
    if filled == qty:
        return "filled"
    return "overfilled"


def apply_fill_slice(session: Session, order: Order, quantity, price) -> str:
    slice_qty = D(quantity)
    px = q_money(price)
    leaves = leaves_qty(order)
    if slice_qty <= 0 or px <= 0:
        raise ExecutionError("INVALID_FILL", "A paper slice needs a positive quantity and price.")
    if slice_qty > leaves:
        raise ExecutionError("OVERFILL", "This slice is larger than the remaining paper quantity.")
    instrument = session.get(Instrument, order.instrument_id)
    multiplier = D(instrument.multiplier or 1) if instrument is not None else Decimal("1")
    apply_fill(
        session,
        account_id=order.account_id,
        instrument_id=order.instrument_id,
        side=order.side,
        quantity=slice_qty,
        price=px,
        multiplier=multiplier,
    )
    previous = D(order.filled_qty or 0)
    filled = previous + slice_qty
    if previous == 0 or order.avg_fill_price is None:
        average = px
    else:
        average = q_money((D(order.avg_fill_price) * previous + px * slice_qty) / filled)
    order.filled_qty = filled
    order.avg_fill_price = average
    order.status = "filled" if filled == D(order.quantity) else "partial"
    order.updated_at = utcnow()
    session.add(Fill(order_id=order.id, quantity=slice_qty, price=px, filled_at=utcnow()))
    session.flush()
    return order.status

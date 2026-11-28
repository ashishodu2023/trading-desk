"""In-process paper broker. Market orders fill against the demo quote.

capabilities.live_trading is false. This module does not open network connections.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import Fill, Instrument, Order
from services.broker_adapters.base import LiveTradingDisabled
from services.market_data.feed import latest_quote
from services.order_management.partial import apply_fill_slice, leaves_qty
from services.order_management.pnl import mark_to_market
from services.util import D, q_money, q_qty, utcnow

from database.models import Account


class PaperBroker:
    name = "paper"
    live_trading = False

    def __init__(self, session: Session, account_id: int):
        self.session = session
        self.account_id = account_id

    def connect(self) -> dict:
        return {"broker": self.name, "connected": True, "live_trading": False}

    def capabilities(self) -> dict:
        return {
            "broker": "local",
            "connected": True,
            "live_trading": False,
            "can_submit_live": False,
            "status": "connected",
            "mode": "ready",
            "asset_classes": ["equity", "etf", "option", "future", "forex", "crypto"],
        }

    def balances(self) -> dict:
        account = self.session.get(Account, self.account_id)
        if account is None:
            return {"cash": "0.0000", "equity": "0.0000"}
        mark = mark_to_market(self.session, account)
        return {
            "currency": account.currency,
            "cash": format(mark.cash, "f"),
            "equity": format(mark.equity, "f"),
            "today_pnl": format(mark.today_pnl, "f"),
        }

    def positions(self) -> list[dict]:
        account = self.session.get(Account, self.account_id)
        if account is None:
            return []
        mark = mark_to_market(self.session, account)
        return [
            {
                "symbol": row["symbol"],
                "quantity": format(row["quantity"], "f"),
                "avg_price": format(row["avg_price"], "f"),
                "mark": format(row["mark"], "f"),
                "unrealized_pnl": format(row["unrealized_pnl"], "f"),
            }
            for row in mark.positions
        ]

    def quote(self, symbol: str) -> dict:
        instrument = self.session.query(Instrument).filter_by(symbol=symbol).one()
        quote = latest_quote(self.session, instrument.id)
        if quote is None:
            return {"symbol": symbol, "source": "demo_delayed"}
        return {
            "symbol": symbol,
            "bid": format(q_money(quote.bid), "f"),
            "ask": format(q_money(quote.ask), "f"),
            "last": format(q_money(quote.last), "f"),
            "source": quote.source,
            "session": quote.session,
        }

    def submit_order(self, request: dict) -> dict:
        caps = self.capabilities()
        if caps["live_trading"] or self.live_trading or self.name != "paper":
            raise LiveTradingDisabled("Live order submission is disabled.")
        if request.get("live") is True or request.get("broker") not in (None, "paper"):
            raise LiveTradingDisabled("Only the paper broker can accept an order.")

        client_order_id = str(request["client_order_id"])
        existing = self.session.query(Order).filter_by(client_order_id=client_order_id).one_or_none()
        if existing is not None:
            return self._order_payload(existing, replayed=True)

        instrument = self.session.get(Instrument, int(request["instrument_id"]))
        if instrument is None:
            raise LiveTradingDisabled("Unknown instrument.")
        quote = latest_quote(self.session, instrument.id)
        if quote is None:
            raise LiveTradingDisabled("No demo quote is available.")

        side = str(request["side"]).upper()
        qty = q_qty(request["quantity"])
        order_type = str(request.get("order_type") or "MARKET").upper()
        limit_price = request.get("limit_price")
        if side == "BUY":
            fill_price = q_money(quote.ask)
        elif side == "SELL":
            fill_price = q_money(quote.bid)
        else:
            raise LiveTradingDisabled(f"Unsupported side {side}.")
        if order_type == "LIMIT":
            if limit_price is None:
                raise LiveTradingDisabled("Limit orders need a limit price.")
            limit = q_money(limit_price)
            marketable = (side == "BUY" and limit >= fill_price) or (side == "SELL" and limit <= fill_price)
            if not marketable:
                raise LiveTradingDisabled("Paper limit is not marketable against the demo quote.")
        elif order_type != "MARKET":
            raise LiveTradingDisabled(f"Unsupported order type {order_type}.")

        now = utcnow()
        order = Order(
            account_id=self.account_id,
            instrument_id=instrument.id,
            proposal_id=int(request["proposal_id"]),
            client_order_id=client_order_id,
            broker="paper",
            side=side,
            quantity=qty,
            order_type=order_type,
            limit_price=q_money(limit_price) if limit_price is not None else None,
            status="accepted",
            filled_qty=q_qty(0),
            avg_fill_price=None,
            created_at=now,
            updated_at=now,
        )
        self.session.add(order)
        self.session.flush()
        apply_fill_slice(self.session, order, qty, fill_price)
        return self._order_payload(order, replayed=False)

    def get_order(self, client_order_id: str) -> dict:
        order = self.session.query(Order).filter_by(client_order_id=client_order_id).one_or_none()
        if order is None:
            return {"found": False, "client_order_id": client_order_id}
        payload = self._order_payload(order, replayed=False)
        payload["found"] = True
        return payload

    def cancel_order(self, client_order_id: str) -> dict:
        order = self.session.query(Order).filter_by(client_order_id=client_order_id).one_or_none()
        if order is None:
            return {"cancelled": False, "reason": "not_found", "client_order_id": client_order_id}
        if order.status == "filled":
            return {
                "cancelled": False,
                "reason": "already_filled",
                "client_order_id": client_order_id,
                "status": order.status,
            }
        order.status = "cancelled"
        order.updated_at = utcnow()
        self.session.flush()
        return {"cancelled": True, "client_order_id": client_order_id, "status": order.status}

    def _order_payload(self, order: Order, *, replayed: bool) -> dict:
        fill = (
            self.session.query(Fill).filter_by(order_id=order.id).order_by(Fill.id.desc()).first()
        )
        return {
            "id": order.id,
            "client_order_id": order.client_order_id,
            "broker": order.broker,
            "status": order.status,
            "side": order.side,
            "quantity": format(D(order.quantity), "f"),
            "filled_qty": format(D(order.filled_qty), "f"),
            "leaves_qty": format(leaves_qty(order), "f"),
            "partial": order.status == "partial",
            "avg_fill_price": format(q_money(order.avg_fill_price), "f") if order.avg_fill_price is not None else None,
            "replayed": replayed,
            "live_trading": False,
            "fill": None
            if fill is None
            else {
                "id": fill.id,
                "quantity": format(D(fill.quantity), "f"),
                "price": format(q_money(fill.price), "f"),
                "filled_at": fill.filled_at.isoformat(),
            },
        }

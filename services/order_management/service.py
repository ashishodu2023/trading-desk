"""Paper execution service. Called by approvals, never by the workflow graph."""

from __future__ import annotations

from services.broker_adapters.base import LiveTradingDisabled
from services.broker_adapters.registry import get_adapter


def dispatch_paper(session, proposal, quote) -> dict:
    from services.risk_engine.controls import blocks_new_entries, get_control
    from services.order_management.pnl import position_qty
    from services.util import D

    control = get_control(session, proposal.account_id)
    held = position_qty(session, proposal.account_id, proposal.instrument_id)
    opens_risk = proposal.side == "BUY" or (proposal.side == "SELL" and D(held) < D(proposal.quantity))
    if opens_risk and blocks_new_entries(control):
        raise LiveTradingDisabled("New entries are halted. This did not liquidate the position.")
    adapter = get_adapter("paper", session, proposal.account_id)
    caps = adapter.capabilities()
    # Local book only: broker id must be paper, live off, and connected (no paper status label).
    if caps.get("live_trading") or caps.get("broker") != "paper" or not caps.get("connected"):
        raise LiveTradingDisabled("Order dispatch refused: live trading is disabled.")
    return adapter.submit_order(
        {
            "client_order_id": proposal.client_order_id,
            "account_id": proposal.account_id,
            "instrument_id": proposal.instrument_id,
            "proposal_id": proposal.id,
            "side": proposal.side,
            "quantity": proposal.quantity,
            "order_type": proposal.order_type,
            "limit_price": proposal.limit_price,
            "broker": "paper",
            "live": False,
            "quote_symbol_check": quote.source,
        }
    )

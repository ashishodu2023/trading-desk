"""Send an already approved proposal to Alpaca paper after a fresh risk check.

This does not approve a proposal and does not replace the local paper fill.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import Account, Instrument, RiskProfile, TradeProposal
from services.approvals.proposals import profile_view, record_risk_event
from services.approvals.service import snapshot_for
from services.broker_adapters.alpaca_paper import AlpacaPaperBroker, credentials_configured
from services.broker_adapters.base import BrokerNotConnected, LiveTradingDisabled
from services.market_data.feed import latest_quote, refresh_feed
from services.risk_engine.engine import RiskIntent, evaluate
from services.util import D


def send_approved_to_alpaca_paper(session: Session, proposal_id: int, presented_hash: str, broker: AlpacaPaperBroker | None = None) -> dict:
    proposal = session.get(TradeProposal, proposal_id)
    if proposal is None:
        return {"ok": False, "code": "NOT_FOUND", "message": "Proposal was not found.", "live_trading": False}
    if presented_hash != proposal.proposal_hash:
        return {"ok": False, "code": "HASH_MISMATCH", "message": "The proposal hash does not match.", "live_trading": False}
    if proposal.status != "approved":
        return {
            "ok": False,
            "code": "NOT_APPROVED",
            "message": "A person has to approve this proposal before it can go to Alpaca paper.",
            "live_trading": False,
        }
    if not credentials_configured():
        return {"ok": False, "code": "NOT_CONNECTED", "message": "Paper credentials are not set.", "live_trading": False}

    feed = refresh_feed(session)
    quote = latest_quote(session, proposal.instrument_id)
    if quote is None:
        return {"ok": False, "code": "NO_QUOTE", "message": "No quote is available.", "live_trading": False}
    account = session.get(Account, proposal.account_id)
    profile = session.get(RiskProfile, proposal.risk_profile_id)
    instrument = session.get(Instrument, proposal.instrument_id)
    if account is None or profile is None or instrument is None:
        return {"ok": False, "code": "NOT_FOUND", "message": "The paper account is missing.", "live_trading": False}

    fresh = D(quote.ask) if proposal.side == "BUY" else D(quote.bid)
    snapshot = snapshot_for(session, account, proposal.instrument_id, feed)
    multiplier = D(instrument.multiplier or 1)
    decision = evaluate(
        RiskIntent(proposal.side, D(proposal.quantity), fresh, D(proposal.stop_price), D(proposal.target_price), multiplier),
        snapshot,
        profile_view(profile),
    )
    record_risk_event(
        session,
        account_id=account.id,
        signal_id=proposal.signal_id,
        proposal_id=proposal.id,
        stage="alpaca_paper",
        decision=decision,
        snapshot=snapshot,
    )
    if decision.outcome not in {"PASS", "PASS_WITH_WARNING"}:
        session.commit()
        return {
            "ok": False,
            "code": "RISK_REJECTED",
            "message": "The fresh risk check did not pass. Nothing was sent to Alpaca.",
            "risk_outcome": decision.outcome,
            "live_trading": False,
        }
    adapter = broker or AlpacaPaperBroker()
    try:
        order = adapter.submit_order(
            {
                "approved": True,
                "live": False,
                "broker": "alpaca_paper",
                "symbol": instrument.symbol,
                "quantity": proposal.quantity,
                "side": proposal.side,
                "client_order_id": proposal.client_order_id,
            }
        )
    except LiveTradingDisabled as exc:
        return {"ok": False, "code": "LIVE_DISABLED", "message": str(exc), "live_trading": False}
    except BrokerNotConnected as exc:
        return {"ok": False, "code": "NOT_CONNECTED", "message": str(exc), "live_trading": False}
    session.commit()
    return {"ok": True, "code": "ALPACA_PAPER", "message": "Sent to Alpaca paper.", "order": order, "live_trading": False}

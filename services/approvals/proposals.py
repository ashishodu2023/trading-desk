"""Create a proposal from a signal. Does not submit an order."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from database.models import AuditEvent, RiskEvent, RiskProfile, Signal, TradeProposal
from services.approvals.hashing import canonical_payload, proposal_hash
from services.market_data.feed import latest_quote
from services.risk_engine.engine import (
    AccountSnapshot,
    ProfileView,
    RiskDecision,
    RiskIntent,
    evaluate,
)
from services.util import D, jsonable, q_money, utcnow
from apps.backend.app.config import get_settings


def profile_view(profile: RiskProfile) -> ProfileView:
    return ProfileView(
        new_position_risk_pct=D(profile.new_position_risk_pct),
        daily_loss_limit_pct=D(profile.daily_loss_limit_pct),
        max_order_notional_pct=D(profile.max_order_notional_pct),
        allow_short=bool(profile.allow_short),
        allow_leverage=bool(profile.allow_leverage),
        max_gross_exposure_pct=D(getattr(profile, "max_gross_exposure_pct", None) or "0.50"),
    )


def intent_from_signal(signal: Signal, price, multiplier=1) -> RiskIntent:
    return RiskIntent(
        side=signal.side,
        quantity=D(signal.quantity),
        price=D(price),
        stop_price=D(signal.stop_price),
        target_price=D(signal.target_price),
        multiplier=D(multiplier),
    )


def record_risk_event(
    session: Session,
    *,
    account_id: int,
    signal_id: int | None,
    proposal_id: int | None,
    stage: str,
    decision: RiskDecision,
    snapshot: AccountSnapshot,
) -> RiskEvent:
    event = RiskEvent(
        proposal_id=proposal_id,
        signal_id=signal_id,
        account_id=account_id,
        stage=stage,
        outcome=decision.outcome,
        reasons=decision.reasons,
        context=jsonable(
            {
                "equity": snapshot.equity,
                "cash": snapshot.cash,
                "today_pnl": snapshot.today_pnl,
                "position_qty": snapshot.position_qty,
                "notional": decision.notional,
                "max_loss": decision.max_loss,
                "reward": decision.reward,
                "feed": snapshot.feed,
                "session": snapshot.session,
            }
        ),
        created_at=utcnow(),
    )
    session.add(event)
    session.flush()
    return event


def create_proposal(
    session: Session,
    *,
    signal: Signal,
    profile: RiskProfile,
    snapshot: AccountSnapshot,
    decision: RiskDecision,
    risk_event_id: int | None,
    ttl_seconds: int | None = None,
) -> TradeProposal:
    quote = latest_quote(session, signal.instrument_id)
    if quote is None:
        raise RuntimeError("Cannot propose without a demo quote.")
    settings = get_settings()
    ttl = settings.demo_proposal_ttl_seconds if ttl_seconds is None else ttl_seconds
    payload = canonical_payload(
        account_id=signal.account_id,
        instrument_id=signal.instrument_id,
        side=signal.side,
        quantity=signal.quantity,
        order_type="MARKET",
        limit_price=None,
        stop_price=signal.stop_price,
        target_price=signal.target_price,
        signal_id=signal.id,
    )
    digest, blob = proposal_hash(payload)
    now = utcnow()
    status = "pending" if decision.outcome in {"PASS", "PASS_WITH_WARNING"} else "blocked"
    proposal = TradeProposal(
        account_id=signal.account_id,
        instrument_id=signal.instrument_id,
        signal_id=signal.id,
        risk_profile_id=profile.id,
        side=signal.side,
        quantity=D(signal.quantity),
        order_type="MARKET",
        limit_price=None,
        stop_price=q_money(signal.stop_price),
        target_price=q_money(signal.target_price),
        reference_price=q_money(quote.last),
        proposal_hash=digest,
        canonical_payload=blob,
        status=status,
        risk_outcome=decision.outcome,
        risk_reasons=decision.reasons,
        max_loss=decision.max_loss,
        reward=decision.reward,
        expires_at=now + timedelta(seconds=ttl),
        client_order_id=f"paper-{uuid.uuid4().hex}",
        created_at=now,
        updated_at=now,
    )
    session.add(proposal)
    session.flush()
    if risk_event_id is not None:
        event = session.get(RiskEvent, risk_event_id)
        if event is not None:
            event.proposal_id = proposal.id
    session.add(
        AuditEvent(
            actor="workflow",
            action="proposal_created",
            entity_type="trade_proposal",
            entity_id=str(proposal.id),
            payload=jsonable(
                {
                    "proposal_hash": digest,
                    "status": status,
                    "risk_outcome": decision.outcome,
                    "client_order_id": proposal.client_order_id,
                    "signal_id": signal.id,
                }
            ),
            created_at=now,
        )
    )
    session.flush()
    return proposal

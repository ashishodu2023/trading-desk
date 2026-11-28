"""Approve, reject, and edit. Approve rechecks hash, expiry, quote, and risk."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from apps.backend.app.config import get_settings
from database.models import Account, Approval, AuditEvent, Instrument, Order, RiskProfile, TradeProposal, User
from services.approvals.hashing import canonical_payload, proposal_hash
from services.approvals.proposals import profile_view, record_risk_event
from services.market_data.catalog import CATALOG
from services.market_data.feed import latest_quote, refresh_feed
from services.market_data.session_clock import session_for
from services.order_management.pnl import gross_exposure, mark_to_market, position_qty
from services.risk_engine.controls import blocks_new_entries, get_control
from services.order_management.service import dispatch_paper
from services.risk_engine.engine import AccountSnapshot, RiskIntent, evaluate
from services.util import D, as_utc, jsonable, q_money, q_qty, utcnow


@dataclass
class ActionResult:
    ok: bool
    code: str
    message: str
    proposal_id: int
    proposal_status: str
    proposal_hash: str
    idempotent_replay: bool = False
    order: dict | None = None
    risk_outcome: str | None = None
    risk_reasons: list | None = None


def _audit(session: Session, actor: str, action: str, proposal: TradeProposal, payload: dict) -> None:
    session.add(
        AuditEvent(
            actor=actor,
            action=action,
            entity_type="trade_proposal",
            entity_id=str(proposal.id),
            payload=jsonable(payload),
            created_at=utcnow(),
        )
    )


def _order_row(session: Session, proposal: TradeProposal) -> Order | None:
    return session.query(Order).filter_by(client_order_id=proposal.client_order_id).one_or_none()


def _order_dict(order: Order) -> dict:
    return {
        "id": order.id,
        "client_order_id": order.client_order_id,
        "broker": order.broker,
        "status": order.status,
        "side": order.side,
        "quantity": format(D(order.quantity), "f"),
        "filled_qty": format(D(order.filled_qty), "f"),
        "leaves_qty": format(D(order.quantity) - D(order.filled_qty or 0), "f"),
        "partial": order.status == "partial",
        "avg_fill_price": format(q_money(order.avg_fill_price), "f") if order.avg_fill_price is not None else None,
        "live_trading": False,
    }


def _multiplier(session: Session, instrument_id: int):
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        return D("1")
    spec = CATALOG.get(instrument.symbol)
    if spec is not None:
        return D(spec.multiplier)
    return D(instrument.multiplier or 1)


def snapshot_for(session: Session, account: Account, instrument_id: int, feed: dict) -> AccountSnapshot:
    mark = mark_to_market(session, account)
    row = latest_quote(session, instrument_id)
    control = get_control(session, account.id)
    source = row.source if row is not None else "demo_delayed"
    session_name = row.session if row is not None else feed["session"]
    return AccountSnapshot(
        equity=mark.equity,
        cash=mark.cash,
        sod_equity=mark.sod_equity,
        position_qty=position_qty(session, account.id, instrument_id),
        today_pnl=mark.today_pnl,
        feed=source,
        session=session_name,
        gross_exposure=gross_exposure(session, account),
        kill_switch=bool(control.kill_switch),
        paused=bool(control.paused),
        halt_new_entries=blocks_new_entries(control),
    )


def _load(session: Session, proposal_id: int) -> TradeProposal | None:
    return session.get(TradeProposal, proposal_id)


def _replay(session: Session, proposal: TradeProposal, user: User) -> ActionResult | None:
    existing = _order_row(session, proposal)
    if existing is None and proposal.status != "approved":
        return None
    if existing is None:
        return ActionResult(
            ok=False,
            code="APPROVED_WITHOUT_ORDER",
            message="Proposal is approved but no paper order exists.",
            proposal_id=proposal.id,
            proposal_status=proposal.status,
            proposal_hash=proposal.proposal_hash,
        )
    if proposal.status != "approved":
        proposal.status = "approved"
        proposal.updated_at = utcnow()
    return ActionResult(
        ok=True,
        code="REPLAY",
        message="This approval was already applied. The existing paper order was returned.",
        proposal_id=proposal.id,
        proposal_status=proposal.status,
        proposal_hash=proposal.proposal_hash,
        idempotent_replay=True,
        order=_order_dict(existing),
        risk_outcome=proposal.risk_outcome,
        risk_reasons=proposal.risk_reasons,
    )


def _hash_ok(proposal: TradeProposal, presented: str) -> bool:
    payload = canonical_payload(
        account_id=proposal.account_id,
        instrument_id=proposal.instrument_id,
        side=proposal.side,
        quantity=proposal.quantity,
        order_type=proposal.order_type,
        limit_price=proposal.limit_price,
        stop_price=proposal.stop_price,
        target_price=proposal.target_price,
        signal_id=proposal.signal_id,
    )
    digest, _blob = proposal_hash(payload)
    return digest == proposal.proposal_hash and presented == proposal.proposal_hash


def approve_proposal(session: Session, proposal_id: int, presented_hash: str, user_id: int) -> ActionResult:
    proposal = _load(session, proposal_id)
    user = session.get(User, user_id)
    if proposal is None or user is None:
        return ActionResult(False, "NOT_FOUND", "Proposal was not found.", proposal_id, "missing", presented_hash)
    replay = _replay(session, proposal, user)
    if replay is not None:
        session.commit()
        return replay
    if proposal.status in {"rejected", "changed", "expired"}:
        return ActionResult(
            False,
            "NOT_APPROVABLE",
            f"Proposal is {proposal.status} and cannot be executed.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    if not _hash_ok(proposal, presented_hash):
        _audit(session, user.email, "approve_rejected_hash", proposal, {"presented_hash": presented_hash})
        session.commit()
        return ActionResult(
            False,
            "HASH_MISMATCH",
            "Proposal terms changed or the hash does not match. It was not executed.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    now = utcnow()
    if as_utc(proposal.expires_at) <= now:
        proposal.status = "expired"
        proposal.updated_at = now
        _audit(session, user.email, "proposal_expired", proposal, {})
        session.commit()
        return ActionResult(
            False,
            "EXPIRED",
            "Proposal expired before approval. No paper order was created.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )

    if D(proposal.quantity) <= 0:
        return ActionResult(
            False,
            "VALIDATION",
            "Quantity must be positive. Nothing was executed.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    instrument = session.get(Instrument, proposal.instrument_id)
    if instrument is not None and instrument.trading_status == "halted":
        proposal.status = "blocked"
        proposal.updated_at = now
        _audit(session, user.email, "approve_rejected_halted_instrument", proposal, {})
        session.commit()
        return ActionResult(
            False,
            "INSTRUMENT_HALTED",
            f"{instrument.symbol} is halted. No paper order was created.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    if instrument is not None and instrument.trading_status == "closed":
        _audit(session, user.email, "approve_rejected_session", proposal, {"trading_status": "closed"})
        session.commit()
        return ActionResult(
            False,
            "SESSION_CLOSED",
            f"{instrument.symbol} is marked session-closed. No paper order was created.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    if instrument is not None:
        # Demo quotes stay reviewable outside the cash session. A non-demo print does not.
        live_session = session_for(instrument.session_calendar or "us_cash", now)
        quote_preview = latest_quote(session, instrument.id)
        source = quote_preview.source if quote_preview is not None else "demo_delayed"
        if live_session in {"closed", "halt"} and source not in {"demo_delayed", "paper_sample", "offline_demo", "yahoo", "alpaca"}:
            _audit(session, user.email, "approve_rejected_session", proposal, {"session": live_session})
            session.commit()
            return ActionResult(
                False,
                "SESSION_CLOSED",
                f"The {instrument.session_calendar} session is {live_session}. No paper order was created.",
                proposal.id,
                proposal.status,
                proposal.proposal_hash,
            )

    feed = refresh_feed(session, now)
    quote = latest_quote(session, proposal.instrument_id)
    if quote is None:
        return ActionResult(False, "NO_QUOTE", "No demo quote is available.", proposal.id, proposal.status, proposal.proposal_hash)
    age = (as_utc(now) - as_utc(quote.as_of)).total_seconds()
    if age > get_settings().quote_max_age_seconds:
        _audit(session, user.email, "approve_rejected_stale_quote", proposal, {"age_seconds": age})
        session.commit()
        return ActionResult(
            False,
            "STALE_QUOTE",
            "The quote is older than the desk will trade against. No paper order was created.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    reference = D(proposal.reference_price)
    last = D(quote.last)
    move_bps = (abs(last - reference) / reference) * Decimal(10000) if reference else Decimal(0)
    tolerance = Decimal(get_settings().quote_move_tolerance_bps)
    if move_bps > tolerance:
        proposal.status = "changed"
        proposal.updated_at = now
        _audit(
            session,
            user.email,
            "proposal_changed",
            proposal,
            {"reference_price": reference, "fresh_last": last, "move_bps": move_bps},
        )
        session.commit()
        return ActionResult(
            False,
            "QUOTE_MOVED",
            "The demo quote moved beyond tolerance. The proposal was not executed.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )

    account = session.get(Account, proposal.account_id)
    profile = session.get(RiskProfile, proposal.risk_profile_id)
    assert account is not None and profile is not None
    fresh_price = D(quote.ask) if proposal.side == "BUY" else D(quote.bid)
    snapshot = snapshot_for(session, account, proposal.instrument_id, feed)
    decision = evaluate(
        RiskIntent(
            side=proposal.side,
            quantity=D(proposal.quantity),
            price=fresh_price,
            stop_price=D(proposal.stop_price),
            target_price=D(proposal.target_price),
            multiplier=_multiplier(session, proposal.instrument_id),
        ),
        snapshot,
        profile_view(profile),
    )
    event = record_risk_event(
        session,
        account_id=account.id,
        signal_id=proposal.signal_id,
        proposal_id=proposal.id,
        stage="on_approve",
        decision=decision,
        snapshot=snapshot,
    )
    proposal.risk_outcome = decision.outcome
    proposal.risk_reasons = decision.reasons
    proposal.max_loss = decision.max_loss
    proposal.reward = decision.reward
    proposal.updated_at = now
    if decision.outcome not in {"PASS", "PASS_WITH_WARNING"}:
        proposal.status = "blocked"
        _audit(session, user.email, "approve_rejected_risk", proposal, {"risk_event_id": event.id})
        session.commit()
        halted = decision.outcome == "HALT_NEW_ENTRIES"
        return ActionResult(
            False,
            "HALTED" if halted else "RISK_REJECTED",
            "New entries are halted. No paper order was created and nothing was liquidated."
            if halted
            else "Fresh risk check rejected the proposal. No paper order was created.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
            risk_outcome=decision.outcome,
            risk_reasons=decision.reasons,
        )

    dispatch_paper(session, proposal, quote)
    existing = _order_row(session, proposal)
    proposal.status = "approved"
    proposal.updated_at = utcnow()
    session.add(
        Approval(
            proposal_id=proposal.id,
            user_id=user.id,
            action="approve",
            proposal_hash=proposal.proposal_hash,
            note="",
            created_at=utcnow(),
        )
    )
    _audit(session, user.email, "proposal_approved", proposal, {"order_id": None if existing is None else existing.id})
    session.commit()
    return ActionResult(
        ok=True,
        code="APPROVED",
        message="Approved. Paper order filled.",
        proposal_id=proposal.id,
        proposal_status=proposal.status,
        proposal_hash=proposal.proposal_hash,
        order=None if existing is None else _order_dict(existing),
        risk_outcome=decision.outcome,
        risk_reasons=decision.reasons,
    )


def reject_proposal(session: Session, proposal_id: int, presented_hash: str, user_id: int, note: str = "") -> ActionResult:
    proposal = _load(session, proposal_id)
    user = session.get(User, user_id)
    if proposal is None or user is None:
        return ActionResult(False, "NOT_FOUND", "Proposal was not found.", proposal_id, "missing", presented_hash)
    if _order_row(session, proposal) is not None or proposal.status == "approved":
        replay = _replay(session, proposal, user)
        session.commit()
        return replay or ActionResult(False, "NOT_APPROVABLE", "Already approved.", proposal.id, proposal.status, proposal.proposal_hash)
    if proposal.status == "rejected":
        session.commit()
        return ActionResult(True, "REPLAY", "Proposal was already rejected.", proposal.id, proposal.status, proposal.proposal_hash, True)
    if not _hash_ok(proposal, presented_hash):
        session.commit()
        return ActionResult(False, "HASH_MISMATCH", "Hash does not match. Nothing was rejected.", proposal.id, proposal.status, proposal.proposal_hash)
    proposal.status = "rejected"
    proposal.updated_at = utcnow()
    session.add(
        Approval(
            proposal_id=proposal.id,
            user_id=user.id,
            action="reject",
            proposal_hash=proposal.proposal_hash,
            note=note or "",
            created_at=utcnow(),
        )
    )
    _audit(session, user.email, "proposal_rejected", proposal, {"note": note})
    session.commit()
    return ActionResult(
        ok=True,
        code="REJECTED",
        message="Proposal rejected. No paper order was created.",
        proposal_id=proposal.id,
        proposal_status=proposal.status,
        proposal_hash=proposal.proposal_hash,
    )


def edit_proposal(
    session: Session,
    proposal_id: int,
    presented_hash: str,
    user_id: int,
    *,
    quantity,
    stop_price,
    target_price,
) -> ActionResult:
    proposal = _load(session, proposal_id)
    user = session.get(User, user_id)
    if proposal is None or user is None:
        return ActionResult(False, "NOT_FOUND", "Proposal was not found.", proposal_id, "missing", presented_hash)
    if proposal.status in {"approved", "rejected", "expired", "changed"} or _order_row(session, proposal) is not None:
        return ActionResult(
            False,
            "NOT_EDITABLE",
            f"Proposal is {proposal.status} and cannot be edited.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )
    if not _hash_ok(proposal, presented_hash):
        session.commit()
        return ActionResult(False, "HASH_MISMATCH", "Hash does not match. Terms were not changed.", proposal.id, proposal.status, proposal.proposal_hash)

    qty = q_qty(quantity)
    stop = q_money(stop_price)
    target = q_money(target_price)
    instrument = session.get(Instrument, proposal.instrument_id)
    fractional = instrument is not None and instrument.asset_class in {"crypto", "forex"}
    if qty <= 0 or (not fractional and qty != qty.to_integral_value()):
        return ActionResult(
            False,
            "VALIDATION",
            "Quantity must be positive. Equity, ETF, option, and future orders use whole contracts.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )

    now = utcnow()
    feed = refresh_feed(session, now)
    quote = latest_quote(session, proposal.instrument_id)
    if quote is None:
        return ActionResult(False, "NO_QUOTE", "No demo quote is available.", proposal.id, proposal.status, proposal.proposal_hash)
    reference = D(quote.ask) if proposal.side == "BUY" else D(quote.bid)
    if proposal.side == "BUY" and not (stop < reference and target > reference):
        return ActionResult(
            False,
            "VALIDATION",
            "For a buy, the stop must be below the quote and the target above it.",
            proposal.id,
            proposal.status,
            proposal.proposal_hash,
        )

    proposal.quantity = qty
    proposal.stop_price = stop
    proposal.target_price = target
    proposal.reference_price = q_money(quote.last)
    payload = canonical_payload(
        account_id=proposal.account_id,
        instrument_id=proposal.instrument_id,
        side=proposal.side,
        quantity=proposal.quantity,
        order_type=proposal.order_type,
        limit_price=proposal.limit_price,
        stop_price=proposal.stop_price,
        target_price=proposal.target_price,
        signal_id=proposal.signal_id,
    )
    digest, blob = proposal_hash(payload)
    proposal.proposal_hash = digest
    proposal.canonical_payload = blob
    proposal.expires_at = now + timedelta(seconds=get_settings().demo_proposal_ttl_seconds)
    proposal.updated_at = now

    account = session.get(Account, proposal.account_id)
    profile = session.get(RiskProfile, proposal.risk_profile_id)
    assert account is not None and profile is not None
    snapshot = snapshot_for(session, account, proposal.instrument_id, feed)
    decision = evaluate(
        RiskIntent(
            proposal.side,
            qty,
            reference,
            stop,
            target,
            multiplier=_multiplier(session, proposal.instrument_id),
        ),
        snapshot,
        profile_view(profile),
    )
    record_risk_event(
        session,
        account_id=account.id,
        signal_id=proposal.signal_id,
        proposal_id=proposal.id,
        stage="edit",
        decision=decision,
        snapshot=snapshot,
    )
    proposal.risk_outcome = decision.outcome
    proposal.risk_reasons = decision.reasons
    proposal.max_loss = decision.max_loss
    proposal.reward = decision.reward
    proposal.status = "pending" if decision.outcome in {"PASS", "PASS_WITH_WARNING"} else "blocked"
    session.add(
        Approval(
            proposal_id=proposal.id,
            user_id=user.id,
            action="edit",
            proposal_hash=presented_hash,
            note=f"revalidated:{digest}",
            created_at=now,
        )
    )
    _audit(session, user.email, "proposal_edited", proposal, {"new_hash": digest, "risk_outcome": decision.outcome})
    session.commit()
    return ActionResult(
        ok=decision.outcome in {"PASS", "PASS_WITH_WARNING"},
        code="REVALIDATED"
        if decision.outcome in {"PASS", "PASS_WITH_WARNING"}
        else ("HALTED" if decision.outcome == "HALT_NEW_ENTRIES" else "RISK_REJECTED"),
        message="Terms updated and risk was run again."
        if decision.outcome in {"PASS", "PASS_WITH_WARNING"}
        else "Terms updated, but the fresh risk check did not pass. Nothing was executed.",
        proposal_id=proposal.id,
        proposal_status=proposal.status,
        proposal_hash=proposal.proposal_hash,
        risk_outcome=decision.outcome,
        risk_reasons=decision.reasons,
    )

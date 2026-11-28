"""Shared pre-trade stages used by LangGraph and the plain state machine.

Order dispatch is intentionally not a stage. Paper execution lives in
services.order_management and is called only after a human approves.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import Account, AuditEvent, Instrument, RiskProfile, Signal
from services.approvals.proposals import (
    create_proposal,
    intent_from_signal,
    profile_view,
    record_risk_event,
)
from services.market_data.catalog import CATALOG
from services.market_data.feed import latest_quote, refresh_feed
from services.order_management.pnl import gross_exposure, mark_to_market, position_qty
from services.risk_engine.controls import blocks_new_entries, get_control
from services.risk_engine.engine import AccountSnapshot, evaluate
from services.strategies.ema_trend import generate_signal
from services.strategies.runner import generate_library_signal
from services.util import D, jsonable, utcnow


def _blank() -> dict:
    return {
        "stage": "init",
        "stages_completed": [],
        "signal_id": None,
        "proposal_id": None,
        "risk_event_id": None,
        "stopped_reason": None,
    }


def _advance(state: dict, stage: str, **updates) -> dict:
    merged = dict(state)
    merged.update(updates)
    merged["stage"] = stage
    completed = list(state.get("stages_completed") or [])
    if stage not in completed:
        completed.append(stage)
    merged["stages_completed"] = completed
    return merged


def load_market_data(session: Session, state: dict) -> dict:
    refresh_feed(session)
    return _advance(state, "load_market_data")


def generate_signal_stage(session: Session, state: dict) -> dict:
    account = session.query(Account).order_by(Account.id.asc()).first()
    profile = (
        session.query(RiskProfile)
        .filter_by(account_id=account.id, is_active=True)
        .order_by(RiskProfile.id.asc())
        .first()
        if account is not None
        else None
    )
    if account is None or profile is None:
        return _advance(state, "generate_signal", stopped_reason="not_seeded")
    mark = mark_to_market(session, account)
    strategy_key = state.get("strategy_key")
    symbol = state.get("symbol")
    if strategy_key and not (strategy_key == "ema_trend" and not symbol):
        signal = generate_library_signal(session, account, profile, mark.equity, strategy_key, symbol)
    else:
        signal = generate_signal(session, account, profile, mark.equity)
    if signal is None:
        return _advance(state, "generate_signal", stopped_reason="no_trend")
    session.add(
        AuditEvent(
            actor="workflow",
            action="signal_generated",
            entity_type="signal",
            entity_id=str(signal.id),
            payload=jsonable(
                {
                    "instrument_id": signal.instrument_id,
                    "side": signal.side,
                    "quantity": signal.quantity,
                    "note": "signal does not place an order",
                }
            ),
            created_at=utcnow(),
        )
    )
    session.flush()
    return _advance(state, "generate_signal", signal_id=signal.id, stopped_reason=None)


def _assess(session: Session, signal: Signal):
    account = session.get(Account, signal.account_id)
    profile = session.get(RiskProfile, _active_profile_id(session, signal.account_id))
    quote = latest_quote(session, signal.instrument_id)
    instrument = session.get(Instrument, signal.instrument_id)
    assert account is not None and profile is not None and quote is not None and instrument is not None
    mark = mark_to_market(session, account)
    control = get_control(session, account.id)
    spec = CATALOG.get(instrument.symbol)
    multiplier = D(spec.multiplier) if spec is not None else D(instrument.multiplier or 1)
    snapshot = AccountSnapshot(
        equity=mark.equity,
        cash=mark.cash,
        sod_equity=mark.sod_equity,
        position_qty=position_qty(session, account.id, signal.instrument_id),
        today_pnl=mark.today_pnl,
        feed=quote.source,
        session=quote.session,
        gross_exposure=gross_exposure(session, account),
        kill_switch=bool(control.kill_switch),
        paused=bool(control.paused),
        halt_new_entries=blocks_new_entries(control),
    )
    price = quote.ask if signal.side == "BUY" else quote.bid
    decision = evaluate(intent_from_signal(signal, price, multiplier), snapshot, profile_view(profile))
    return profile, snapshot, decision


def _active_profile_id(session: Session, account_id: int) -> int:
    profile = (
        session.query(RiskProfile)
        .filter_by(account_id=account_id, is_active=True)
        .order_by(RiskProfile.id.asc())
        .one()
    )
    return profile.id


def risk_check(session: Session, state: dict) -> dict:
    signal = session.get(Signal, state["signal_id"])
    if signal is None:
        return _advance(state, "risk_check", stopped_reason="missing_signal")
    _profile, snapshot, decision = _assess(session, signal)
    event = record_risk_event(
        session,
        account_id=signal.account_id,
        signal_id=signal.id,
        proposal_id=None,
        stage="pre_approval",
        decision=decision,
        snapshot=snapshot,
    )
    return _advance(state, "risk_check", risk_event_id=event.id)


def create_proposal_stage(session: Session, state: dict) -> dict:
    signal = session.get(Signal, state["signal_id"])
    if signal is None:
        return _advance(state, "create_proposal", stopped_reason="missing_signal")
    profile, _snapshot, decision = _assess(session, signal)
    proposal = create_proposal(
        session,
        signal=signal,
        profile=profile,
        snapshot=_snapshot,
        decision=decision,
        risk_event_id=state.get("risk_event_id"),
    )
    advanced = _advance(state, "create_proposal", proposal_id=proposal.id)
    advanced["stage"] = "await_approval"
    return advanced


def run_state_machine(session: Session) -> dict:
    state = _blank()
    state = load_market_data(session, state)
    state = generate_signal_stage(session, state)
    if state.get("stopped_reason"):
        return state
    state = risk_check(session, state)
    if state.get("stopped_reason"):
        return state
    state = create_proposal_stage(session, state)
    return state

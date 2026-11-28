"""Edge cases on the way from a proposal to a paper fill."""

from datetime import timedelta
from decimal import Decimal

from database.models import (
    Account,
    Fill,
    Instrument,
    MarketQuote,
    Order,
    Position,
    RiskEvent,
    Signal,
    TradeProposal,
    User,
)
from database.seed import DEMO_EMAIL
from services.approvals.hashing import canonical_payload, proposal_hash
from services.approvals.service import approve_proposal, edit_proposal
from services.broker_adapters.registry import get_adapter
from services.market_data.feed import refresh_feed
from services.order_management.partial import apply_fill_slice
from services.order_management.reconcile import ExecutionError
from services.risk_engine.controls import set_kill_switch, set_paused
from services.util import D, q_money, q_qty, utcnow
from services.workflow.machine import run_cycle


def _user(session) -> User:
    return session.query(User).filter_by(email=DEMO_EMAIL).one()


def _proposal(session) -> TradeProposal:
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    assert proposal is not None
    assert session.query(Order).count() == 0
    return proposal


def _rehash(proposal: TradeProposal) -> None:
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


def test_expired_approve_creates_no_order(session):
    proposal = _proposal(session)
    proposal.expires_at = utcnow() - timedelta(seconds=1)
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "EXPIRED"
    assert session.query(Order).count() == 0


def test_duplicate_approve_returns_the_same_paper_order(session):
    proposal = _proposal(session)
    user_id = _user(session).id
    first = approve_proposal(session, proposal.id, proposal.proposal_hash, user_id)
    second = approve_proposal(session, proposal.id, proposal.proposal_hash, user_id)
    assert first.ok and second.idempotent_replay
    assert first.order["id"] == second.order["id"]
    assert session.query(Order).count() == 1
    assert session.query(Fill).count() == 1


def test_edit_of_quantity_and_price_rehashes_and_reruns_risk(session):
    proposal = _proposal(session)
    previous = proposal.proposal_hash
    user_id = _user(session).id
    new_qty = q_qty(D(proposal.quantity) - 1)
    new_stop = q_money(D(proposal.stop_price) - Decimal("0.05"))
    new_target = q_money(D(proposal.target_price) + Decimal("0.10"))
    edited = edit_proposal(
        session,
        proposal.id,
        previous,
        user_id,
        quantity=str(new_qty),
        stop_price=str(new_stop),
        target_price=str(new_target),
    )
    assert edited.ok is True
    assert edited.proposal_hash != previous
    assert edited.risk_outcome in {"PASS", "PASS_WITH_WARNING"}
    stored = session.get(TradeProposal, proposal.id)
    assert stored.quantity == new_qty
    assert stored.stop_price == new_stop
    assert stored.target_price == new_target
    event = session.query(RiskEvent).filter_by(proposal_id=proposal.id, stage="edit").one()
    assert event.outcome == edited.risk_outcome
    stale = approve_proposal(session, proposal.id, previous, user_id)
    assert stale.code == "HASH_MISMATCH"
    assert session.query(Order).count() == 0
    filled = approve_proposal(session, proposal.id, edited.proposal_hash, user_id)
    assert filled.ok is True
    assert session.query(Order).count() == 1


def test_kill_switch_blocks_a_pending_proposal_without_liquidation(session):
    proposal = _proposal(session)
    account = session.query(Account).one()
    set_kill_switch(session, account, True)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "HALTED"
    assert session.query(Order).count() == 0
    assert session.query(Position).count() == 0


def test_paused_account_cannot_approve_a_new_entry(session):
    proposal = _proposal(session)
    account = session.query(Account).one()
    set_paused(session, account, True)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "HALTED"
    assert session.query(Order).count() == 0
    assert session.query(Fill).count() == 0


def test_daily_loss_halts_the_pending_approval(session):
    proposal = _proposal(session)
    account = session.query(Account).one()
    account.cash = q_money("98000")
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "RISK_REJECTED"
    assert result.risk_outcome == "REJECT"
    assert any(reason["code"] == "DAILY_LOSS_LIMIT" for reason in result.risk_reasons)
    assert session.query(Order).count() == 0


def test_short_sale_is_rejected_on_approve(session):
    proposal = _proposal(session)
    proposal.side = "SELL"
    proposal.quantity = q_qty("5")
    proposal.stop_price = q_money(D(proposal.reference_price) + Decimal("1"))
    proposal.target_price = q_money(D(proposal.reference_price) - Decimal("1"))
    _rehash(proposal)
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "RISK_REJECTED"
    assert any(reason["code"] == "SHORT_SALE" for reason in result.risk_reasons)
    assert session.query(Order).count() == 0


def test_oversized_notional_is_rejected_on_approve(session):
    proposal = _proposal(session)
    proposal.quantity = q_qty("1000")
    _rehash(proposal)
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "RISK_REJECTED"
    assert any(reason["code"] == "OVERSIZED_NOTIONAL" for reason in result.risk_reasons)
    assert session.query(Order).count() == 0


def test_zero_and_negative_quantity_cannot_execute(session):
    user_id = _user(session).id
    zero = _proposal(session)
    zero.quantity = q_qty("0")
    _rehash(zero)
    session.flush()
    refused = approve_proposal(session, zero.id, zero.proposal_hash, user_id)
    assert refused.code == "VALIDATION"
    negative = _proposal(session)
    negative.quantity = q_qty("-2")
    _rehash(negative)
    session.flush()
    refused_negative = approve_proposal(session, negative.id, negative.proposal_hash, user_id)
    assert refused_negative.code == "VALIDATION"
    edited = edit_proposal(
        session,
        negative.id,
        negative.proposal_hash,
        user_id,
        quantity="-1",
        stop_price=str(negative.stop_price),
        target_price=str(negative.target_price),
    )
    assert edited.code == "VALIDATION"
    assert session.query(Order).count() == 0


def test_missing_quote_blocks_approval(session, monkeypatch):
    proposal = _proposal(session)
    monkeypatch.setattr(
        "services.approvals.service.refresh_feed",
        lambda *_args, **_kwargs: {"session": "regular", "source": "demo_delayed"},
    )
    session.query(MarketQuote).filter_by(instrument_id=proposal.instrument_id).delete()
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "NO_QUOTE"
    assert session.query(Order).count() == 0


def test_stale_quote_blocks_approval(session, monkeypatch):
    proposal = _proposal(session)
    monkeypatch.setattr(
        "services.approvals.service.refresh_feed",
        lambda *_args, **_kwargs: {"session": "regular", "source": "demo_delayed"},
    )
    quote = session.query(MarketQuote).filter_by(instrument_id=proposal.instrument_id).order_by(MarketQuote.id.desc()).one()
    quote.as_of = utcnow() - timedelta(minutes=10)
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "STALE_QUOTE"
    assert session.query(Order).count() == 0


def test_halted_instrument_and_closed_session_cannot_fill(session, monkeypatch):
    halted = _proposal(session)
    instrument = session.get(Instrument, halted.instrument_id)
    instrument.trading_status = "halted"
    session.flush()
    result = approve_proposal(session, halted.id, halted.proposal_hash, _user(session).id)
    assert result.code == "INSTRUMENT_HALTED"
    assert session.query(Order).count() == 0

    closed = _proposal(session)
    other = session.get(Instrument, closed.instrument_id)
    other.trading_status = "closed"
    session.flush()
    closed_result = approve_proposal(session, closed.id, closed.proposal_hash, _user(session).id)
    assert closed_result.code == "SESSION_CLOSED"
    assert session.query(Order).count() == 0

    live = _proposal(session)
    row = session.get(Instrument, live.instrument_id)
    row.trading_status = "open"
    refresh_feed(session)
    quote = (
        session.query(MarketQuote).filter_by(instrument_id=row.id).order_by(MarketQuote.id.desc()).first()
    )
    assert quote is not None
    quote.source = "broker"
    session.flush()
    monkeypatch.setattr("services.approvals.service.session_for", lambda *_args, **_kwargs: "closed")
    calendar = approve_proposal(session, live.id, live.proposal_hash, _user(session).id)
    assert calendar.code == "SESSION_CLOSED"
    assert session.query(Order).count() == 0


def test_paper_partial_slice_does_not_double_count(session):
    proposal = _proposal(session)
    account = session.query(Account).one()
    cash_before = D(account.cash)
    price = q_money("100")
    total = q_qty("10")
    now = utcnow()
    order = Order(
        account_id=proposal.account_id,
        instrument_id=proposal.instrument_id,
        proposal_id=proposal.id,
        client_order_id=proposal.client_order_id,
        broker="paper",
        side="BUY",
        quantity=total,
        order_type="MARKET",
        status="accepted",
        filled_qty=q_qty("0"),
        created_at=now,
        updated_at=now,
    )
    session.add(order)
    session.flush()
    assert apply_fill_slice(session, order, q_qty("4"), price) == "partial"
    position = session.query(Position).filter_by(instrument_id=proposal.instrument_id).one()
    assert position.quantity == q_qty("4")
    assert D(account.cash) == q_money(cash_before - Decimal("400"))
    assert apply_fill_slice(session, order, q_qty("6"), price) == "filled"
    assert position.quantity == total
    assert D(account.cash) == q_money(cash_before - Decimal("1000"))
    assert session.query(Fill).count() == 2
    try:
        apply_fill_slice(session, order, q_qty("1"), price)
    except ExecutionError as exc:
        assert exc.code == "OVERFILL"
    else:
        raise AssertionError("an extra slice was accepted")
    assert position.quantity == total


def test_full_paper_fill_has_no_leaves(session):
    proposal = _proposal(session)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.ok is True
    assert result.order["partial"] is False
    assert D(result.order["leaves_qty"]) == 0
    assert D(result.order["filled_qty"]) == D(result.order["quantity"])
    assert get_adapter("paper", session, proposal.account_id).capabilities()["live_trading"] is False


def test_dashboard_matches_portfolio_after_two_fills(client):
    first = client.post("/api/cycles")
    assert first.status_code == 200, first.text
    spy = first.json()["proposal"]
    assert client.get("/api/orders").json()["orders"] == []
    approved = client.post(f"/api/proposals/{spy['id']}/approve", json={"proposal_hash": spy["proposal_hash"]})
    assert approved.status_code == 200, approved.text
    second = client.post("/api/cycles", params={"strategy_key": "momentum", "symbol": "NVDA"})
    assert second.status_code == 200, second.text
    nvda = second.json()["proposal"]
    assert nvda["symbol"] == "NVDA"
    assert len(client.get("/api/orders").json()["orders"]) == 1
    second_fill = client.post(f"/api/proposals/{nvda['id']}/approve", json={"proposal_hash": nvda["proposal_hash"]})
    assert second_fill.status_code == 200, second_fill.text
    dashboard = client.get("/api/dashboard").json()
    portfolio = client.get("/api/positions").json()
    # Without a connected broker, desk balances stay blank and positions are withheld.
    assert dashboard["account"].get("balances_live") is False
    assert dashboard["account"]["equity"] is None
    assert dashboard["account"]["cash"] is None
    assert portfolio["account"]["equity"] is None
    assert portfolio["positions"] == []
    assert dashboard["positions"] == []
    assert len(client.get("/api/orders").json()["orders"]) == 2
    assert client.get("/api/signals").json()["signals"]
    assert Signal is not None
    assert {row["symbol"] for row in client.get("/api/orders").json()["orders"]} == {"SPY", "NVDA"}

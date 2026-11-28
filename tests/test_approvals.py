"""Expiry, idempotent approval, and a fresh risk check on the way to a paper fill."""

from datetime import timedelta
from decimal import Decimal

from database.models import Account, Fill, Order, RiskEvent, TradeProposal, User
from database.seed import DEMO_EMAIL
from services.approvals.service import approve_proposal, edit_proposal
from services.order_management.pnl import mark_to_market
from services.util import q_money, utcnow
from services.workflow.machine import run_cycle


def _user(session) -> User:
    return session.query(User).filter_by(email=DEMO_EMAIL).one()


def _proposal(session) -> TradeProposal:
    result = run_cycle(session)
    proposal = session.get(TradeProposal, result["proposal_id"])
    assert proposal is not None
    return proposal


def test_expired_proposal_cannot_execute(session):
    proposal = _proposal(session)
    proposal.expires_at = utcnow() - timedelta(seconds=5)
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.ok is False
    assert result.code == "EXPIRED"
    assert session.query(Order).count() == 0
    assert session.query(Fill).count() == 0
    assert session.get(TradeProposal, proposal.id).status == "expired"


def test_duplicate_approve_does_not_duplicate_the_order(session):
    proposal = _proposal(session)
    user_id = _user(session).id
    first = approve_proposal(session, proposal.id, proposal.proposal_hash, user_id)
    second = approve_proposal(session, proposal.id, proposal.proposal_hash, user_id)
    assert first.ok is True
    assert first.code == "APPROVED"
    assert second.ok is True
    assert second.idempotent_replay is True
    assert first.order["id"] == second.order["id"]
    assert session.query(Order).count() == 1
    assert session.query(Fill).count() == 1
    order = session.query(Order).one()
    assert order.broker == "paper"
    assert order.status == "filled"
    assert order.client_order_id == proposal.client_order_id


def test_hash_mismatch_does_not_execute(session):
    proposal = _proposal(session)
    result = approve_proposal(session, proposal.id, "a" * 64, _user(session).id)
    assert result.code == "HASH_MISMATCH"
    assert session.query(Order).count() == 0


def test_approve_reruns_risk_and_blocks_a_daily_loss(session):
    proposal = _proposal(session)
    account = session.query(Account).one()
    account.cash = q_money("98000")
    session.flush()
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.code == "RISK_REJECTED"
    assert result.risk_outcome == "REJECT"
    assert any(reason["code"] == "DAILY_LOSS_LIMIT" for reason in result.risk_reasons)
    assert session.query(Order).count() == 0
    event = (
        session.query(RiskEvent)
        .filter_by(proposal_id=proposal.id, stage="on_approve")
        .one()
    )
    assert event.outcome == "REJECT"


def test_edit_revalidates_and_oversized_qty_cannot_execute(session):
    proposal = _proposal(session)
    user_id = _user(session).id
    previous_hash = proposal.proposal_hash
    edited = edit_proposal(
        session,
        proposal.id,
        previous_hash,
        user_id,
        quantity="1000",
        stop_price=str(proposal.stop_price),
        target_price=str(proposal.target_price),
    )
    assert edited.proposal_hash != previous_hash
    assert edited.risk_outcome == "REJECT"
    assert session.get(TradeProposal, proposal.id).status == "blocked"
    blocked = approve_proposal(session, proposal.id, edited.proposal_hash, user_id)
    assert blocked.code == "RISK_REJECTED"
    assert session.query(Order).count() == 0


def test_api_approve_is_idempotent(client):
    cycle = client.post("/api/cycles")
    assert cycle.status_code == 200, cycle.text
    proposal = cycle.json()["proposal"]
    assert proposal["status"] == "pending"
    body = {"proposal_hash": proposal["proposal_hash"]}
    first = client.post(f"/api/proposals/{proposal['id']}/approve", json=body)
    second = client.post(f"/api/proposals/{proposal['id']}/approve", json=body)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.json()["idempotent_replay"] is True
    orders = client.get("/api/orders")
    assert orders.status_code == 200
    assert len(orders.json()["orders"]) == 1
    dashboard = client.get("/api/dashboard")
    assert dashboard.json()["broker"]["status"] in {"connected", "ready"}
    assert dashboard.json()["broker"]["live_trading"] is False
    assert dashboard.json()["live_trading"] is False


def test_paper_fill_reconciles_cash_position_and_pnl(session):
    proposal = _proposal(session)
    before = D_cash(session)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user(session).id)
    assert result.ok is True
    account = session.query(Account).one()
    mark = mark_to_market(session, account)
    assert len(mark.positions) == 1
    position = mark.positions[0]
    assert position["quantity"] == Decimal(result.order["quantity"])
    fill_price = Decimal(result.order["avg_fill_price"])
    expected_cash = q_money(before - position["quantity"] * fill_price)
    assert mark.cash == expected_cash
    assert abs(mark.today_pnl) < Decimal("1")


def D_cash(session) -> Decimal:
    return Decimal(str(session.query(Account).one().cash))

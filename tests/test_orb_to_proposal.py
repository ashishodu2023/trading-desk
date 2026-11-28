"""ORB bot → hashed proposal → human approve → local paper fill."""

from __future__ import annotations

from decimal import Decimal

from bot.config import load_strategy
from bot.paper import demo_session
from database.models import Order, TradeProposal, User
from database.seed import DEMO_EMAIL
from services.approvals.service import approve_proposal
from services.orb_bridge.propose import run_orb_demo_to_proposal


def test_orb_demo_becomes_desk_proposal_and_paper_fill(session):
    payload = run_orb_demo_to_proposal(session, equity=Decimal("10000"))
    assert payload["ok"] is True
    assert payload["live_trading"] is False
    proposal_info = payload["proposal"]
    assert proposal_info["proposal_id"]
    assert proposal_info["proposal_hash"]
    assert len(proposal_info["proposal_hash"]) == 64
    assert proposal_info["proposal_status"] == "pending"
    assert proposal_info["risk_outcome"] in {"PASS", "PASS_WITH_WARNING"}
    assert "4173" in proposal_info["chart_url"]

    proposal = session.get(TradeProposal, proposal_info["proposal_id"])
    assert proposal is not None
    assert proposal.status == "pending"
    user = session.query(User).filter_by(email=DEMO_EMAIL).one()

    result = approve_proposal(session, proposal.id, proposal.proposal_hash, user.id)
    assert result.ok is True
    assert result.code == "APPROVED"
    assert result.order is not None
    assert result.order["live_trading"] is False

    order = (
        session.query(Order)
        .filter_by(client_order_id=proposal.client_order_id)
        .one()
    )
    assert order.status in {"filled", "partial"}
    assert order.broker == "paper"


def test_cli_demo_proposes_into_desk(tmp_path, monkeypatch):
    # Dedicated DB so CLI propose does not contend with an open test session.
    url = f"sqlite:///{tmp_path / 'cli-propose.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("TESTING", "1")
    from database.session import configure, init_db, session_scope
    from database.seed import seed

    configure(url)
    init_db()
    with session_scope() as session:
        seed(session)
        from database.models import Account
        from services.util import q_money

        account = session.query(Account).one()
        account.cash = q_money("100000")
        account.sod_equity = q_money("100000")
    config = load_strategy()
    result = demo_session(Decimal("10000"), config, propose=True)
    assert result["product"] == "Stampfill"
    assert result["live_trading"] is False
    row = result["results"][0]
    assert row["status"] == "proposed", row.get("proposal")
    assert row["proposal"]["proposal_id"]
    with session_scope() as session:
        assert session.get(TradeProposal, row["proposal"]["proposal_id"]) is not None


def test_orb_api_demo_propose_and_approve(client):
    response = client.post("/api/orb/demo-propose")
    assert response.status_code == 200
    body = response.json()
    assert body["live_trading"] is False
    assert body["product"] == "Stampfill"
    proposal = body["proposal"]
    assert proposal and proposal["proposal_id"]
    proposal_hash = proposal["proposal_hash"]
    proposal_id = proposal["proposal_id"]

    approve = client.post(
        f"/api/proposals/{proposal_id}/approve",
        json={"proposal_hash": proposal_hash},
    )
    assert approve.status_code == 200
    approved = approve.json()
    assert approved["ok"] is True
    assert approved["order"] is not None
    assert approved.get("live_trading", False) is False or approved["order"].get("live_trading") is False

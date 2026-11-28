"""Alpaca stays on the paper API and cannot skip approval or risk."""

import json

import httpx

from services.approvals.service import approve_proposal
from services.broker_adapters.alpaca_paper import AlpacaPaperBroker, alpaca_summary
from services.broker_adapters.alpaca_route import send_approved_to_alpaca_paper
from services.broker_adapters.base import LiveTradingDisabled
from services.workflow.machine import run_cycle
from database.models import Order, TradeProposal, User
from database.seed import DEMO_EMAIL


def _keys(monkeypatch, url="https://paper-api.alpaca.markets"):
    monkeypatch.setenv("ALPACA_API_KEY", "test-key")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "test-secret")
    monkeypatch.setenv("ALPACA_PAPER_BASE_URL", url)


def _client(handler) -> httpx.Client:
    return httpx.Client(base_url="https://paper-api.alpaca.markets", transport=httpx.MockTransport(handler))


def test_missing_keys_stay_not_connected(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    summary = alpaca_summary()
    assert summary["status"] == "not_connected"
    assert summary["live_trading"] is False
    assert summary["credentials"] is False
    assert summary["message"] == "Alpaca credentials are not set"
    assert summary["positions"] == []


def test_live_host_is_refused(monkeypatch):
    _keys(monkeypatch, "https://api.alpaca.markets")
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        return httpx.Response(500)

    summary = alpaca_summary(AlpacaPaperBroker(_client(handler)))
    assert summary["status"] == "not_connected"
    assert summary["live_trading"] is False
    assert called["n"] == 0
    assert "Live" in summary["message"]


def test_paper_account_and_positions(monkeypatch):
    _keys(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "paper-api.alpaca.markets"
        assert request.headers["APCA-API-KEY-ID"] == "test-key"
        assert "test-secret" not in str(request.url)
        if request.url.path == "/v2/account":
            return httpx.Response(200, json={"status": "ACTIVE", "cash": "100.00", "equity": "140.00", "buying_power": "100.00", "currency": "USD"})
        if request.url.path == "/v2/positions":
            return httpx.Response(200, json=[{"symbol": "SPY", "qty": "1", "avg_entry_price": "500", "market_value": "510", "unrealized_pl": "10", "side": "long"}])
        return httpx.Response(404)

    summary = alpaca_summary(AlpacaPaperBroker(_client(handler)))
    assert summary["status"] == "connected"
    assert summary["connected"] is True
    assert summary["live_trading"] is False
    assert summary["account"]["equity"] == "140.00"
    assert summary["positions"][0]["symbol"] == "SPY"


def test_unapproved_proposal_is_not_sent(session, monkeypatch):
    _keys(monkeypatch)
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        return httpx.Response(500)

    result = send_approved_to_alpaca_paper(session, proposal.id, proposal.proposal_hash, AlpacaPaperBroker(_client(handler)))
    assert result["ok"] is False
    assert result["code"] == "NOT_APPROVED"
    assert called["n"] == 0
    assert session.query(Order).count() == 0


def test_approved_order_reaches_paper_only_after_risk_passes(session, monkeypatch):
    _keys(monkeypatch)
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    user = session.query(User).filter_by(email=DEMO_EMAIL).one()
    approved = approve_proposal(session, proposal.id, proposal.proposal_hash, user.id)
    assert approved.ok is True
    posts = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "paper-api.alpaca.markets"
        if request.method == "GET" and "by_client_order_id" in request.url.path:
            return httpx.Response(404, json={"message": "not found"})
        if request.method == "POST" and request.url.path == "/v2/orders":
            body = json.loads(request.content.decode())
            posts.append(body)
            assert body["type"] == "market"
            assert body["side"] == "buy"
            return httpx.Response(200, json={"id": "alpaca-1", "status": "accepted", "client_order_id": body["client_order_id"], "symbol": body["symbol"], "qty": body["qty"]})
        return httpx.Response(404)

    result = send_approved_to_alpaca_paper(session, proposal.id, proposal.proposal_hash, AlpacaPaperBroker(_client(handler)))
    assert result["ok"] is True
    assert result["live_trading"] is False
    assert result["order"]["mode"] in {"ready", "paper"}
    assert posts and posts[0]["symbol"] == "SPY"
    assert session.query(Order).count() == 1


def test_risk_rejection_does_not_call_alpaca(session, monkeypatch):
    _keys(monkeypatch)
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    user = session.query(User).filter_by(email=DEMO_EMAIL).one()
    assert approve_proposal(session, proposal.id, proposal.proposal_hash, user.id).ok
    from services.risk_engine.controls import set_kill_switch
    from database.models import Account

    set_kill_switch(session, session.query(Account).one(), True)
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        return httpx.Response(500)

    result = send_approved_to_alpaca_paper(session, proposal.id, proposal.proposal_hash, AlpacaPaperBroker(_client(handler)))
    assert result["code"] == "RISK_REJECTED"
    assert called["n"] == 0


def test_existing_client_order_is_not_posted_again(monkeypatch):
    _keys(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"id": "already", "status": "accepted", "client_order_id": "abc", "symbol": "SPY", "qty": "1", "side": "buy"})
        raise AssertionError("a second paper order was posted")

    result = AlpacaPaperBroker(_client(handler)).submit_order(
        {"approved": True, "live": False, "symbol": "SPY", "quantity": "1", "side": "buy", "client_order_id": "abc"}
    )
    assert result["replayed"] is True
    assert result["live_trading"] is False


def test_live_flag_is_refused_even_when_configured(monkeypatch):
    _keys(monkeypatch)
    broker = AlpacaPaperBroker()
    try:
        broker.submit_order({"live": True, "approved": True})
    except LiveTradingDisabled:
        return
    raise AssertionError("live order was accepted")


def test_local_approve_does_not_call_alpaca(session, monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    user = session.query(User).filter_by(email=DEMO_EMAIL).one()

    def boom(*_args, **_kwargs):
        raise AssertionError("Alpaca was contacted during a local paper approval")

    monkeypatch.setattr("services.broker_adapters.alpaca_paper.httpx.Client", boom)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, user.id)
    assert result.ok is True
    assert session.query(Order).count() == 1

"""Paper capabilities stay off for live venues. Stubs do not open a connection."""

from services.broker_adapters.base import LiveTradingDisabled
from services.broker_adapters.registry import NOT_CONNECTED, get_adapter, list_brokers


def test_registry_lists_live_venues_as_not_connected(session, monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    rows = {row["id"]: row for row in list_brokers()}
    assert "credentials" in rows["alpaca"]["message"].lower() or "api key" in rows["alpaca"]["message"].lower()
    assert rows["local"]["status"] == "connected"
    assert rows["local"]["live_trading"] is False
    for name in NOT_CONNECTED:
        assert rows[name]["status"] == "not_connected"
        assert rows[name]["live_trading"] is False
        adapter = get_adapter(name, session, 1)
        assert adapter.capabilities()["live_trading"] is False
        try:
            adapter.submit_order({"live": True})
        except LiveTradingDisabled:
            pass
        else:
            raise AssertionError(f"{name} accepted an order")


def test_paper_capabilities_are_not_live(session):
    from database.models import Account

    account = session.query(Account).one()
    paper = get_adapter("paper", session, account.id)
    caps = paper.capabilities()
    assert caps["broker"] == "local"
    assert caps["live_trading"] is False
    assert caps["status"] == "connected"
    assert caps["mode"] == "ready"
    assert paper.live_trading is False


def test_default_ttl_is_30_seconds_and_live_trading_is_hard_off(monkeypatch):
    monkeypatch.setenv("LIVE_TRADING", "true")
    monkeypatch.delenv("PROPOSAL_TTL_SECONDS", raising=False)
    monkeypatch.delenv("DEMO_PROPOSAL_TTL_SECONDS", raising=False)
    from apps.backend.app.config import get_settings

    settings = get_settings()
    assert settings.proposal_ttl_seconds == 30
    assert settings.demo_proposal_ttl_seconds == 120
    assert settings.live_trading_enabled is False

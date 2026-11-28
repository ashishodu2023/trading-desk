"""Stampfill edge cases + performance helpers (cache, any-symbol, missing broker, empty desk)."""

from __future__ import annotations

from services.broker_adapters.base import BrokerNotConnected
from services.broker_adapters.registry import get_adapter
from services.chart_bars import load_bars, synthesize_bars
from services.market_data.symbols import normalize_symbol, require_symbol
from services.market_data.ttl_cache import cache_clear, cache_get, cache_set, cached


def test_normalize_symbol_accepts_common_tickers():
    assert normalize_symbol("spy") == "SPY"
    assert normalize_symbol("brk.b") == "BRK.B"
    assert normalize_symbol("btc-usd") == "BTC-USD"
    assert normalize_symbol("!!!") is None
    assert normalize_symbol("") is None
    assert require_symbol(" aapl ") == "AAPL"


def test_bars_cache_avoids_second_factory_call(monkeypatch):
    cache_clear()
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        return {"symbol": "SPY", "source": "yahoo", "bars": [{"ts": "1"}], "live_quote": True}

    first = cached(("bars", "SPY"), 30.0, factory)
    second = cached(("bars", "SPY"), 30.0, factory)
    assert first is second
    assert calls["n"] == 1
    assert cache_get(("bars", "SPY"))["source"] == "yahoo"


def test_load_bars_any_symbol_and_invalid(client, monkeypatch):
    cache_clear()

    def fake_load(symbol: str):
        return {"symbol": symbol, "source": "yahoo", "bars": [{"ts": "x", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}], "live_quote": True}

    monkeypatch.setattr("services.chart_bars._load_bars_uncached", fake_load)
    ok = client.get("/api/bars", params={"symbol": "msft"})
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["symbol"] == "MSFT"
    assert body["source"] == "yahoo"
    # second call should hit TTL cache path through load_bars
    again = client.get("/api/bars", params={"symbol": "MSFT"})
    assert again.status_code == 200
    bad = client.get("/api/bars", params={"symbol": "$$"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "INVALID_SYMBOL"


def test_synthesize_bars_is_labeled_offline_sample():
    payload = synthesize_bars("QQQ")
    assert payload["symbol"] == "QQQ"
    assert payload["source"] == "paper_sample"
    assert payload["live_quote"] is False
    assert len(payload["bars"]) > 0


def test_missing_broker_adapter_is_unavailable(session):
    adapter = get_adapter("", session, 1)
    caps = adapter.capabilities()
    assert caps["connected"] is False
    assert caps["status"] == "not_connected"
    assert caps["live_trading"] is False
    try:
        adapter.balances()
    except BrokerNotConnected:
        pass
    else:
        raise AssertionError("missing broker returned balances")
    unknown = get_adapter("ghost-broker", session, 1)
    assert unknown.capabilities()["broker"] == "ghost-broker"


def test_empty_markets_and_dashboard_shapes(client, monkeypatch):
    # Dashboard still returns a coherent empty-position book.
    dash = client.get("/api/dashboard")
    assert dash.status_code == 200, dash.text
    payload = dash.json()
    assert payload["broker"]["status"] in {"connected", "ready"}
    assert payload["live_trading"] is False
    assert isinstance(payload["positions"], list)
    assert isinstance(payload["registry"], list)
    assert payload["pending_approvals"] >= 0

    markets = client.get("/api/markets")
    assert markets.status_code == 200, markets.text
    assert "markets" in markets.json()

    # Force an empty markets list without crashing the route.
    monkeypatch.setattr(
        "apps.backend.app.platform_api.refresh_feed",
        lambda _session: {"disclaimer": "empty", "source": "yahoo", "session": "regular", "session_label": "RTH"},
    )
    from database.models import Instrument

    monkeypatch.setattr(
        "apps.backend.app.platform_api.Instrument",
        Instrument,
    )
    # Zero instruments by filtering CATALOG away.
    monkeypatch.setattr("apps.backend.app.platform_api.CATALOG", {})
    empty = client.get("/api/markets")
    assert empty.status_code == 200
    assert empty.json()["markets"] == []


def test_product_is_stampfill(client):
    brokers = client.get("/api/brokers")
    assert brokers.status_code == 200, brokers.text
    assert brokers.json().get("product") == "Stampfill"
    chart = client.get("/api/chart-desk")
    assert chart.status_code == 200
    assert chart.json()["product"] == "Stampfill"


def test_cache_set_expires(monkeypatch):
    cache_clear()
    cache_set("k", {"ok": True}, ttl_seconds=0.0)
    assert cache_get("k") is None

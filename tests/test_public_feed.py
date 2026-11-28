"""Public quote/bars helpers — Yahoo/Alpaca preferred, paper fallback only on failure."""

from __future__ import annotations

from decimal import Decimal

from services.chart_bars import load_bars
from services.market_data.public_feed import fetch_latest_quotes, yahoo_latest_quotes
from services.market_data.ttl_cache import cache_clear


def test_yahoo_latest_quotes_returns_spy():
    rows = yahoo_latest_quotes(["SPY"])
    assert "SPY" in rows
    assert rows["SPY"]["last"] > 0
    assert rows["SPY"]["source"] == "yahoo"


def test_fetch_latest_quotes_labels_source():
    cache_clear()
    rows, source = fetch_latest_quotes(["AAPL", "MSFT"])
    assert source in {"yahoo", "alpaca"}
    assert "AAPL" in rows
    assert rows["AAPL"]["bid"] > 0
    assert rows["AAPL"]["ask"] > 0
    assert isinstance(rows["AAPL"]["last"], Decimal)


def test_load_bars_prefers_public_source():
    cache_clear()
    payload = load_bars("SPY")
    assert payload["source"] in {"yahoo", "alpaca", "paper_sample"}
    assert len(payload["bars"]) > 0
    if payload["source"] == "paper_sample":
        assert payload.get("fallback_reason")
        assert payload.get("live_quote") is False

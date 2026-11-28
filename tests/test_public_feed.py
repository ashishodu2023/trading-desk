"""Public quote/bars helpers — Yahoo → Alpaca → Stooq, labeled source."""

from __future__ import annotations

from decimal import Decimal

from services.chart_bars import load_bars
from services.market_data.public_feed import fetch_latest_quotes, yahoo_latest_quotes


def test_yahoo_latest_quotes_returns_spy():
    rows = yahoo_latest_quotes(["SPY"])
    assert "SPY" in rows
    assert rows["SPY"]["last"] > 0
    assert rows["SPY"]["source"] == "yahoo"


def test_fetch_latest_quotes_labels_source():
    rows, source = fetch_latest_quotes(["AAPL", "MSFT"])
    assert source in {"yahoo", "alpaca", "stooq"}
    assert "AAPL" in rows
    assert rows["AAPL"]["bid"] > 0
    assert rows["AAPL"]["ask"] > 0
    assert isinstance(rows["AAPL"]["last"], Decimal)
    assert rows["AAPL"]["source"] in {"yahoo", "alpaca", "stooq"}


def test_load_bars_prefers_public_source():
    payload = load_bars("SPY")
    assert payload["source"] in {"yahoo", "alpaca", "stooq", "unavailable"}
    if payload["source"] == "unavailable":
        assert payload.get("fallback_reason")
        assert payload["bars"] == []
    else:
        assert len(payload["bars"]) > 0

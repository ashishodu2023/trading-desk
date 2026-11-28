"""Smoke tests for offline demo CLI path."""

from __future__ import annotations

from decimal import Decimal

from bot.config import load_strategy
from bot.paper import demo_session
from bot.robinhood import live_orders_allowed


def test_demo_session_papers_without_live():
    config = load_strategy()
    result = demo_session(Decimal("10000"), config)
    assert result["source"] == "offline_demo"
    assert result["mode"] == "paper"
    assert result["results"]
    assert result["results"][0]["status"] in {"paper_entry", "blocked", "no_signal"}
    assert not live_orders_allowed(config, None)

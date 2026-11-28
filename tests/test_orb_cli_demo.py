"""Smoke tests for offline demo CLI path."""

from __future__ import annotations

from decimal import Decimal

from bot.config import load_strategy
from bot.paper import demo_session
from bot.robinhood import live_orders_allowed


def test_demo_session_papers_without_live(tmp_path, monkeypatch):
    # Isolate the desk DB so CLI propose does not touch a shared file.
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cli-demo.db'}")
    monkeypatch.setenv("TESTING", "1")
    from database.session import configure

    configure(f"sqlite:///{tmp_path / 'cli-demo.db'}")
    config = load_strategy()
    result = demo_session(Decimal("10000"), config, propose=True)
    assert result["source"] == "offline_demo"
    assert result["mode"] == "paper"
    assert result["product"] == "Stampfill"
    assert result["live_trading"] is False
    assert result["results"]
    assert result["results"][0]["status"] in {
        "proposed",
        "paper_preview",
        "blocked",
        "no_signal",
    }
    assert not live_orders_allowed(config, None)


def test_demo_session_preview_without_propose():
    config = load_strategy()
    result = demo_session(Decimal("10000"), config, propose=False)
    assert result["results"][0]["status"] in {"signal_ready", "blocked", "no_signal"}
    assert not live_orders_allowed(config, None)

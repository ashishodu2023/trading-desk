"""Risk gate tests for Stampfill ORB."""

from __future__ import annotations

from decimal import Decimal

from bot.config import load_strategy
from bot.risk import PortfolioState, evaluate_entry, flatten_due, size_position
from bot.robinhood import live_orders_allowed


def test_sizes_by_risk_and_position_cap():
    config = load_strategy()
    equity = Decimal("10000")
    entry = Decimal("100")
    stop = Decimal("99")  # $1 risk per share
    shares, notional, risk_dollars = size_position(equity, entry, stop, config)
    # 0.5% of 10k = $50 risk → 50 shares; 15% cap = $1500 → 15 shares
    assert shares == 15
    assert notional == Decimal("1500.00")
    assert risk_dollars == Decimal("50.00")


def test_blocks_when_max_names_reached():
    config = load_strategy()
    state = PortfolioState(
        equity=Decimal("10000"),
        open_names=["SPY", "QQQ"],
        new_entries_today=0,
    )
    decision = evaluate_entry("AAPL", Decimal("100"), Decimal("99"), state, config)
    assert not decision.ok
    assert "max open names" in decision.reason


def test_blocks_when_max_entries_reached():
    config = load_strategy()
    state = PortfolioState(
        equity=Decimal("10000"),
        open_names=[],
        new_entries_today=2,
    )
    decision = evaluate_entry("AAPL", Decimal("100"), Decimal("99"), state, config)
    assert not decision.ok
    assert "max new entries" in decision.reason


def test_daily_loss_stop():
    config = load_strategy()
    state = PortfolioState(
        equity=Decimal("10000"),
        realized_pnl_today=Decimal("-160"),  # -1.6% < -1.5%
    )
    decision = evaluate_entry("AAPL", Decimal("100"), Decimal("99"), state, config)
    assert not decision.ok
    assert "daily loss stop" in decision.reason


def test_pdt_cap_without_exempt():
    config = load_strategy()
    state = PortfolioState(
        equity=Decimal("10000"),
        round_trips_5d=3,
    )
    decision = evaluate_entry("AAPL", Decimal("100"), Decimal("99"), state, config)
    assert not decision.ok
    assert "PDT" in decision.reason


def test_pdt_exempt_allows_entry():
    config = load_strategy()
    config = {**config, "pdt": {**config["pdt"], "exempt": True}}
    state = PortfolioState(
        equity=Decimal("10000"),
        round_trips_5d=5,
    )
    decision = evaluate_entry("AAPL", Decimal("100"), Decimal("99.5"), state, config)
    assert decision.ok
    assert decision.shares > 0


def test_flatten_due_at_1545():
    config = load_strategy()
    assert not flatten_due("15:44", config)
    assert flatten_due("15:45", config)
    assert flatten_due("15:50", config)


def test_live_orders_hard_off_by_default():
    config = load_strategy()
    assert config["mode"] == "paper"
    assert not live_orders_allowed(config, "please place live orders")
    live = {**config, "mode": "live"}
    assert not live_orders_allowed(live, "go ahead")
    assert live_orders_allowed(live, "please place live orders now")

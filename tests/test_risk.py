"""Deterministic risk rejects. The engine does not place orders."""

from decimal import Decimal

from services.risk_engine.engine import AccountSnapshot, ProfileView, RiskIntent, evaluate
from services.util import D


def _profile() -> ProfileView:
    return ProfileView(
        new_position_risk_pct=D("0.0025"),
        daily_loss_limit_pct=D("0.01"),
        max_order_notional_pct=D("0.10"),
        allow_short=False,
        allow_leverage=False,
    )


def _snapshot(**overrides) -> AccountSnapshot:
    base = dict(
        equity=D("100000"),
        cash=D("100000"),
        sod_equity=D("100000"),
        position_qty=D("0"),
        today_pnl=D("0"),
        feed="reference",
        session="regular",
    )
    base.update(overrides)
    return AccountSnapshot(**base)


def _codes(decision) -> set[str]:
    return {reason["code"] for reason in decision.reasons if reason["severity"] == "reject"}


def test_pass_when_order_fits_the_budget():
    decision = evaluate(
        RiskIntent("BUY", D("10"), D("100"), D("99"), D("102")),
        _snapshot(),
        _profile(),
    )
    assert decision.outcome == "PASS"
    assert _codes(decision) == set()


def test_rejects_oversized_notional():
    decision = evaluate(
        RiskIntent("BUY", D("200"), D("100"), D("99.90"), D("100.20")),
        _snapshot(),
        _profile(),
    )
    assert decision.outcome == "REJECT"
    assert "OVERSIZED_NOTIONAL" in _codes(decision)


def test_rejects_daily_loss_breach():
    decision = evaluate(
        RiskIntent("BUY", D("10"), D("100"), D("99"), D("102")),
        _snapshot(today_pnl=D("-1500")),
        _profile(),
    )
    assert decision.outcome == "REJECT"
    assert "DAILY_LOSS_LIMIT" in _codes(decision)


def test_rejects_short_sale():
    decision = evaluate(
        RiskIntent("SELL", D("5"), D("100"), D("101"), D("98")),
        _snapshot(position_qty=D("0")),
        _profile(),
    )
    assert decision.outcome == "REJECT"
    assert "SHORT_SALE" in _codes(decision)


def test_demo_feed_is_a_warning_not_a_reject():
    decision = evaluate(
        RiskIntent("BUY", D("10"), D("100"), D("99"), D("102")),
        _snapshot(feed="demo_delayed", session="closed"),
        _profile(),
    )
    assert decision.outcome == "PASS_WITH_WARNING"
    codes = {reason["code"] for reason in decision.reasons}
    assert "DEMO_DELAYED_FEED" in codes
    assert "MARKET_CLOSED" in codes


def test_closing_long_is_not_a_short():
    decision = evaluate(
        RiskIntent("SELL", D("5"), D("100"), D("101"), D("98")),
        _snapshot(position_qty=D("5"), feed="reference", session="regular"),
        _profile(),
    )
    assert "SHORT_SALE" not in _codes(decision)
    assert decision.outcome == "PASS"

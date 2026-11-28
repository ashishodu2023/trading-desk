"""EMA(9)/EMA(21) trend. Versioned config lives on strategy_versions."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_DOWN

from sqlalchemy.orm import Session

from database.models import (
    Account,
    Instrument,
    RiskProfile,
    Signal,
    Strategy,
    StrategyVersion,
)
from services.market_data.feed import latest_bars, latest_quote
from services.util import D, q_money, q_qty, utcnow


def ema(values: list[Decimal], period: int) -> Decimal:
    if len(values) < period:
        raise ValueError(f"need at least {period} values for EMA")
    k = Decimal(2) / Decimal(period + 1)
    value = values[0]
    for price in values[1:]:
        value = price * k + value * (Decimal(1) - k)
    return value


def _active_version(session: Session) -> tuple[Strategy, StrategyVersion]:
    strategy = session.query(Strategy).filter_by(key="ema_trend", enabled=True).one()
    version = (
        session.query(StrategyVersion)
        .filter_by(strategy_id=strategy.id, is_active=True)
        .order_by(StrategyVersion.version.desc())
        .one()
    )
    return strategy, version


def _profile_view_numbers(profile: RiskProfile) -> tuple[Decimal, Decimal]:
    return D(profile.new_position_risk_pct), D(profile.max_order_notional_pct)


def size_quantity(
    *,
    equity: Decimal,
    cash: Decimal,
    entry: Decimal,
    stop: Decimal,
    risk_pct: Decimal,
    notional_pct: Decimal,
    allow_leverage: bool,
    risk_budget_fraction: Decimal,
    notional_budget_fraction: Decimal,
    multiplier: Decimal = Decimal("1"),
    integral: bool = True,
) -> Decimal:
    per_share = entry - stop
    if per_share <= 0 or entry <= 0 or equity <= 0:
        return Decimal("0")
    unit_risk = per_share * multiplier
    unit_notional = entry * multiplier
    if unit_risk <= 0 or unit_notional <= 0:
        return Decimal("0")
    by_risk = (equity * risk_pct * risk_budget_fraction) / unit_risk
    by_notional = (equity * notional_pct * notional_budget_fraction) / unit_notional
    by_cash = cash / unit_notional
    if integral:
        by_risk = by_risk.to_integral_value(ROUND_DOWN)
        by_notional = by_notional.to_integral_value(ROUND_DOWN)
        by_cash = by_cash.to_integral_value(ROUND_DOWN)
    qty = min(by_risk, by_notional, by_cash if not allow_leverage else by_notional)
    if integral and qty < 1:
        return Decimal("0")
    if not integral and qty <= 0:
        return Decimal("0")
    return q_qty(qty)


def generate_signal(session: Session, account: Account, profile: RiskProfile, equity: Decimal) -> Signal | None:
    _strategy, version = _active_version(session)
    config = json.loads(version.config_json)
    fast_n = int(config["fast_period"])
    slow_n = int(config["slow_period"])
    stop_pct = D(config["stop_pct"])
    reward_r = D(config["reward_r"])
    risk_fraction = D(config["risk_budget_fraction"])
    notional_fraction = D(config["notional_budget_fraction"])
    symbols = list(config["symbols"])
    risk_pct, notional_pct = _profile_view_numbers(profile)
    equity = D(equity)

    for symbol in symbols:
        instrument = session.query(Instrument).filter_by(symbol=symbol).one_or_none()
        if instrument is None:
            continue
        bars = latest_bars(session, instrument.id)
        closes = [D(bar.close) for bar in bars]
        if len(closes) < slow_n:
            continue
        fast = ema(closes, fast_n)
        slow = ema(closes, slow_n)
        last = closes[-1]
        if fast <= slow or last < fast:
            continue
        quote = latest_quote(session, instrument.id)
        if quote is None:
            continue
        entry = q_money(quote.ask)
        stop = q_money(entry * (Decimal(1) - stop_pct))
        if entry - stop < Decimal("0.01"):
            stop = q_money(entry - Decimal("0.01"))
        target = q_money(entry + (entry - stop) * reward_r)
        quantity = size_quantity(
            equity=equity,
            cash=D(account.cash),
            entry=entry,
            stop=stop,
            risk_pct=risk_pct,
            notional_pct=notional_pct,
            allow_leverage=bool(profile.allow_leverage),
            risk_budget_fraction=risk_fraction,
            notional_budget_fraction=notional_fraction,
        )
        if quantity <= 0:
            continue
        rationale = (
            f"EMA({fast_n}) {q_money(fast)} is above EMA({slow_n}) {q_money(slow)} "
            f"and the last price {last} is at or above the fast average. "
            f"Suggested buy {quantity} @ {entry}, stop {stop}, target {target}. "
            "Signal only — no order has been placed."
        )
        signal = Signal(
            strategy_version_id=version.id,
            instrument_id=instrument.id,
            account_id=account.id,
            side="BUY",
            entry_price=entry,
            stop_price=stop,
            target_price=target,
            quantity=quantity,
            timeframe=config["bar_timeframe"],
            rationale=rationale,
            indicators={
                "fast_period": fast_n,
                "slow_period": slow_n,
                "fast_ema": format(q_money(fast), "f"),
                "slow_ema": format(q_money(slow), "f"),
                "last": format(last, "f"),
                "version": version.version,
                "strategy_key": "ema_trend",
            },
            status="generated",
            created_at=utcnow(),
        )
        session.add(signal)
        session.flush()
        return signal
    return None

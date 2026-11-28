"""Turn a library idea into a stored signal. This module does not import order dispatch."""

from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Account, Instrument, Prediction, RiskProfile, Signal, Strategy, StrategyVersion
from services.indicators.library import Bar
from services.market_data.catalog import CATALOG
from services.market_data.feed import latest_bars, latest_quote
from services.ml.baseline import predict
from services.research.rationale import build_research
from services.strategies.ema_trend import size_quantity
from services.strategies.library import evaluate_strategy
from services.util import D, q_money, q_qty, utcnow


def _bars(session: Session, symbol: str) -> list[Bar]:
    instrument = session.query(Instrument).filter_by(symbol=symbol).one()
    return [
        Bar(open=D(row.open), high=D(row.high), low=D(row.low), close=D(row.close), volume=D(row.volume))
        for row in latest_bars(session, instrument.id)
    ]


def _production_model_id(session: Session) -> int | None:
    from database.models import ModelVersion

    row = (
        session.query(ModelVersion)
        .filter_by(is_production=True)
        .order_by(ModelVersion.id.asc())
        .first()
    )
    return None if row is None else row.id


def generate_library_signal(
    session: Session,
    account: Account,
    profile: RiskProfile,
    equity: Decimal,
    strategy_key: str,
    symbol: str | None = None,
) -> Signal | None:
    strategy = session.query(Strategy).filter_by(key=strategy_key, enabled=True).one_or_none()
    if strategy is None:
        return None
    version = (
        session.query(StrategyVersion)
        .filter_by(strategy_id=strategy.id, is_active=True)
        .order_by(StrategyVersion.version.desc())
        .first()
    )
    if version is None:
        return None
    config = json.loads(version.config_json)
    chosen = symbol or config.get("primary") or (config.get("symbols") or [None])[0]
    if not chosen:
        return None
    instrument = session.query(Instrument).filter_by(symbol=chosen).one_or_none()
    if instrument is None:
        return None
    primary = _bars(session, chosen)
    benchmark = _bars(session, config["benchmark"]) if config.get("benchmark") else None
    other = _bars(session, config["partner"]) if config.get("partner") else None
    idea = evaluate_strategy(strategy_key, primary, config, benchmark, other)
    if idea is None:
        return None
    quote = latest_quote(session, instrument.id)
    if quote is None:
        return None
    spec = CATALOG.get(chosen)
    multiplier = D(spec.multiplier) if spec is not None else D(getattr(instrument, "multiplier", None) or 1)
    fractional = bool(spec.fractional) if spec is not None else instrument.asset_class == "crypto"
    entry = q_money(quote.ask if idea.side == "BUY" else quote.bid)
    stop_distance = idea.stop_distance
    stop = q_money(entry - stop_distance if idea.side == "BUY" else entry + stop_distance)
    reward_r = D(config.get("reward_r", "2"))
    target = q_money(entry + stop_distance * reward_r if idea.side == "BUY" else entry - stop_distance * reward_r)
    quantity = size_quantity(
        equity=D(equity),
        cash=D(account.cash),
        entry=entry,
        stop=stop if idea.side == "BUY" else entry + stop_distance,
        risk_pct=D(profile.new_position_risk_pct),
        notional_pct=D(profile.max_order_notional_pct),
        allow_leverage=bool(profile.allow_leverage),
        risk_budget_fraction=D(config.get("risk_budget_fraction", "0.80")),
        notional_budget_fraction=D(config.get("notional_budget_fraction", "0.90")),
        multiplier=multiplier,
        integral=not fractional,
    )
    if quantity <= 0:
        return None
    prediction = predict(primary)
    research = build_research(strategy_key, idea.rationale, idea.evidence, prediction)
    signal = Signal(
        strategy_version_id=version.id,
        instrument_id=instrument.id,
        account_id=account.id,
        side=idea.side,
        entry_price=entry,
        stop_price=stop,
        target_price=target,
        quantity=q_qty(quantity),
        timeframe=config.get("bar_timeframe", "1m"),
        rationale=idea.rationale + " Signal only — no order has been placed.",
        indicators={**idea.indicators, "prediction": prediction},
        research=research,
        status="generated",
        created_at=utcnow(),
    )
    session.add(signal)
    session.flush()
    model_id = _production_model_id(session)
    if model_id is not None:
        session.add(
            Prediction(
                model_version_id=model_id,
                signal_id=signal.id,
                instrument_id=instrument.id,
                direction=prediction["direction"],
                probability=D(prediction["probability"]),
                uncertainty=D(prediction["uncertainty"]),
                features=prediction["features"],
                created_at=utcnow(),
            )
        )
        session.flush()
    return signal

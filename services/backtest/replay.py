"""Walk-forward replay. Decisions at bar i use only bars before i, then fill on bar i."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import BacktestRun, Instrument, ModelVersion, Order
from services.indicators.library import Bar, snapshot
from services.ml.baseline import MODEL_NAME, predict
from services.strategies.library import evaluate_strategy
from services.util import D, jsonable, q_money, utcnow
from services.market_data.feed import latest_bars, refresh_feed


def _views(rows) -> list[Bar]:
    return [
        Bar(
            open=D(row.open),
            high=D(row.high),
            low=D(row.low),
            close=D(row.close),
            volume=D(row.volume),
        )
        for row in rows
    ]


def walk_forward(bars: list[Bar], strategy_key: str, config: dict) -> dict:
    if len(bars) < 40:
        return {"trades": [], "hypothetical_pnl": "0", "indicator_check": snapshot(bars)}
    split = max(30, int(len(bars) * 0.6))
    train = bars[:split]
    # Fit a research-only note on the train window. The caller must not mark it production.
    train_prediction = predict(train)
    trades = []
    position = None
    for index in range(split, len(bars)):
        window = bars[:index]
        idea = evaluate_strategy(strategy_key, window, config)
        price = bars[index].close
        if position is None and idea is not None and idea.side == "BUY":
            position = {"entry": price, "entry_index": index}
        elif position is not None and index - position["entry_index"] >= 8:
            pnl = q_money(price - position["entry"])
            trades.append(
                {
                    "entry": format(position["entry"], "f"),
                    "exit": format(price, "f"),
                    "pnl_per_unit": format(pnl, "f"),
                    "entry_index": position["entry_index"],
                    "exit_index": index,
                }
            )
            position = None
    if position is not None:
        price = bars[-1].close
        pnl = q_money(price - position["entry"])
        trades.append(
            {
                "entry": format(position["entry"], "f"),
                "exit": format(price, "f"),
                "pnl_per_unit": format(pnl, "f"),
                "entry_index": position["entry_index"],
                "exit_index": len(bars) - 1,
                "open": True,
            }
        )
    total = sum((D(trade["pnl_per_unit"]) for trade in trades), Decimal("0"))
    return {
        "trades": trades,
        "hypothetical_pnl_per_unit": format(q_money(total), "f"),
        "train_bars": split,
        "test_bars": len(bars) - split,
        "train_prediction": train_prediction,
        "indicator_check": snapshot(bars),
        "orders_created": 0,
    }


def run_backtest(session: Session, strategy_key: str, symbol: str, config: dict) -> BacktestRun:
    refresh_feed(session)
    instrument = session.query(Instrument).filter_by(symbol=symbol).one()
    bars = _views(latest_bars(session, instrument.id))
    result = walk_forward(bars, strategy_key, config)
    research = ModelVersion(
        name=MODEL_NAME,
        version=result["train_prediction"]["version"],
        status="research",
        is_production=False,
        notes="Walk-forward fit on the train window only. Not promoted.",
        created_at=utcnow(),
    )
    session.add(research)
    session.flush()
    orders_before = session.query(Order).count()
    run = BacktestRun(
        strategy_key=strategy_key,
        symbol=symbol,
        model_version_id=research.id,
        train_bars=result["train_bars"],
        test_bars=result["test_bars"],
        hypothetical_pnl=q_money(result["hypothetical_pnl_per_unit"]),
        trades=result["trades"],
        orders_created=0,
        created_at=utcnow(),
    )
    session.add(run)
    session.flush()
    if session.query(Order).count() != orders_before:
        raise RuntimeError("Backtest must not create orders.")
    run.trades = jsonable(result["trades"])
    return run

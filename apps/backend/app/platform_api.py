"""Markets, strategies, risk controls, backtests, audit, and broker registry."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from apps.backend.app.api import get_db
from database.models import (
    AuditEvent,
    BacktestRun,
    Instrument,
    MarketQuote,
    ModelVersion,
    Order,
    Prediction,
    Strategy,
    StrategyVersion,
)
from services.backtest.replay import run_backtest
from services.broker_adapters.alpaca_paper import alpaca_summary
from services.broker_adapters.alpaca_route import send_approved_to_alpaca_paper
from services.broker_adapters.credentials import (
    BROKER_FIELDS,
    apply_alpaca_env,
    clear_credentials,
    save_credentials,
    test_connectivity,
)
from services.broker_adapters.registry import list_brokers
from services.orb_bridge.propose import CHART_DESK_URL, chart_url, run_orb_demo_to_proposal
from services.indicators.library import Bar, snapshot
from services.market_data.catalog import CATALOG
from services.market_data.feed import latest_bars, refresh_feed
from services.market_data.session_clock import session_for
from services.risk_engine.controls import get_control, set_kill_switch, set_paused
from services.strategies.catalog import STRATEGY_LIBRARY
from services.util import D, as_utc, money_str, utcnow
from services.workflow.machine import run_cycle

router = APIRouter()


def _account(session: Session):
    from database.models import Account

    return session.query(Account).order_by(Account.id.asc()).one()


@router.get("/markets")
def markets(session: Session = Depends(get_db)) -> dict:
    feed = refresh_feed(session)
    rows = []
    for instrument in session.query(Instrument).order_by(Instrument.asset_class, Instrument.symbol).all():
        if instrument.symbol not in CATALOG:
            continue
        spec = CATALOG.get(instrument.symbol)
        quote = (
            session.query(MarketQuote)
            .filter_by(instrument_id=instrument.id)
            .order_by(MarketQuote.id.desc())
            .first()
        )
        rows.append(
            {
                "symbol": instrument.symbol,
                "name": instrument.name,
                "asset_class": instrument.asset_class,
                "exchange": instrument.exchange,
                "currency": instrument.currency,
                "multiplier": money_str(instrument.multiplier or 1),
                "session_calendar": instrument.session_calendar,
                "session": None if quote is None else quote.session,
                "expected_session": None
                if spec is None
                else session_for(spec.session_calendar, utcnow()),
                "bid": None if quote is None else money_str(quote.bid),
                "ask": None if quote is None else money_str(quote.ask),
                "last": None if quote is None else money_str(quote.last),
                "source": None if quote is None else quote.source,
                "demo": False if quote is None else quote.source in {"demo_delayed", "paper_sample", "offline_demo"},
            }
        )
    return {
        "markets": rows,
        "feed": feed["disclaimer"],
        "source": feed.get("source"),
        "live_trading": False,
    }


@router.get("/strategies")
def strategies(session: Session = Depends(get_db)) -> dict:
    payload = []
    for strategy in session.query(Strategy).order_by(Strategy.name).all():
        version = (
            session.query(StrategyVersion)
            .filter_by(strategy_id=strategy.id, is_active=True)
            .order_by(StrategyVersion.version.desc())
            .first()
        )
        config = json.loads(version.config_json) if version else {}
        payload.append(
            {
                "key": strategy.key,
                "name": strategy.name,
                "description": strategy.description,
                "enabled": strategy.enabled,
                "version": None if version is None else version.version,
                "config": config,
                "places_order": False,
            }
        )
    return {"strategies": payload, "library_size": len(STRATEGY_LIBRARY)}


@router.get("/indicators")
def indicators(symbol: str, session: Session = Depends(get_db)) -> dict:
    refresh_feed(session)
    instrument = session.query(Instrument).filter_by(symbol=symbol).one_or_none()
    if instrument is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Unknown symbol."})
    bars = [
        Bar(open=D(row.open), high=D(row.high), low=D(row.low), close=D(row.close), volume=D(row.volume))
        for row in latest_bars(session, instrument.id)
    ]
    return {"symbol": symbol, "indicators": snapshot(bars), "source": "demo_delayed", "shared_with_backtest": True}


@router.get("/risk")
def risk_state(session: Session = Depends(get_db)) -> dict:
    account = _account(session)
    control = get_control(session, account.id)
    from apps.backend.app.api import _account_brief

    return {
        "account": _account_brief(session),
        "paused": control.paused,
        "kill_switch": control.kill_switch,
        "halt_new_entries": bool(control.kill_switch or control.paused or control.halt_new_entries),
        "note": control.note,
        "liquidation": "disabled",
        "buying_power": "paper_account_only",
    }


@router.post("/risk/pause")
def pause(session: Session = Depends(get_db)) -> dict:
    control = set_paused(session, _account(session), True)
    return {"paused": control.paused, "kill_switch": control.kill_switch, "note": control.note, "orders_created": 0}


@router.post("/risk/resume")
def resume(session: Session = Depends(get_db)) -> dict:
    control = set_paused(session, _account(session), False)
    return {"paused": control.paused, "kill_switch": control.kill_switch, "note": control.note}


@router.post("/risk/kill")
def kill(session: Session = Depends(get_db)) -> dict:
    before = session.query(Order).count()
    control = set_kill_switch(session, _account(session), True)
    return {
        "kill_switch": control.kill_switch,
        "halt_new_entries": True,
        "note": control.note,
        "orders_created": session.query(Order).count() - before,
        "liquidated": False,
    }


@router.post("/risk/clear-kill")
def clear_kill(session: Session = Depends(get_db)) -> dict:
    control = set_kill_switch(session, _account(session), False)
    return {"kill_switch": control.kill_switch, "note": control.note, "liquidated": False}


@router.get("/audit")
def audit(session: Session = Depends(get_db)) -> dict:
    rows = session.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(80).all()
    return {
        "events": [
            {
                "id": row.id,
                "actor": row.actor,
                "action": row.action,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "payload": row.payload,
                "created_at": as_utc(row.created_at).isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/predictions")
def predictions(session: Session = Depends(get_db)) -> dict:
    rows = session.query(Prediction).order_by(Prediction.id.desc()).limit(40).all()
    instruments = {row.id: row.symbol for row in session.query(Instrument).all()}
    return {
        "predictions": [
            {
                "id": row.id,
                "symbol": instruments.get(row.instrument_id),
                "direction": row.direction,
                "probability": format(row.probability, "f"),
                "uncertainty": format(row.uncertainty, "f"),
                "features": row.features,
                "signal_id": row.signal_id,
                "created_at": as_utc(row.created_at).isoformat(),
            }
            for row in rows
        ]
    }


@router.post("/backtests")
def create_backtest(strategy_key: str, symbol: str, session: Session = Depends(get_db)) -> dict:
    strategy = session.query(Strategy).filter_by(key=strategy_key).one_or_none()
    if strategy is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Unknown strategy."})
    version = (
        session.query(StrategyVersion)
        .filter_by(strategy_id=strategy.id, is_active=True)
        .order_by(StrategyVersion.version.desc())
        .first()
    )
    config = json.loads(version.config_json) if version else {}
    before = session.query(Order).count()
    production_before = session.query(ModelVersion).filter_by(is_production=True).count()
    run = run_backtest(session, strategy_key, symbol, config)
    return {
        "id": run.id,
        "strategy_key": run.strategy_key,
        "symbol": run.symbol,
        "hypothetical_pnl_per_unit": money_str(run.hypothetical_pnl),
        "train_bars": run.train_bars,
        "test_bars": run.test_bars,
        "trades": run.trades,
        "orders_created": session.query(Order).count() - before,
        "production_models": session.query(ModelVersion).filter_by(is_production=True).count(),
        "production_models_before": production_before,
        "live_trading": False,
    }


@router.get("/backtests")
def list_backtests(session: Session = Depends(get_db)) -> dict:
    rows = session.query(BacktestRun).order_by(BacktestRun.id.desc()).limit(20).all()
    return {
        "backtests": [
            {
                "id": row.id,
                "strategy_key": row.strategy_key,
                "symbol": row.symbol,
                "hypothetical_pnl_per_unit": money_str(row.hypothetical_pnl),
                "trades": len(row.trades or []),
                "orders_created": row.orders_created,
                "created_at": as_utc(row.created_at).isoformat(),
            }
            for row in rows
        ]
    }


class AlpacaPaperOrderIn(BaseModel):
    proposal_id: int
    proposal_hash: str = Field(min_length=64, max_length=64)


class BrokerCredentialsIn(BaseModel):
    api_key: str = ""
    api_secret: str = ""
    base_url: str = ""
    host: str = ""
    refresh_token: str = ""
    account_id: str = ""
    passphrase: str = ""
    live_phrase_message: str | None = None


@router.get("/brokers")
def brokers() -> dict:
    apply_alpaca_env()
    summary = alpaca_summary()
    rows = list_brokers()
    for row in rows:
        if row["id"] == "alpaca":
            row["status"] = summary["status"]
            row["connected"] = summary["connected"]
            row["live_trading"] = False
            row["credentials"] = summary["credentials"]
            row["message"] = summary["message"]
            row["mode"] = "ready"
            row["fields"] = BROKER_FIELDS.get("alpaca", [])
        elif row["id"] in BROKER_FIELDS:
            row["fields"] = BROKER_FIELDS[row["id"]]
    return {
        "brokers": rows,
        "live_trading": False,
        "credentials": bool(summary.get("credentials")),
        "alpaca": summary,
        "alpaca_paper": summary,
        "chart_desk_url": CHART_DESK_URL,
        "product": "Stampfill",
    }


@router.post("/brokers/{broker_id}/credentials")
def broker_credentials(broker_id: str, body: BrokerCredentialsIn) -> dict:
    payload = body.model_dump()
    result = save_credentials(broker_id, payload)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result)
    # Save & connect: immediately probe so the Brokers page can refresh status.
    if broker_id.strip().lower() == "alpaca" and result.get("credentials"):
        probe = test_connectivity("alpaca")
        result = {
            **result,
            "status": probe.get("status") or result.get("status"),
            "connected": bool(probe.get("connected") or probe.get("ok")),
            "message": probe.get("message") or result.get("message"),
            "account": probe.get("account"),
            "positions": probe.get("positions") or [],
            "quotes": probe.get("quotes") or [],
        }
    return result


@router.delete("/brokers/{broker_id}/credentials")
def broker_credentials_clear(broker_id: str) -> dict:
    return clear_credentials(broker_id)


@router.post("/brokers/{broker_id}/test")
def broker_test(broker_id: str, body: BrokerCredentialsIn | None = None) -> dict:
    message = None if body is None else body.live_phrase_message
    result = test_connectivity(broker_id, live_phrase_message=message)
    if broker_id.strip().lower() == "robinhood":
        # Never enable autonomous live trading from this endpoint.
        result["live_trading"] = False
        result["live_orders_allowed_now"] = False
    return result


@router.post("/brokers/alpaca/paper-order")
def alpaca_paper_order(body: AlpacaPaperOrderIn, session: Session = Depends(get_db)) -> dict:
    apply_alpaca_env()
    result = send_approved_to_alpaca_paper(session, body.proposal_id, body.proposal_hash)
    if not result["ok"]:
        raise HTTPException(status_code=409, detail=result)
    return result


@router.post("/orb/demo-propose")
def orb_demo_propose(session: Session = Depends(get_db)) -> dict:
    """Run the offline Stampfill ORB demo and mint a hashed approval-desk proposal."""
    payload = run_orb_demo_to_proposal(session)
    proposal = payload.get("proposal") or {}
    from apps.backend.app.api import _proposal_payload, _symbol_map
    from database.models import TradeProposal

    row = None
    if proposal.get("proposal_id"):
        row = session.get(TradeProposal, proposal["proposal_id"])
    return {
        **payload,
        "proposal_row": None if row is None else _proposal_payload(session, row, _symbol_map(session)),
        "chart_url": proposal.get("chart_url") or chart_url("SPY"),
        "product": "Stampfill",
        "live_trading": False,
    }


@router.get("/chart-desk")
def chart_desk_info(symbol: str = "SPY") -> dict:
    return {
        "product": "Stampfill",
        "chart_desk_url": CHART_DESK_URL,
        "symbol_url": chart_url(symbol),
        "react_desk_url": "http://127.0.0.1:5173",
        "embedded_chart": True,
        "live_trading": False,
    }



@router.get("/bars")
def chart_bars(symbol: str = "") -> dict:
    """5m RTH bars for any US ticker (Yahoo → Alpaca → Stooq; labeled source)."""
    from services.chart_bars import load_bars
    from services.market_data.symbols import normalize_symbol

    raw = (symbol or "").strip()
    if not raw:
        raise HTTPException(
            status_code=400,
            detail={"code": "SYMBOL_REQUIRED", "message": "Pass ?symbol=TICKER"},
        )
    cleaned = normalize_symbol(raw, default=None)
    if cleaned is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SYMBOL", "message": "Symbol must be a ticker like SPY or BRK.B."},
        )
    try:
        return load_bars(cleaned)
    except ValueError as err:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SYMBOL", "message": str(err)},
        ) from err


@router.get("/quote")
def public_quote(symbol: str = "") -> dict:
    """Single-symbol public quote for typed tickers (Yahoo → Alpaca → Stooq)."""
    from services.market_data.public_feed import fetch_latest_quotes
    from services.market_data.symbols import normalize_symbol
    from services.util import q_money

    raw = (symbol or "").strip()
    if not raw:
        raise HTTPException(
            status_code=400,
            detail={"code": "SYMBOL_REQUIRED", "message": "Pass ?symbol=TICKER"},
        )
    cleaned = normalize_symbol(raw, default=None)
    if cleaned is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SYMBOL", "message": "Symbol must be a ticker like SPY or BRK.B."},
        )
    try:
        rows, source = fetch_latest_quotes([cleaned])
    except Exception as err:  # noqa: BLE001
        raise HTTPException(
            status_code=404,
            detail={"code": "QUOTE_UNAVAILABLE", "message": str(err)},
        ) from err
    row = rows.get(cleaned)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "QUOTE_UNAVAILABLE", "message": f"No quote for {cleaned}"})
    return {
        "symbol": cleaned,
        "bid": format(q_money(row["bid"]), "f"),
        "ask": format(q_money(row["ask"]), "f"),
        "last": format(q_money(row["last"]), "f"),
        "source": str(row.get("source") or source),
        "as_of": row.get("as_of"),
    }


@router.post("/cycles/targeted")
def targeted_cycle(strategy_key: str, symbol: str | None = None, session: Session = Depends(get_db)) -> dict:
    state = run_cycle(session, strategy_key=strategy_key, symbol=symbol)
    if state.get("stopped_reason"):
        raise HTTPException(
            status_code=422,
            detail={"code": state["stopped_reason"], "message": "That strategy did not produce a signal."},
        )
    from apps.backend.app.api import _proposal_payload, _symbol_map
    from database.models import TradeProposal

    proposal = session.get(TradeProposal, state.get("proposal_id"))
    return {
        "reused": bool(state.get("reused")),
        "stage": state.get("stage"),
        "backend": state.get("backend"),
        "proposal": None if proposal is None else _proposal_payload(session, proposal, _symbol_map(session)),
        "live_trading": False,
    }

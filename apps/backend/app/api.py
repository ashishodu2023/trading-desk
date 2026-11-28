"""HTTP API for the demo desk. Approval is explicit; execution is paper-only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database.models import (
    Account,
    Fill,
    Instrument,
    Order,
    Signal,
    Strategy,
    StrategyVersion,
    TradeProposal,
    User,
)
from database.seed import DEMO_EMAIL
from database.session import get_sessionmaker
from services.approvals.service import (
    ActionResult,
    approve_proposal,
    edit_proposal,
    reject_proposal,
)
from services.broker_adapters.registry import get_adapter, list_brokers
from services.market_data.feed import FEED_DISCLAIMER, latest_quote, refresh_feed
from services.order_management.pnl import mark_to_market
from services.util import D, as_utc, money_str, qty_str, utcnow
from services.workflow.machine import BACKEND, run_cycle

router = APIRouter()


def get_db():
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class HashIn(BaseModel):
    proposal_hash: str = Field(min_length=64, max_length=64)


class RejectIn(BaseModel):
    proposal_hash: str = Field(min_length=64, max_length=64)
    note: str = ""


class EditIn(BaseModel):
    proposal_hash: str = Field(min_length=64, max_length=64)
    quantity: str
    stop_price: str
    target_price: str


def _demo_user(session: Session) -> User:
    user = session.query(User).filter_by(email=DEMO_EMAIL).one()
    return user


def _account(session: Session) -> Account:
    return session.query(Account).order_by(Account.id.asc()).one()


def _symbol_map(session: Session) -> dict[int, Instrument]:
    return {row.id: row for row in session.query(Instrument).all()}


def _quote_payload(session: Session, instrument: Instrument) -> dict | None:
    quote = latest_quote(session, instrument.id)
    if quote is None:
        return None
    return {
        "symbol": instrument.symbol,
        "bid": money_str(quote.bid),
        "ask": money_str(quote.ask),
        "last": money_str(quote.last),
        "source": quote.source,
        "session": quote.session,
        "as_of": as_utc(quote.as_of).isoformat(),
        "disclaimer": FEED_DISCLAIMER,
    }


def _proposal_payload(session: Session, proposal: TradeProposal, instruments: dict[int, Instrument]) -> dict:
    instrument = instruments[proposal.instrument_id]
    remaining = int((as_utc(proposal.expires_at) - utcnow()).total_seconds())
    return {
        "id": proposal.id,
        "account_id": proposal.account_id,
        "signal_id": proposal.signal_id,
        "symbol": instrument.symbol,
        "instrument_name": instrument.name,
        "asset_class": instrument.asset_class,
        "side": proposal.side,
        "quantity": qty_str(proposal.quantity),
        "order_type": proposal.order_type,
        "limit_price": None if proposal.limit_price is None else money_str(proposal.limit_price),
        "stop_price": money_str(proposal.stop_price),
        "target_price": money_str(proposal.target_price),
        "reference_price": money_str(proposal.reference_price),
        "proposal_hash": proposal.proposal_hash,
        "status": proposal.status,
        "risk_outcome": proposal.risk_outcome,
        "risk_reasons": proposal.risk_reasons,
        "max_loss": money_str(proposal.max_loss),
        "reward": money_str(proposal.reward),
        "expires_at": as_utc(proposal.expires_at).isoformat(),
        "seconds_remaining": max(remaining, 0),
        "client_order_id": proposal.client_order_id,
        "quote": _quote_payload(session, instrument),
        "server_now": utcnow().isoformat(),
        "live_trading": False,
    }


def _result_body(result: ActionResult) -> dict:
    return {
        "ok": result.ok,
        "code": result.code,
        "message": result.message,
        "proposal_id": result.proposal_id,
        "proposal_status": result.proposal_status,
        "proposal_hash": result.proposal_hash,
        "idempotent_replay": result.idempotent_replay,
        "order": result.order,
        "risk_outcome": result.risk_outcome,
        "risk_reasons": result.risk_reasons or [],
        "live_trading": False,
    }


def _raise_for(result: ActionResult, *, edit: bool = False) -> None:
    if result.code == "NOT_FOUND":
        raise HTTPException(status_code=404, detail={"code": result.code, "message": result.message})
    if result.code == "VALIDATION":
        raise HTTPException(status_code=422, detail={"code": result.code, "message": result.message})
    if edit and result.code in {"REVALIDATED", "RISK_REJECTED", "HALT_NEW_ENTRIES", "HALTED"}:
        return
    if not result.ok:
        raise HTTPException(
            status_code=409,
            detail={"code": result.code, "message": result.message, "proposal_status": result.proposal_status},
        )


def _account_brief(session: Session) -> dict:
    from services.broker_adapters.alpaca_paper import alpaca_summary
    from services.broker_adapters.credentials import apply_alpaca_env
    from services.order_management.pnl import gross_exposure
    from services.risk_engine.controls import blocks_new_entries, get_control

    account = _account(session)
    mark = mark_to_market(session, account)
    control = get_control(session, account.id)
    brief = {
        "id": account.id,
        "name": account.name,
        "currency": account.currency,
        "cash": money_str(mark.cash),
        "equity": money_str(mark.equity),
        "sod_equity": money_str(mark.sod_equity),
        "today_pnl": money_str(mark.today_pnl),
        "gross_exposure": money_str(gross_exposure(session, account)),
        "paused": bool(control.paused),
        "kill_switch": bool(control.kill_switch),
        "halt_new_entries": blocks_new_entries(control),
        "balances_live": False,
        "balances_source": "local",
    }
    apply_alpaca_env()
    summary = alpaca_summary()
    if summary.get("connected") and summary.get("account"):
        alp = summary["account"]
        brief["cash"] = str(alp.get("cash") or "0")
        brief["equity"] = str(alp.get("equity") or "0")
        brief["buying_power"] = str(alp.get("buying_power") or "")
        brief["balances_live"] = True
        brief["balances_source"] = "alpaca"
        return brief
    # Never surface seeded/local book dollars as account balances in the desk UI.
    brief["cash"] = None
    brief["equity"] = None
    brief["today_pnl"] = None
    brief["gross_exposure"] = None
    brief["sod_equity"] = None
    brief["balances_live"] = False
    brief["balances_source"] = None
    return brief


@router.get("/health")
def health() -> dict:
    from apps.backend.app.config import get_settings

    settings = get_settings()
    backend = "sqlite" if settings.database_url.startswith("sqlite") else "postgres"
    return {
        "status": "ok",
        "live_trading": False,
        "orchestration": BACKEND,
        "database": backend,
        "proposal_ttl_seconds": settings.proposal_ttl_seconds,
        "demo_proposal_ttl_seconds": settings.demo_proposal_ttl_seconds,
    }


@router.get("/dashboard")
def dashboard(session: Session = Depends(get_db)) -> dict:
    feed = refresh_feed(session)
    account = _account(session)
    mark = mark_to_market(session, account)
    user = _demo_user(session)
    pending = (
        session.query(TradeProposal)
        .filter(TradeProposal.status.in_(("pending", "blocked")))
        .count()
    )
    paper = get_adapter("paper", session, account.id)
    from services.broker_adapters.alpaca_paper import alpaca_summary
    from services.broker_adapters.credentials import apply_alpaca_env

    apply_alpaca_env()
    alpaca = alpaca_summary()
    account_brief = _account_brief(session)
    if alpaca.get("connected") and alpaca.get("positions") is not None and account_brief.get("balances_source") == "alpaca":
        positions = [
            {
                "symbol": row.get("symbol"),
                "asset_class": None,
                "quantity": str(row.get("quantity") or "0"),
                "avg_price": str(row.get("avg_price") or "0"),
                "mark": str(row.get("market_value") or "0"),
                "market_value": str(row.get("market_value") or "0"),
                "unrealized_pnl": str(row.get("unrealized_pnl") or "0"),
                "realized_pnl": "0",
            }
            for row in alpaca.get("positions") or []
        ]
    else:
        # No connected broker: do not surface local/seeded book marks as desk dollars.
        positions = []
    if alpaca.get("connected"):
        broker = {
            "name": "alpaca",
            "status": "connected",
            "connected": True,
            "live_trading": False,
            "capabilities": alpaca,
        }
    else:
        broker = {
            "name": "local",
            "status": "ready" if paper.capabilities().get("connected") else "not_connected",
            "connected": bool(paper.capabilities().get("connected")),
            "live_trading": False,
            "capabilities": paper.capabilities(),
        }
    return {
        "user": {"email": user.email, "display_name": user.display_name},
        "account": account_brief,
        "positions": positions,
        "pending_approvals": pending,
        "broker": broker,
        "registry": list_brokers(),
        "feed": {
            "source": feed["source"],
            "disclaimer": feed["disclaimer"],
            "session": feed["session"],
            "session_label": feed["session_label"],
            "timezone": "America/New_York",
        },
        "orchestration": BACKEND,
        "live_trading": False,
        "server_now": utcnow().isoformat(),
    }


@router.get("/broker")
def broker_status(session: Session = Depends(get_db)) -> dict:
    account = _account(session)
    paper = get_adapter("paper", session, account.id)
    return {
        "active": "local",
        "status": "ready" if paper.capabilities().get("connected") else "not_connected",
        "live_trading": False,
        "capabilities": paper.capabilities(),
        "balances": paper.balances(),
        "registry": list_brokers(),
    }


@router.post("/cycles")
def create_cycle(
    strategy_key: str | None = None,
    symbol: str | None = None,
    session: Session = Depends(get_db),
) -> dict:
    state = run_cycle(session, strategy_key=strategy_key, symbol=symbol)
    if state.get("stopped_reason"):
        raise HTTPException(
            status_code=422,
            detail={"code": state["stopped_reason"], "message": "No demo signal was produced."},
        )
    proposal = session.get(TradeProposal, state["proposal_id"])
    signal = session.get(Signal, state["signal_id"])
    instruments = _symbol_map(session)
    return {
        "reused": bool(state.get("reused")),
        "stage": state.get("stage"),
        "stages_completed": state.get("stages_completed") or [],
        "backend": state.get("backend"),
        "signal_id": signal.id if signal is not None else None,
        "proposal": None if proposal is None else _proposal_payload(session, proposal, instruments),
        "live_trading": False,
    }


@router.get("/signals")
def list_signals(session: Session = Depends(get_db)) -> dict:
    instruments = _symbol_map(session)
    rows = session.query(Signal).order_by(Signal.id.desc()).limit(50).all()
    versions = {row.id: row for row in session.query(StrategyVersion).all()}
    strategies = {row.id: row for row in session.query(Strategy).all()}
    payload = []
    for signal in rows:
        version = versions.get(signal.strategy_version_id)
        strategy = strategies.get(version.strategy_id) if version is not None else None
        instrument = instruments[signal.instrument_id]
        payload.append(
            {
                "id": signal.id,
                "symbol": instrument.symbol,
                "instrument_name": instrument.name,
                "asset_class": instrument.asset_class,
                "side": signal.side,
                "entry_price": money_str(signal.entry_price),
                "stop_price": money_str(signal.stop_price),
                "target_price": money_str(signal.target_price),
                "quantity": qty_str(signal.quantity),
                "timeframe": signal.timeframe,
                "rationale": signal.rationale,
                "indicators": signal.indicators,
                "status": signal.status,
                "places_order": False,
                "strategy_name": strategy.name if strategy else "EMA Trend",
                "strategy_version": version.version if version else None,
                "created_at": as_utc(signal.created_at).isoformat(),
            }
        )
    return {"signals": payload, "live_trading": False}


@router.get("/proposals")
def list_proposals(session: Session = Depends(get_db)) -> dict:
    refresh_feed(session)
    instruments = _symbol_map(session)
    rows = session.query(TradeProposal).order_by(TradeProposal.id.desc()).limit(50).all()
    return {
        "proposals": [_proposal_payload(session, row, instruments) for row in rows],
        "server_now": utcnow().isoformat(),
        "live_trading": False,
    }


@router.get("/proposals/{proposal_id}")
def get_proposal(proposal_id: int, session: Session = Depends(get_db)) -> dict:
    refresh_feed(session)
    proposal = session.get(TradeProposal, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Proposal was not found."})
    return _proposal_payload(session, proposal, _symbol_map(session))


@router.post("/proposals/{proposal_id}/approve")
def approve(proposal_id: int, body: HashIn, session: Session = Depends(get_db)) -> dict:
    user = _demo_user(session)
    result = approve_proposal(session, proposal_id, body.proposal_hash, user.id)
    _raise_for(result)
    proposal = session.get(TradeProposal, proposal_id)
    instruments = _symbol_map(session)
    return {
        **_result_body(result),
        "proposal": None if proposal is None else _proposal_payload(session, proposal, instruments),
        "account": _account_brief(session),
    }


@router.post("/proposals/{proposal_id}/reject")
def reject(proposal_id: int, body: RejectIn, session: Session = Depends(get_db)) -> dict:
    user = _demo_user(session)
    result = reject_proposal(session, proposal_id, body.proposal_hash, user.id, body.note)
    _raise_for(result)
    proposal = session.get(TradeProposal, proposal_id)
    return {
        **_result_body(result),
        "proposal": None if proposal is None else _proposal_payload(session, proposal, _symbol_map(session)),
    }


@router.post("/proposals/{proposal_id}/edit")
def edit(proposal_id: int, body: EditIn, session: Session = Depends(get_db)) -> dict:
    user = _demo_user(session)
    result = edit_proposal(
        session,
        proposal_id,
        body.proposal_hash,
        user.id,
        quantity=body.quantity,
        stop_price=body.stop_price,
        target_price=body.target_price,
    )
    _raise_for(result, edit=True)
    proposal = session.get(TradeProposal, proposal_id)
    return {
        **_result_body(result),
        "proposal": None if proposal is None else _proposal_payload(session, proposal, _symbol_map(session)),
    }


@router.get("/orders")
def list_orders(session: Session = Depends(get_db)) -> dict:
    instruments = _symbol_map(session)
    rows = session.query(Order).order_by(Order.id.desc()).limit(50).all()
    payload = []
    for order in rows:
        fill = session.query(Fill).filter_by(order_id=order.id).order_by(Fill.id.desc()).first()
        instrument = instruments[order.instrument_id]
        payload.append(
            {
                "id": order.id,
                "symbol": instrument.symbol,
                "side": order.side,
                "quantity": qty_str(order.quantity),
                "order_type": order.order_type,
                "status": order.status,
                "filled_qty": qty_str(order.filled_qty),
                "leaves_qty": qty_str(D(order.quantity) - D(order.filled_qty or 0)),
                "partial": order.status == "partial",
                "avg_fill_price": None if order.avg_fill_price is None else money_str(order.avg_fill_price),
                "client_order_id": order.client_order_id,
                "broker": order.broker,
                "proposal_id": order.proposal_id,
                "live_trading": False,
                "created_at": as_utc(order.created_at).isoformat(),
                "fill": None
                if fill is None
                else {
                    "price": money_str(fill.price),
                    "quantity": qty_str(fill.quantity),
                    "filled_at": as_utc(fill.filled_at).isoformat(),
                },
            }
        )
    return {"orders": payload, "live_trading": False}


@router.post("/orders/{client_order_id}/cancel")
def cancel_order(client_order_id: str, session: Session = Depends(get_db)) -> dict:
    account = _account(session)
    paper = get_adapter("paper", session, account.id)
    return paper.cancel_order(client_order_id)


@router.get("/positions")
def list_positions(session: Session = Depends(get_db)) -> dict:
    refresh_feed(session)
    account = _account_brief(session)
    if not account.get("balances_live"):
        return {"positions": [], "account": account}
    from services.broker_adapters.alpaca_paper import alpaca_summary
    from services.broker_adapters.credentials import apply_alpaca_env

    apply_alpaca_env()
    summary = alpaca_summary()
    if summary.get("connected"):
        return {
            "positions": [
                {
                    "symbol": row.get("symbol"),
                    "asset_class": None,
                    "quantity": str(row.get("quantity") or "0"),
                    "avg_price": str(row.get("avg_price") or "0"),
                    "mark": str(row.get("market_value") or "0"),
                    "market_value": str(row.get("market_value") or "0"),
                    "unrealized_pnl": str(row.get("unrealized_pnl") or "0"),
                    "realized_pnl": "0",
                }
                for row in summary.get("positions") or []
            ],
            "account": account,
        }
    return {"positions": [], "account": account}


def mark_positions(session: Session) -> list[dict]:
    mark = mark_to_market(session, _account(session))
    return [
        {
            "symbol": row["symbol"],
            "asset_class": row.get("asset_class"),
            "quantity": qty_str(row["quantity"]),
            "avg_price": money_str(row["avg_price"]),
            "mark": money_str(row["mark"]),
            "market_value": money_str(row["market_value"]),
            "unrealized_pnl": money_str(row["unrealized_pnl"]),
            "realized_pnl": money_str(row["realized_pnl"]),
        }
        for row in mark.positions
    ]


@router.get("/quotes")
def list_quotes(session: Session = Depends(get_db)) -> dict:
    feed = refresh_feed(session)
    instruments = session.query(Instrument).order_by(Instrument.symbol).all()
    return {
        "disclaimer": FEED_DISCLAIMER,
        "session": feed["session"],
        "session_label": feed["session_label"],
        "source": feed["source"],
        "quotes": [payload for instrument in instruments if (payload := _quote_payload(session, instrument))],
    }

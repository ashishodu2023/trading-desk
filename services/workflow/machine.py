"""Entry point for one demo cycle. Stops at await_approval."""

from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import TradeProposal
from services.util import as_utc, utcnow
from services.workflow.stages import run_state_machine

try:
    from services.workflow.graph import run_pretrade_graph
except ImportError:  # pragma: no cover - exercised only when langgraph is absent
    run_pretrade_graph = None

BACKEND = "langgraph" if run_pretrade_graph is not None else "state_machine"
OPEN_STATUSES = ("pending", "blocked")


def run_cycle(session: Session, strategy_key: str | None = None, symbol: str | None = None) -> dict:
    now = utcnow()
    open_rows = session.query(TradeProposal).filter(TradeProposal.status.in_(OPEN_STATUSES)).all()
    for row in open_rows:
        if as_utc(row.expires_at) <= now:
            row.status = "expired"
            row.updated_at = now
    session.flush()
    query = session.query(TradeProposal).filter(TradeProposal.status.in_(OPEN_STATUSES))
    if symbol:
        from services.market_data.instruments import ensure_instrument, normalize_symbol

        sym = normalize_symbol(symbol)
        if not sym:
            return {
                "reused": False,
                "proposal_id": None,
                "signal_id": None,
                "stage": "generate_signal",
                "stages_completed": [],
                "stopped_reason": "unknown_symbol",
                "backend": BACKEND,
            }
        instrument = ensure_instrument(session, sym)
        query = query.filter(TradeProposal.instrument_id == instrument.id)
    current = query.order_by(TradeProposal.id.desc()).first() if symbol or strategy_key is None else None
    if current is not None and strategy_key is None:
        return {
            "reused": True,
            "proposal_id": current.id,
            "signal_id": current.signal_id,
            "stage": "await_approval",
            "stages_completed": [],
            "stopped_reason": None,
            "backend": BACKEND,
        }
    if run_pretrade_graph is not None:
        state = run_pretrade_graph(session, strategy_key=strategy_key, symbol=symbol)
    else:
        state = run_state_machine(session)
    state["reused"] = False
    state["backend"] = BACKEND
    session.flush()
    return state

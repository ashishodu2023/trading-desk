"""LangGraph pre-trade path. The compiled graph has no order-submission node."""

from __future__ import annotations

import threading
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from services.workflow.stages import (
    create_proposal_stage,
    generate_signal_stage,
    load_market_data,
    risk_check,
)

_SESSION = threading.local()


class PreTradeState(TypedDict, total=False):
    stage: str
    stages_completed: list
    signal_id: int | None
    proposal_id: int | None
    risk_event_id: int | None
    stopped_reason: str | None
    strategy_key: str | None
    symbol: str | None


def bind_session(session: Session | None) -> None:
    _SESSION.session = session


def current_session() -> Session:
    session = getattr(_SESSION, "session", None)
    if session is None:
        raise RuntimeError("Workflow session is not bound.")
    return session


def _wrap(fn):
    def node(state: PreTradeState) -> dict:
        return fn(current_session(), dict(state))

    return node


def _route_after_signal(state: PreTradeState) -> str:
    if state.get("stopped_reason"):
        return END
    return "risk_check"


def _route_after_risk(state: PreTradeState) -> str:
    if state.get("stopped_reason"):
        return END
    return "create_proposal"


def build_graph():
    graph = StateGraph(PreTradeState)
    graph.add_node("load_market_data", _wrap(load_market_data))
    graph.add_node("generate_signal", _wrap(generate_signal_stage))
    graph.add_node("risk_check", _wrap(risk_check))
    graph.add_node("create_proposal", _wrap(create_proposal_stage))
    graph.add_edge(START, "load_market_data")
    graph.add_edge("load_market_data", "generate_signal")
    graph.add_conditional_edges("generate_signal", _route_after_signal, ["risk_check", END])
    graph.add_conditional_edges("risk_check", _route_after_risk, ["create_proposal", END])
    graph.add_edge("create_proposal", END)
    return graph.compile()


compiled_graph = build_graph()


def run_pretrade_graph(session: Session, strategy_key: str | None = None, symbol: str | None = None) -> dict:
    bind_session(session)
    try:
        result = compiled_graph.invoke(
            {
                "stage": "init",
                "stages_completed": [],
                "signal_id": None,
                "proposal_id": None,
                "risk_event_id": None,
                "stopped_reason": None,
                "strategy_key": strategy_key,
                "symbol": symbol,
            }
        )
        return dict(result)
    finally:
        bind_session(None)

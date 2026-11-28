"""A signal is an idea. It must not create an order."""

from database.models import Fill, Order, Signal, TradeProposal
from services.workflow.graph import compiled_graph
from services.workflow.machine import run_cycle


def test_signal_generation_does_not_create_an_order(session):
    result = run_cycle(session)
    assert result["stopped_reason"] is None
    assert result["signal_id"]
    assert result["stage"] == "await_approval"
    assert result["stages_completed"] == [
        "load_market_data",
        "generate_signal",
        "risk_check",
        "create_proposal",
    ]
    assert "paper_dispatch" not in result["stages_completed"]
    assert session.query(Signal).count() == 1
    assert session.query(TradeProposal).count() == 1
    assert session.query(Order).count() == 0
    assert session.query(Fill).count() == 0
    proposal = session.get(TradeProposal, result["proposal_id"])
    assert proposal.status == "pending"
    assert proposal.risk_outcome in {"PASS", "PASS_WITH_WARNING"}
    from services.util import as_utc

    lifetime = (as_utc(proposal.expires_at) - as_utc(proposal.created_at)).total_seconds()
    assert 119 <= lifetime <= 121


def test_workflow_graph_has_no_order_node():
    names = set(compiled_graph.get_graph().nodes)
    assert "create_proposal" in names
    assert "submit_order" not in names
    assert "paper_dispatch" not in names
    assert "dispatch_paper" not in names


def test_workflow_sources_do_not_dispatch():
    from pathlib import Path

    root = Path("services/workflow")
    text = "\n".join(path.read_text() for path in root.glob("*.py"))
    assert "submit_order" not in text
    assert "dispatch_paper" not in text

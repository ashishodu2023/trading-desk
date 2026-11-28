"""Tools an in-process research helper may use.

Order submission is intentionally absent. Nothing in this catalog can reach a broker.
"""

from __future__ import annotations

TOOLS = (
    {"name": "read_market_data", "executes_orders": False, "description": "Read demo quotes and bars."},
    {"name": "read_signals", "executes_orders": False, "description": "Read strategy signals."},
    {"name": "read_risk", "executes_orders": False, "description": "Read the latest risk decision."},
    {"name": "draft_research", "executes_orders": False, "description": "Draft a rationale from stored evidence."},
)


def tool_names() -> list[str]:
    return [tool["name"] for tool in TOOLS]

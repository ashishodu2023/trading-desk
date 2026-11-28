"""Bridge Stampfill ORB bot signals into the approval-desk proposal path."""

from services.orb_bridge.propose import (
    CHART_DESK_URL,
    desk_symbol,
    ensure_daymark_orb_strategy,
    ensure_stampfill_orb_strategy,
    propose_orb_to_desk,
    run_orb_demo_to_proposal,
)

__all__ = [
    "CHART_DESK_URL",
    "desk_symbol",
    "ensure_daymark_orb_strategy",
    "ensure_stampfill_orb_strategy",
    "propose_orb_to_desk",
    "run_orb_demo_to_proposal",
]

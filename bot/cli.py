"""CLI entrypoints: demo | scan | check | status."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from typing import Any

from bot.config import CONFIG_PATH, JOURNAL_PATH, is_live_mode, live_phrase, load_strategy
from bot.journal import read_events
from bot.paper import demo_session, scan_session
from bot.robinhood import MCP_URL, live_orders_allowed, probe_mcp


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, default=str))


def cmd_demo(args: argparse.Namespace) -> int:
    config = load_strategy()
    if is_live_mode(config):
        print(
            "config mode is live, but demo always papers and never places orders.",
            file=sys.stderr,
        )
    result = demo_session(Decimal(str(args.equity)), config, propose=not args.no_propose)
    _print(result)
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    config = load_strategy()
    result = scan_session(Decimal(str(args.equity)), config, propose=not args.no_propose)
    _print(result)
    return 0


def cmd_check(_: argparse.Namespace) -> int:
    config = load_strategy()
    probe = probe_mcp()
    payload = {
        "product": "Stampfill",
        "mode": config.get("mode", "paper"),
        "config_path": str(CONFIG_PATH),
        "mcp_url": MCP_URL,
        "mcp_probe": probe,
        "live_orders_allowed_now": False,
        "live_gate": (
            f'mode must be "live" and the message must contain exact phrase '
            f'"{live_phrase(config)}"'
        ),
        "note": "Paper path never places Robinhood orders. Live stays hard-off by default.",
    }
    _print(payload)
    # Exit 0 even on 401 — that is the expected unsigned result
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    config = load_strategy()
    events = read_events(limit=10)
    payload = {
        "product": "Stampfill",
        "mode": config.get("mode", "paper"),
        "universe": config.get("universe", []),
        "journal": str(JOURNAL_PATH),
        "journal_exists": JOURNAL_PATH.exists(),
        "recent_events": events,
        "live_orders_allowed": live_orders_allowed(config, None),
        "pdt": config.get("pdt", {}),
        "risk": config.get("risk", {}),
    }
    _print(payload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m bot",
        description="Stampfill ORB paper bot (no live orders by default)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser(
        "demo",
        help="Offline breakout replay → Stampfill approval-desk proposal (no live orders)",
    )
    demo.add_argument("--equity", default="10000", help="Account equity (default 10000)")
    demo.add_argument(
        "--no-propose",
        action="store_true",
        help="Skip the approval desk and only print an ORB paper preview",
    )
    demo.set_defaults(func=cmd_demo)

    scan = sub.add_parser(
        "scan",
        help="Scan universe on today's 5m bars; qualifying signals become desk proposals",
    )
    scan.add_argument("--equity", default="10000", help="Account equity (default 10000)")
    scan.add_argument(
        "--no-propose",
        action="store_true",
        help="Skip the approval desk and only print ORB paper previews",
    )
    scan.set_defaults(func=cmd_scan)

    check = sub.add_parser("check", help="Probe Robinhood MCP (expect HTTP 401 without auth)")
    check.set_defaults(func=cmd_check)

    status = sub.add_parser("status", help="Show mode, risk, and recent journal events")
    status.set_defaults(func=cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))

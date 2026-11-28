"""Load Stampfill strategy config from config/strategy.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "strategy.json"
JOURNAL_PATH = ROOT / "data" / "journal.jsonl"


def load_strategy(path: Path | None = None) -> dict[str, Any]:
    cfg_path = path or CONFIG_PATH
    with cfg_path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if "mode" not in data:
        data["mode"] = "paper"
    return data


def is_live_mode(config: dict[str, Any]) -> bool:
    return str(config.get("mode", "paper")).lower() == "live"


def live_phrase(config: dict[str, Any]) -> str:
    return str(config.get("live_phrase", "place live orders"))

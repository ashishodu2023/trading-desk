"""Append-only local journal for paper runs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.config import JOURNAL_PATH


def append_event(event: dict[str, Any], path: Path | None = None) -> Path:
    target = path or JOURNAL_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": datetime.now(tz=timezone.utc).isoformat(),
        **event,
    }
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, default=str) + "\n")
    return target


def read_events(path: Path | None = None, limit: int = 50) -> list[dict[str, Any]]:
    target = path or JOURNAL_PATH
    if not target.exists():
        return []
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    out: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out

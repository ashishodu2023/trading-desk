"""Canonical proposal hash. Edit changes the hash; approve must present the current one."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from services.util import money_str, qty_str


def canonical_payload(
    *,
    account_id: int,
    instrument_id: int,
    side: str,
    quantity,
    order_type: str,
    limit_price,
    stop_price,
    target_price,
    signal_id: int,
) -> dict[str, Any]:
    return {
        "account_id": int(account_id),
        "instrument_id": int(instrument_id),
        "side": side.upper(),
        "quantity": qty_str(quantity),
        "order_type": order_type.upper(),
        "limit_price": None if limit_price is None else money_str(limit_price),
        "stop_price": money_str(stop_price),
        "target_price": money_str(target_price),
        "signal_id": int(signal_id),
    }


def proposal_hash(payload: dict) -> tuple[str, str]:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    return digest, blob

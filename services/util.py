"""Shared clocks and decimal helpers. Timestamps are UTC."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

MONEY_Q = Decimal("0.0001")
QTY_Q = Decimal("0.00000001")
PCT_Q = Decimal("0.00000001")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def D(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        raise ValueError("decimal value is required")
    return Decimal(str(value))


def q_money(value: Any) -> Decimal:
    return D(value).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def q_qty(value: Any) -> Decimal:
    return D(value).quantize(QTY_Q, rounding=ROUND_HALF_UP)


def q_pct(value: Any) -> Decimal:
    return D(value).quantize(PCT_Q, rounding=ROUND_HALF_UP)


def money_str(value: Any) -> str:
    return format(q_money(value), "f")


def qty_str(value: Any) -> str:
    return format(q_qty(value), "f")


def jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return as_utc(value).isoformat()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value

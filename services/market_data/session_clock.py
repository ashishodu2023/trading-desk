"""Session clocks for each asset class. Timestamps in and out are UTC."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from services.util import as_utc

NY = ZoneInfo("America/New_York")
RTH_OPEN = time(9, 30)
RTH_CLOSE = time(16, 0)
PRE_OPEN = time(4, 0)
POST_CLOSE = time(20, 0)
FUTURES_HALT_START = time(17, 0)
FUTURES_REOPEN = time(18, 0)
FX_OPEN = time(17, 0)


def ny_session(now_utc: datetime) -> str:
    local = as_utc(now_utc).astimezone(NY)
    if local.weekday() >= 5:
        return "closed"
    clock = local.time()
    if RTH_OPEN <= clock < RTH_CLOSE:
        return "regular"
    if PRE_OPEN <= clock < RTH_OPEN:
        return "pre"
    if RTH_CLOSE <= clock < POST_CLOSE:
        return "post"
    return "closed"


def futures_session(now_utc: datetime) -> str:
    """CME-style: Sunday 18:00 ET through Friday 17:00 ET, with a 17:00-18:00 break."""
    local = as_utc(now_utc).astimezone(NY)
    weekday = local.weekday()
    clock = local.time()
    if weekday == 5:
        return "closed"
    if weekday == 6 and clock < FUTURES_REOPEN:
        return "closed"
    if weekday == 4 and clock >= FUTURES_HALT_START:
        return "closed"
    if FUTURES_HALT_START <= clock < FUTURES_REOPEN:
        return "halt"
    return "regular"


def forex_session(now_utc: datetime) -> str:
    """Sunday 17:00 ET through Friday 17:00 ET."""
    local = as_utc(now_utc).astimezone(NY)
    weekday = local.weekday()
    clock = local.time()
    if weekday == 5:
        return "closed"
    if weekday == 6 and clock < FX_OPEN:
        return "closed"
    if weekday == 4 and clock >= FX_OPEN:
        return "closed"
    return "regular"


def session_for(calendar: str, now_utc: datetime) -> str:
    if calendar in {"us_cash", "us_options"}:
        return ny_session(now_utc)
    if calendar == "cme_futures":
        return futures_session(now_utc)
    if calendar == "fx_global":
        return forex_session(now_utc)
    if calendar == "crypto_24x7":
        return "regular"
    return ny_session(now_utc)


def session_label(session_name: str) -> str:
    if session_name == "regular":
        return "regular"
    return "synthetic_regular"

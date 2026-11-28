"""5m RTH bars for the Stampfill desk chart.

Order: Yahoo → Alpaca (when keyed) → Stooq. Never submits orders.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from services.market_data.public_feed import alpaca_bars, alpaca_data_configured, stooq_bars
from services.market_data.symbols import normalize_symbol
from services.market_data.ttl_cache import cached

BARS_TTL_SECONDS = 20.0

ET = ZoneInfo("America/New_York")
UA = "stampfill-chart-desk/0.1"
_NET_ERR = (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, KeyError, IndexError)


def synthesize_bars(symbol: str = "SPY") -> dict[str, Any]:
    """Deterministic offline RTH 5m series with a 10:00 ET breakout (tests / offline only)."""
    day = datetime(2024, 6, 3, tzinfo=ET)

    def mk(hour: int, minute: int, o: float, h: float, l: float, c: float, v: int) -> dict[str, Any]:
        ts = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return {
            "ts": ts.isoformat(),
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": v,
        }

    bars: list[dict[str, Any]] = [
        mk(9, 30, 100.0, 100.3, 99.85, 100.1, 100000),
        mk(9, 35, 100.1, 100.45, 99.9, 100.35, 110000),
        mk(9, 40, 100.35, 100.5, 99.8, 100.2, 120000),
    ]
    price = 100.15
    start = 9 * 60 + 45
    end = 16 * 60
    for m in range(start, end, 5):
        hh, mm = divmod(m, 60)
        if m == 10 * 60:
            bars.append(mk(hh, mm, price, 100.85, 100.2, 100.7, 500000))
            price = 100.7
            continue
        step = 0.12 if m < 11 * 60 else 0.03
        o = price
        c = round(price + step * 0.8, 2)
        h = round(max(o, c) + 0.05, 2)
        l = round(min(o, c) - 0.05, 2)
        bars.append(mk(hh, mm, o, h, l, c, 90000))
        price = c
    return {"symbol": symbol.upper(), "source": "paper_sample", "bars": bars, "live_quote": False}


def yahoo_bars(symbol: str) -> dict[str, Any]:
    sym = symbol.upper().strip()
    if not sym:
        raise RuntimeError("symbol required")
    last_err: Exception | None = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{sym}?interval=5m&range=1d&includePrePost=false"
        try:
            req = Request(url, headers={"User-Agent": UA})
            with urlopen(req, timeout=8) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            result = (payload.get("chart") or {}).get("result") or []
            if not result:
                raise RuntimeError("yahoo empty")
            row = result[0]
            quotes = ((row.get("indicators") or {}).get("quote") or [{}])[0]
            timestamps = row.get("timestamp") or []
            bars: list[dict[str, Any]] = []
            for i, unix in enumerate(timestamps):
                ts = datetime.fromtimestamp(unix, tz=timezone.utc).astimezone(ET)
                mins = ts.hour * 60 + ts.minute
                if mins < 9 * 60 + 30 or mins >= 16 * 60:
                    continue
                o = quotes.get("open", [None])[i] if i < len(quotes.get("open") or []) else None
                h = quotes.get("high", [None])[i] if i < len(quotes.get("high") or []) else None
                l = quotes.get("low", [None])[i] if i < len(quotes.get("low") or []) else None
                c = quotes.get("close", [None])[i] if i < len(quotes.get("close") or []) else None
                v = quotes.get("volume", [None])[i] if i < len(quotes.get("volume") or []) else 0
                if any(x is None for x in (o, h, l, c)):
                    continue
                bars.append(
                    {
                        "ts": ts.isoformat(),
                        "open": float(o),
                        "high": float(h),
                        "low": float(l),
                        "close": float(c),
                        "volume": int(v or 0),
                    }
                )
            if not bars:
                raise RuntimeError("no RTH bars")
            return {"symbol": sym, "source": "yahoo", "bars": bars}
        except _NET_ERR as err:
            last_err = err
            continue
    raise RuntimeError(f"yahoo bars failed: {last_err}")


def _load_bars_uncached(symbol: str) -> dict[str, Any]:
    errors: list[str] = []
    try:
        return yahoo_bars(symbol)
    except _NET_ERR as err:
        errors.append(f"yahoo: {err}")
    if alpaca_data_configured():
        try:
            return alpaca_bars(symbol)
        except _NET_ERR as err:
            errors.append(f"alpaca: {err}")
    try:
        return stooq_bars(symbol)
    except _NET_ERR as err:
        errors.append(f"stooq: {err}")
    return {
        "symbol": symbol,
        "source": "unavailable",
        "bars": [],
        "fallback_reason": "; ".join(errors) or "public bars unavailable",
    }


def load_bars(symbol: str = "") -> dict[str, Any]:
    """Yahoo → Alpaca → Stooq. Labels source; TTL-cached; no SPY default."""
    sym = normalize_symbol(symbol, default=None)
    if not sym:
        return {"symbol": "", "source": "unavailable", "bars": [], "fallback_reason": "symbol required"}
    return cached(("bars", sym), BARS_TTL_SECONDS, lambda: _load_bars_uncached(sym))

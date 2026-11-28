"""Public market-data quotes/bars. Prefer Alpaca data API; else Yahoo. Never submits orders."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DATA_HOST = (os.environ.get("ALPACA_DATA_BASE_URL") or "https://data.alpaca.markets").rstrip("/")


def _clean(value: str | None) -> str:
    return (value or "").strip()


def alpaca_data_configured() -> bool:
    return bool(_clean(os.environ.get("ALPACA_API_KEY")) and _clean(os.environ.get("ALPACA_SECRET_KEY")))


def _alpaca_get(path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    if not alpaca_data_configured():
        raise RuntimeError("alpaca keys missing")
    query = f"?{urlencode(params)}" if params else ""
    req = Request(
        f"{DATA_HOST}{path}{query}",
        headers={
            "APCA-API-KEY-ID": _clean(os.environ.get("ALPACA_API_KEY")),
            "APCA-API-SECRET-KEY": _clean(os.environ.get("ALPACA_SECRET_KEY")),
            "Accept": "application/json",
            "User-Agent": "stampfill-public-feed/0.1",
        },
    )
    with urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))


def alpaca_latest_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Return {SYM: {bid, ask, last, as_of, source}} from Alpaca stock quotes/trades."""
    if not symbols:
        return {}
    joined = ",".join(sorted({s.upper() for s in symbols}))
    quotes_payload = _alpaca_get("/v2/stocks/quotes/latest", {"symbols": joined, "feed": "iex"})
    trades_payload: dict[str, Any] = {}
    try:
        trades_payload = _alpaca_get("/v2/stocks/trades/latest", {"symbols": joined, "feed": "iex"})
    except (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, json.JSONDecodeError):
        trades_payload = {}
    out: dict[str, dict[str, Any]] = {}
    quote_map = quotes_payload.get("quotes") or {}
    trade_map = trades_payload.get("trades") or {}
    for sym, row in quote_map.items():
        bid = row.get("bp")
        ask = row.get("ap")
        trade = trade_map.get(sym) or {}
        last = trade.get("p")
        if last is None:
            if bid is not None and ask is not None:
                last = (Decimal(str(bid)) + Decimal(str(ask))) / 2
            elif ask is not None:
                last = ask
            elif bid is not None:
                last = bid
        if last is None:
            continue
        as_of = row.get("t") or trade.get("t")
        out[sym.upper()] = {
            "bid": Decimal(str(bid if bid is not None else last)),
            "ask": Decimal(str(ask if ask is not None else last)),
            "last": Decimal(str(last)),
            "as_of": as_of,
            "source": "alpaca",
        }
    return out


def _yahoo_chart_quote(symbol: str) -> dict[str, Any]:
    """One-symbol quote via Yahoo chart meta (public; no key)."""
    sym = symbol.upper().strip()
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
        "?interval=1m&range=1d&includePrePost=false"
    )
    req = Request(url, headers={"User-Agent": "stampfill-public-feed/0.1"})
    with urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise RuntimeError(f"yahoo chart empty for {sym}")
    meta = result[0].get("meta") or {}
    last = meta.get("regularMarketPrice")
    if last is None:
        closes = (((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
        closes = [c for c in closes if c is not None]
        if not closes:
            raise RuntimeError(f"yahoo price missing for {sym}")
        last = closes[-1]
    last_d = Decimal(str(last))
    # Chart meta often omits NBBO; bracket last with a one-tick spread for desk display.
    tick = Decimal("0.01")
    bid = last_d - tick
    ask = last_d + tick
    if bid <= 0:
        bid = last_d
    as_of = meta.get("regularMarketTime")
    as_of_iso = None
    if isinstance(as_of, (int, float)):
        as_of_iso = datetime.fromtimestamp(as_of, tz=timezone.utc).isoformat()
    return {
        "bid": bid,
        "ask": ask,
        "last": last_d,
        "as_of": as_of_iso,
        "source": "yahoo",
    }


def yahoo_latest_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Return public Yahoo quotes for US symbols. No API key."""
    if not symbols:
        return {}
    out: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for sym in sorted({s.upper() for s in symbols}):
        try:
            out[sym] = _yahoo_chart_quote(sym)
        except (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, KeyError, IndexError, json.JSONDecodeError) as err:
            errors.append(f"{sym}:{err}")
    if not out:
        raise RuntimeError("yahoo quotes empty: " + "; ".join(errors))
    return out


QUOTES_TTL_SECONDS = 8.0


def _fetch_latest_quotes_uncached(symbols: list[str]) -> tuple[dict[str, dict[str, Any]], str]:
    """Prefer Alpaca data API when keyed; otherwise Yahoo. Raises if both fail."""
    errors: list[str] = []
    if alpaca_data_configured():
        try:
            rows = alpaca_latest_quotes(symbols)
            if rows:
                return rows, "alpaca"
            errors.append("alpaca returned no quotes")
        except (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, KeyError, json.JSONDecodeError) as err:
            errors.append(f"alpaca: {err}")
    try:
        rows = yahoo_latest_quotes(symbols)
        if rows:
            return rows, "yahoo"
        errors.append("yahoo returned no quotes")
    except (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, KeyError, json.JSONDecodeError) as err:
        errors.append(f"yahoo: {err}")
    raise RuntimeError("; ".join(errors) or "public quotes unavailable")


def fetch_latest_quotes(symbols: list[str]) -> tuple[dict[str, dict[str, Any]], str]:
    from services.market_data.ttl_cache import cached

    key_symbols = tuple(sorted({s.upper() for s in symbols if s}))
    if not key_symbols:
        return {}, "yahoo"
    return cached(("quotes", key_symbols), QUOTES_TTL_SECONDS, lambda: _fetch_latest_quotes_uncached(list(key_symbols)))


def alpaca_bars(symbol: str, timeframe: str = "5Min", limit: int = 100) -> dict[str, Any]:
    sym = symbol.upper().strip() or "SPY"
    payload = _alpaca_get(
        f"/v2/stocks/{sym}/bars",
        {"timeframe": timeframe, "limit": str(limit), "adjustment": "raw", "feed": "iex", "sort": "asc"},
    )
    bars_raw = payload.get("bars") or []
    bars: list[dict[str, Any]] = []
    for row in bars_raw:
        bars.append(
            {
                "ts": row["t"],
                "open": float(row["o"]),
                "high": float(row["h"]),
                "low": float(row["l"]),
                "close": float(row["c"]),
                "volume": int(row.get("v") or 0),
            }
        )
    if not bars:
        raise RuntimeError("alpaca bars empty")
    return {"symbol": sym, "source": "alpaca", "bars": bars}

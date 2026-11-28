"""Public market-data quotes/bars.

Order: Yahoo → Alpaca (when keyed) → Stooq. Never submits orders.
Each row is labeled with its source.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DATA_HOST = (os.environ.get("ALPACA_DATA_BASE_URL") or "https://data.alpaca.markets").rstrip("/")
UA = "stampfill-public-feed/0.1"

_NET_ERR = (HTTPError, URLError, TimeoutError, RuntimeError, OSError, ValueError, KeyError, IndexError, json.JSONDecodeError)


def _clean(value: str | None) -> str:
    return (value or "").strip()


def alpaca_data_configured() -> bool:
    return bool(_clean(os.environ.get("ALPACA_API_KEY")) and _clean(os.environ.get("ALPACA_SECRET_KEY")))


def _get_json(url: str, headers: dict[str, str] | None = None, timeout: float = 8) -> dict[str, Any]:
    req = Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_text(url: str, headers: dict[str, str] | None = None, timeout: float = 8) -> str:
    req = Request(url, headers={"User-Agent": UA, "Accept": "text/csv,text/plain,*/*", **(headers or {})})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _alpaca_get(path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    if not alpaca_data_configured():
        raise RuntimeError("alpaca keys missing")
    query = f"?{urlencode(params)}" if params else ""
    return _get_json(
        f"{DATA_HOST}{path}{query}",
        headers={
            "APCA-API-KEY-ID": _clean(os.environ.get("ALPACA_API_KEY")),
            "APCA-API-SECRET-KEY": _clean(os.environ.get("ALPACA_SECRET_KEY")),
        },
    )


def alpaca_latest_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Return {SYM: {bid, ask, last, as_of, source}} from Alpaca stock quotes/trades."""
    if not symbols:
        return {}
    joined = ",".join(sorted({s.upper() for s in symbols}))
    quotes_payload = _alpaca_get("/v2/stocks/quotes/latest", {"symbols": joined, "feed": "iex"})
    trades_payload: dict[str, Any] = {}
    try:
        trades_payload = _alpaca_get("/v2/stocks/trades/latest", {"symbols": joined, "feed": "iex"})
    except _NET_ERR:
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
    last_err: Exception | None = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{sym}?interval=1m&range=1d&includePrePost=false"
        try:
            payload = _get_json(url)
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
        except _NET_ERR as err:
            last_err = err
            continue
    raise RuntimeError(f"yahoo quote failed for {sym}: {last_err}")


def yahoo_latest_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Return public Yahoo quotes for US symbols. No API key."""
    if not symbols:
        return {}
    out: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for sym in sorted({s.upper() for s in symbols}):
        try:
            out[sym] = _yahoo_chart_quote(sym)
        except _NET_ERR as err:
            errors.append(f"{sym}:{err}")
    if not out:
        raise RuntimeError("yahoo quotes empty: " + "; ".join(errors))
    return out


def _stooq_symbol(symbol: str) -> str:
    sym = symbol.upper().strip()
    if "." in sym:
        return sym.lower()
    return f"{sym.lower()}.us"


def _stooq_quote(symbol: str) -> dict[str, Any]:
    """Latest OHLC quote from Stooq CSV (public; no key)."""
    sym = symbol.upper().strip()
    url = f"https://stooq.com/q/l/?s={_stooq_symbol(sym)}&f=sd2t2ohlcv&h&e=csv"
    text = _get_text(url)
    reader = csv.DictReader(io.StringIO(text))
    row = next(reader, None)
    if not row:
        raise RuntimeError(f"stooq empty for {sym}")
    close_raw = (row.get("Close") or row.get("close") or "").strip()
    if not close_raw or close_raw == "N/A":
        raise RuntimeError(f"stooq price missing for {sym}")
    last = Decimal(close_raw)
    open_raw = (row.get("Open") or row.get("open") or "").strip()
    high_raw = (row.get("High") or row.get("high") or "").strip()
    low_raw = (row.get("Low") or row.get("low") or "").strip()
    try:
        open_px = Decimal(open_raw) if open_raw and open_raw != "N/A" else last
        high = Decimal(high_raw) if high_raw and high_raw != "N/A" else last
        low = Decimal(low_raw) if low_raw and low_raw != "N/A" else last
    except Exception:  # noqa: BLE001
        open_px = high = low = last
    bid = min(last, low) if low > 0 else last
    ask = max(last, high) if high > 0 else last
    if bid <= 0:
        bid = last
    if ask <= 0:
        ask = last
    date_s = (row.get("Date") or row.get("date") or "").strip()
    time_s = (row.get("Time") or row.get("time") or "").strip()
    as_of = None
    if date_s and date_s != "N/A":
        stamp = f"{date_s}T{time_s or '16:00:00'}"
        try:
            as_of = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            as_of = None
    return {
        "bid": bid,
        "ask": ask,
        "last": last,
        "open": open_px,
        "as_of": as_of,
        "source": "stooq",
    }


def stooq_latest_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """Return Stooq quotes for US symbols. No API key."""
    if not symbols:
        return {}
    out: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for sym in sorted({s.upper() for s in symbols}):
        try:
            out[sym] = _stooq_quote(sym)
        except _NET_ERR as err:
            errors.append(f"{sym}:{err}")
    if not out:
        raise RuntimeError("stooq quotes empty: " + "; ".join(errors))
    return out


def _fetch_latest_quotes_uncached(symbols: list[str]) -> tuple[dict[str, dict[str, Any]], str]:
    """Yahoo first, then Alpaca when keyed, then Stooq. Raises if all fail."""
    errors: list[str] = []
    try:
        rows = yahoo_latest_quotes(symbols)
        if rows:
            return rows, "yahoo"
        errors.append("yahoo returned no quotes")
    except _NET_ERR as err:
        errors.append(f"yahoo: {err}")
    if alpaca_data_configured():
        try:
            rows = alpaca_latest_quotes(symbols)
            if rows:
                return rows, "alpaca"
            errors.append("alpaca returned no quotes")
        except _NET_ERR as err:
            errors.append(f"alpaca: {err}")
    try:
        rows = stooq_latest_quotes(symbols)
        if rows:
            return rows, "stooq"
        errors.append("stooq returned no quotes")
    except _NET_ERR as err:
        errors.append(f"stooq: {err}")
    raise RuntimeError("; ".join(errors) or "public quotes unavailable")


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


def stooq_bars(symbol: str, interval: str = "5", limit: int = 100) -> dict[str, Any]:
    """Intraday (or daily) OHLC from Stooq CSV. No API key."""
    sym = symbol.upper().strip()
    if not sym:
        raise RuntimeError("symbol required")
    # i=5 → 5-minute; fall back to daily if intraday is empty.
    last_err: Exception | None = None
    for iv in (interval, "d"):
        url = f"https://stooq.com/q/d/l/?s={_stooq_symbol(sym)}&i={iv}"
        try:
            text = _get_text(url)
            reader = csv.DictReader(io.StringIO(text))
            rows = list(reader)
            if not rows:
                raise RuntimeError(f"stooq bars empty ({iv})")
            bars: list[dict[str, Any]] = []
            for row in rows[-limit:]:
                date_s = (row.get("Date") or row.get("date") or "").strip()
                if not date_s or date_s.upper() == "N/A":
                    continue
                # Intraday stamps look like "2024-06-03 09:30"; daily like "2024-06-03".
                if " " in date_s:
                    ts = datetime.fromisoformat(date_s).replace(tzinfo=timezone.utc).isoformat()
                else:
                    ts = datetime.fromisoformat(f"{date_s}T16:00:00").replace(tzinfo=timezone.utc).isoformat()
                try:
                    o = float(row.get("Open") or row.get("open") or 0)
                    h = float(row.get("High") or row.get("high") or 0)
                    l = float(row.get("Low") or row.get("low") or 0)
                    c = float(row.get("Close") or row.get("close") or 0)
                    v = int(float(row.get("Volume") or row.get("volume") or 0))
                except (TypeError, ValueError):
                    continue
                if c <= 0:
                    continue
                bars.append({"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": v})
            if bars:
                return {"symbol": sym, "source": "stooq", "bars": bars, "interval": iv}
            raise RuntimeError(f"stooq bars unparsable ({iv})")
        except _NET_ERR as err:
            last_err = err
            continue
    raise RuntimeError(f"stooq bars failed for {sym}: {last_err}")


QUOTES_TTL_SECONDS = 8.0


def fetch_latest_quotes(symbols: list[str]) -> tuple[dict[str, dict[str, Any]], str]:
    """Cached Yahoo → Alpaca → Stooq quotes."""
    from services.market_data.ttl_cache import cached

    key_symbols = tuple(sorted({(s or "").strip().upper() for s in symbols if (s or "").strip()}))
    if not key_symbols:
        return {}, "yahoo"
    return cached(("quotes", key_symbols), QUOTES_TTL_SECONDS, lambda: _fetch_latest_quotes_uncached(list(key_symbols)))

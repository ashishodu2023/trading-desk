"""Desk quotes and 1-minute bars.

Prefer a public market-data API (Alpaca when keyed, else Yahoo) for US equity/ETF
bid/ask/last. Fall back to synthetic paper prints only when the public API fails.
Never submits orders.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from database.models import Instrument, MarketBar, MarketQuote
from services.market_data.catalog import CATALOG, Spec
from services.market_data.public_feed import fetch_latest_quotes
from services.market_data.session_clock import ny_session, session_for, session_label
from services.util import D, q_money, q_qty, utcnow

SOURCE_PAPER = "paper_sample"
FEED_DISCLAIMER_LIVE = "Public market data — delayed or IEX; not a guaranteed entitled feed"
FEED_DISCLAIMER_PAPER = "Paper / delayed — not a live entitled feed"
N_BARS = 120

# Back-compat for imports that still expect SOURCE / FEED_DISCLAIMER names.
SOURCE = SOURCE_PAPER
FEED_DISCLAIMER = FEED_DISCLAIMER_PAPER


def anchor_price(symbol: str, ts) -> Decimal:
    spec = CATALOG[symbol]
    wave = Decimal(str(round(math.sin(ts.timestamp() / 3600.0), 6))) * spec.base * Decimal("0.0008")
    return q_money(spec.base + wave)


def _trend(spec: Spec, end_ts, n: int) -> list[Decimal]:
    end = anchor_price(spec.symbol, end_ts)
    step = q_money(spec.base * Decimal("0.00030") * spec.drift)
    if step <= 0:
        step = spec.tick_size
    closes: list[Decimal] = []
    price = end
    for i in range(n):
        closes.append(price)
        wobble = Decimal("0.02") if i % 7 == 0 else Decimal("0")
        price = q_money(price - step - wobble)
    closes.reverse()
    return closes


def _reclaim(spec: Spec, end_ts, n: int) -> list[Decimal]:
    base = anchor_price(spec.symbol, end_ts)
    closes: list[Decimal] = []
    for i in range(n):
        px = base * (Decimal("1.012") - (Decimal(i) / Decimal(n)) * Decimal("0.018"))
        closes.append(q_money(px))
    start = closes[-8]
    for j in range(7):
        closes[-7 + j] = q_money(start + spec.base * Decimal("0.0035") * Decimal(j + 1))
    return closes


def _revert(spec: Spec, end_ts, n: int) -> list[Decimal]:
    base = anchor_price(spec.symbol, end_ts)
    closes: list[Decimal] = []
    for i in range(n):
        phase = math.sin(i / 5.0)
        px = base * (Decimal(1) + D(str(round(phase, 5))) * Decimal("0.008"))
        closes.append(q_money(px))
    for j in range(6):
        closes[-6 + j] = q_money(base * Decimal("0.988") + spec.tick_size * Decimal(j))
    return closes


def _pair_lag(spec: Spec, end_ts, n: int) -> list[Decimal]:
    closes = _trend(spec, end_ts, n)
    for j in range(8):
        closes[-8 + j] = q_money(closes[-8 + j] * (Decimal("1") + Decimal("0.006") * Decimal(j + 1)))
    return closes


def build_closes(symbol: str, end_ts, n: int = N_BARS) -> list[Decimal]:
    spec = CATALOG[symbol]
    if spec.profile == "reclaim":
        return _reclaim(spec, end_ts, n)
    if spec.profile == "revert":
        return _revert(spec, end_ts, n)
    if spec.profile == "pair_lag":
        return _pair_lag(spec, end_ts, n)
    return _trend(spec, end_ts, n)


def _price_clock(now):
    """Hold the synthetic print for 15 seconds so every page marks the same book."""
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % 15), tz=timezone.utc)


def _parse_as_of(raw: object, fallback: datetime) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return fallback
    return fallback


def _write_synthetic_bars(session: Session, instrument: Instrument, spec: Spec, priced_at: datetime, label: str) -> list[Decimal]:
    session.query(MarketBar).filter_by(instrument_id=instrument.id).delete()
    closes = build_closes(instrument.symbol, priced_at)
    minute = priced_at.replace(second=0, microsecond=0)
    start = minute - timedelta(minutes=len(closes) - 1)
    previous = closes[0]
    for index, close in enumerate(closes):
        open_px = previous if index else close
        high = close if close >= open_px else open_px
        low = close if close <= open_px else open_px
        volume = 12_000 + index * 17
        if index >= len(closes) - 3:
            volume *= 4
        session.add(
            MarketBar(
                instrument_id=instrument.id,
                timeframe="1m",
                bar_time=start + timedelta(minutes=index),
                open=open_px,
                high=high,
                low=low,
                close=close,
                volume=volume,
                source=SOURCE_PAPER,
                session_label=label,
            )
        )
        previous = close
    return closes


def refresh_feed(session: Session, now=None) -> dict:
    now = now or utcnow()
    priced_at = _price_clock(now)
    cash_session = ny_session(now)
    instruments = [row for row in session.query(Instrument).order_by(Instrument.symbol).all() if row.symbol in CATALOG]
    public_symbols = [
        row.symbol
        for row in instruments
        if CATALOG[row.symbol].asset_class in {"equity", "etf"}
    ]
    live_quotes: dict[str, dict] = {}
    feed_source = SOURCE_PAPER
    fallback_reason = None
    try:
        live_quotes, feed_source = fetch_latest_quotes(public_symbols)
    except Exception as err:  # noqa: BLE001 — any public API failure falls back to paper
        fallback_reason = str(err)
        live_quotes = {}
        feed_source = SOURCE_PAPER

    quotes: dict[str, MarketQuote] = {}
    used_live = 0
    for instrument in instruments:
        spec = CATALOG[instrument.symbol]
        session_name = session_for(spec.session_calendar, now)
        label = session_label(session_name)
        live = live_quotes.get(instrument.symbol)
        if live is not None:
            used_live += 1
            last = q_money(live["last"])
            bid = q_money(live["bid"])
            ask = q_money(live["ask"])
            if bid <= 0:
                bid = last
            if ask <= 0:
                ask = last
            source = str(live.get("source") or feed_source)
            # Keep synthetic bars for indicators/backtest continuity; quotes are public.
            # Stamp as_of with fetch time so desk staleness uses the refresh, not exchange print age.
            _write_synthetic_bars(session, instrument, spec, priced_at, label)
            quote = MarketQuote(
                instrument_id=instrument.id,
                bid=bid,
                ask=ask,
                last=last,
                bid_size=q_qty("100"),
                ask_size=q_qty("100"),
                source=source,
                session=session_name,
                as_of=now,
                received_at=now,
            )
        else:
            closes = _write_synthetic_bars(session, instrument, spec, priced_at, label)
            last = closes[-1]
            spread = spec.tick_size if spec.tick_size < last else q_money("0.01")
            bid = q_money(last - spread)
            if bid <= 0:
                bid = last
            quote = MarketQuote(
                instrument_id=instrument.id,
                bid=bid,
                ask=last,
                last=last,
                bid_size=q_qty("100"),
                ask_size=q_qty("100"),
                source=SOURCE_PAPER,
                session=session_name,
                as_of=priced_at,
                received_at=now,
            )
        session.add(quote)
        quotes[instrument.symbol] = quote

    session.flush()
    if used_live:
        disclaimer = f"{FEED_DISCLAIMER_LIVE} · source {feed_source}"
        source_label = feed_source
    else:
        disclaimer = FEED_DISCLAIMER_PAPER
        source_label = SOURCE_PAPER
        if fallback_reason:
            disclaimer = f"{FEED_DISCLAIMER_PAPER} · public feed unavailable"
    return {
        "session": cash_session,
        "session_label": session_label(cash_session),
        "source": source_label,
        "disclaimer": disclaimer,
        "quotes": quotes,
        "live_symbols": used_live,
        "fallback_reason": fallback_reason,
    }


def latest_quote(session: Session, instrument_id: int) -> MarketQuote | None:
    return (
        session.query(MarketQuote)
        .filter_by(instrument_id=instrument_id)
        .order_by(MarketQuote.id.desc())
        .first()
    )


def latest_bars(session: Session, instrument_id: int) -> list[MarketBar]:
    return (
        session.query(MarketBar)
        .filter_by(instrument_id=instrument_id)
        .order_by(MarketBar.bar_time.asc())
        .all()
    )

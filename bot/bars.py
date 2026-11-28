"""5-minute bar helpers for Stampfill ORB."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Bar:
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None:
            object.__setattr__(self, "ts", self.ts.replace(tzinfo=ET))
        else:
            object.__setattr__(self, "ts", self.ts.astimezone(ET))


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def session_date(ts: datetime) -> date:
    return ts.astimezone(ET).date()


def in_window(ts: datetime, start: time, end: time) -> bool:
    local = ts.astimezone(ET).time()
    return start <= local < end


def filter_regular_hours(bars: list[Bar], day: date | None = None) -> list[Bar]:
    """Keep RTH bars (09:30–16:00 ET), optionally for one calendar day."""
    out: list[Bar] = []
    for bar in bars:
        local = bar.ts.astimezone(ET)
        if day is not None and local.date() != day:
            continue
        t = local.time()
        if time(9, 30) <= t < time(16, 0):
            out.append(bar)
    return out


def opening_range_bars(bars: list[Bar], start: time, end: time) -> list[Bar]:
    return [bar for bar in bars if in_window(bar.ts, start, end)]


def post_range_bars(bars: list[Bar], end: time, cutoff: time) -> list[Bar]:
    out: list[Bar] = []
    for bar in bars:
        t = bar.ts.astimezone(ET).time()
        if end <= t < cutoff:
            out.append(bar)
    return out


def cumulative_vwap(bars: list[Bar]) -> list[Decimal | None]:
    """Session VWAP after each bar using typical price * volume."""
    cum_pv = Decimal("0")
    cum_v = Decimal("0")
    values: list[Decimal | None] = []
    for bar in bars:
        typical = (bar.high + bar.low + bar.close) / Decimal("3")
        vol = Decimal(bar.volume)
        cum_pv += typical * vol
        cum_v += vol
        values.append((cum_pv / cum_v) if cum_v > 0 else None)
    return values


def synthesize_breakout_day(
    symbol: str = "SPY",
    day: date | None = None,
    base: Decimal = Decimal("100"),
) -> list[Bar]:
    """Offline 5m RTH series with a clear ORB long after 09:45.

    OR high 100.50 / OR low 99.80 so a ~100.70 entry keeps stop inside 0.2%–1.5%.
    """
    day = day or date(2024, 6, 3)  # known weekday
    _ = base
    bars: list[Bar] = []
    or_specs = [
        (time(9, 30), "100.00", "100.30", "99.85", "100.10", 100_000),
        (time(9, 35), "100.10", "100.45", "99.90", "100.35", 110_000),
        (time(9, 40), "100.35", "100.50", "99.80", "100.20", 120_000),
    ]
    for t, o, h, l, c, v in or_specs:
        bars.append(
            Bar(
                datetime.combine(day, t, tzinfo=ET),
                Decimal(o),
                Decimal(h),
                Decimal(l),
                Decimal(c),
                v,
            )
        )

    price = Decimal("100.15")
    t = datetime.combine(day, time(9, 45), tzinfo=ET)
    end = datetime.combine(day, time(16, 0), tzinfo=ET)
    i = 0
    while t < end:
        if t.time() == time(10, 0):
            # Breakout: close above 100.50, volume ≥ 1.3× OR vol (330k)
            o = price
            h = Decimal("100.85")
            l = Decimal("100.20")
            c = Decimal("100.70")
            v = 500_000
            price = c
        elif t.time() < time(10, 0):
            o = price
            h = price + Decimal("0.10")
            l = price - Decimal("0.12")
            c = price + Decimal("0.02")
            v = 80_000
            price = c
        else:
            o = price
            # Grind toward ~1.5R target from entry 100.70 / stop 99.80 → +1.35 = 102.05
            step = Decimal("0.12") if t.time() < time(11, 0) else Decimal("0.03")
            h = price + step
            l = price - Decimal("0.05")
            c = price + step * Decimal("0.8")
            v = 90_000
            price = c
        bars.append(Bar(t, o, h, l, c, v))
        t += timedelta(minutes=5)
        i += 1
        if i > 100:
            break
    _ = symbol
    return bars


def try_yahoo_rth_5m(symbol: str, day: date | None = None) -> tuple[list[Bar] | None, str]:
    """Fetch today's (or given day's) RTH 5m bars from Yahoo if yfinance works."""
    try:
        import yfinance as yf  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        return None, f"yfinance unavailable ({exc})"

    try:
        ticker = yf.Ticker(symbol)
        frame = ticker.history(period="5d", interval="5m", auto_adjust=False)
    except Exception as exc:  # pragma: no cover
        return None, f"yahoo fetch failed ({exc})"

    if frame is None or frame.empty:
        return None, "yahoo returned no bars"

    target = day or datetime.now(tz=ET).date()
    bars: list[Bar] = []
    for idx, row in frame.iterrows():
        ts = idx.to_pydatetime() if hasattr(idx, "to_pydatetime") else idx
        if not isinstance(ts, datetime):
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ET)
        else:
            ts = ts.astimezone(ET)
        if ts.date() != target:
            continue
        if not (time(9, 30) <= ts.time() < time(16, 0)):
            continue
        bars.append(
            Bar(
                ts=ts,
                open=Decimal(str(row["Open"])),
                high=Decimal(str(row["High"])),
                low=Decimal(str(row["Low"])),
                close=Decimal(str(row["Close"])),
                volume=int(row["Volume"] or 0),
            )
        )
    if not bars:
        return None, f"no RTH 5m bars for {symbol} on {target.isoformat()}"
    return bars, "yahoo"

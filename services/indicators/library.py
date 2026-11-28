"""SMA, EMA, VWAP, ADX, RSI, MACD, stochastic RSI, ATR, Bollinger, OBV, relative volume.

Live signals and the backtest replay both call these functions. There is no second copy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from services.util import D


@dataclass(frozen=True)
class Bar:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


def sma(values: list[Decimal], period: int) -> Decimal | None:
    if period <= 0 or len(values) < period:
        return None
    window = values[-period:]
    return sum(window, Decimal("0")) / Decimal(period)


def ema_series(values: list[Decimal], period: int) -> list[Decimal]:
    if period <= 0 or not values:
        return []
    k = Decimal(2) / Decimal(period + 1)
    current = values[0]
    out = [current]
    for price in values[1:]:
        current = price * k + current * (Decimal(1) - k)
        out.append(current)
    return out


def ema(values: list[Decimal], period: int) -> Decimal | None:
    if len(values) < period:
        return None
    series = ema_series(values, period)
    return series[-1] if series else None


def vwap(bars: list[Bar]) -> Decimal | None:
    total_v = Decimal("0")
    total_pv = Decimal("0")
    for bar in bars:
        typical = (bar.high + bar.low + bar.close) / Decimal(3)
        total_pv += typical * bar.volume
        total_v += bar.volume
    if total_v <= 0:
        return None
    return total_pv / total_v


def _wilder(values: list[Decimal], period: int) -> list[Decimal]:
    if len(values) < period:
        return []
    avg = sum(values[:period], Decimal("0")) / Decimal(period)
    out = [avg]
    for value in values[period:]:
        avg = (avg * Decimal(period - 1) + value) / Decimal(period)
        out.append(avg)
    return out


def rsi(values: list[Decimal], period: int = 14) -> Decimal | None:
    if len(values) < period + 1:
        return None
    gains: list[Decimal] = []
    losses: list[Decimal] = []
    for prev, cur in zip(values, values[1:]):
        delta = cur - prev
        gains.append(delta if delta > 0 else Decimal("0"))
        losses.append(-delta if delta < 0 else Decimal("0"))
    avg_gain = _wilder(gains, period)
    avg_loss = _wilder(losses, period)
    if not avg_gain or not avg_loss:
        return None
    loss = avg_loss[-1]
    if loss == 0:
        return Decimal("100")
    rs = avg_gain[-1] / loss
    return Decimal("100") - (Decimal("100") / (Decimal(1) + rs))


def macd(
    values: list[Decimal], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[Decimal, Decimal, Decimal] | None:
    if len(values) < slow + signal:
        return None
    fast_line = ema_series(values, fast)
    slow_line = ema_series(values, slow)
    macd_line = [f - s for f, s in zip(fast_line, slow_line)]
    signal_line = ema_series(macd_line, signal)
    if not signal_line:
        return None
    macd_value = macd_line[-1]
    signal_value = signal_line[-1]
    return macd_value, signal_value, macd_value - signal_value


def stochastic_rsi(values: list[Decimal], rsi_period: int = 14, stoch_period: int = 14) -> Decimal | None:
    series: list[Decimal] = []
    for end in range(rsi_period + 1, len(values) + 1):
        value = rsi(values[:end], rsi_period)
        if value is not None:
            series.append(value)
    if len(series) < stoch_period:
        return None
    window = series[-stoch_period:]
    low = min(window)
    high = max(window)
    if high == low:
        return Decimal("0.5")
    return (window[-1] - low) / (high - low)


def atr(bars: list[Bar], period: int = 14) -> Decimal | None:
    if len(bars) < period + 1:
        return None
    true_ranges: list[Decimal] = []
    for prev, cur in zip(bars, bars[1:]):
        true_ranges.append(
            max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        )
    smoothed = _wilder(true_ranges, period)
    return smoothed[-1] if smoothed else None


def _sqrt(value: Decimal) -> Decimal:
    if value <= 0:
        return Decimal("0")
    return D(str(math.sqrt(float(value))))


def bollinger(values: list[Decimal], period: int = 20, width: Decimal = Decimal("2")) -> tuple[Decimal, Decimal, Decimal] | None:
    if len(values) < period:
        return None
    window = values[-period:]
    mid = sum(window, Decimal("0")) / Decimal(period)
    var = sum((value - mid) ** 2 for value in window) / Decimal(period)
    std = _sqrt(var)
    return mid, mid + width * std, mid - width * std


def obv(bars: list[Bar]) -> Decimal | None:
    if len(bars) < 2:
        return None
    total = Decimal("0")
    for prev, cur in zip(bars, bars[1:]):
        if cur.close > prev.close:
            total += cur.volume
        elif cur.close < prev.close:
            total -= cur.volume
    return total


def relative_volume(volumes: list[Decimal], lookback: int = 20) -> Decimal | None:
    if len(volumes) < lookback + 1:
        return None
    base = volumes[-lookback - 1 : -1]
    avg = sum(base, Decimal("0")) / Decimal(lookback)
    if avg <= 0:
        return None
    return volumes[-1] / avg


def adx(bars: list[Bar], period: int = 14) -> Decimal | None:
    if len(bars) < period * 2:
        return None
    true_ranges: list[Decimal] = []
    plus_dm: list[Decimal] = []
    minus_dm: list[Decimal] = []
    for prev, cur in zip(bars, bars[1:]):
        up = cur.high - prev.high
        down = prev.low - cur.low
        plus_dm.append(up if up > down and up > 0 else Decimal("0"))
        minus_dm.append(down if down > up and down > 0 else Decimal("0"))
        true_ranges.append(max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close)))
    atrs = _wilder(true_ranges, period)
    plus_s = _wilder(plus_dm, period)
    minus_s = _wilder(minus_dm, period)
    if not atrs:
        return None
    dx: list[Decimal] = []
    for plus, minus, tr in zip(plus_s, minus_s, atrs):
        if tr == 0:
            dx.append(Decimal("0"))
            continue
        pdi = Decimal(100) * plus / tr
        mdi = Decimal(100) * minus / tr
        denom = pdi + mdi
        dx.append(Decimal(100) * abs(pdi - mdi) / denom if denom else Decimal("0"))
    if len(dx) < period:
        return dx[-1] if dx else None
    return sum(dx[-period:], Decimal("0")) / Decimal(period)


def snapshot(bars: list[Bar]) -> dict[str, str | None]:
    closes = [bar.close for bar in bars]
    volumes = [bar.volume for bar in bars]
    macd_value = macd(closes)
    bands = bollinger(closes)
    return {
        "sma_20": _fmt(sma(closes, 20)),
        "ema_9": _fmt(ema(closes, 9)),
        "ema_21": _fmt(ema(closes, 21)),
        "vwap": _fmt(vwap(bars)),
        "adx_14": _fmt(adx(bars, 14)),
        "rsi_14": _fmt(rsi(closes, 14)),
        "macd": None if macd_value is None else _fmt(macd_value[0]),
        "macd_signal": None if macd_value is None else _fmt(macd_value[1]),
        "macd_hist": None if macd_value is None else _fmt(macd_value[2]),
        "stoch_rsi": _fmt(stochastic_rsi(closes)),
        "atr_14": _fmt(atr(bars, 14)),
        "bollinger_mid": None if bands is None else _fmt(bands[0]),
        "bollinger_upper": None if bands is None else _fmt(bands[1]),
        "bollinger_lower": None if bands is None else _fmt(bands[2]),
        "obv": _fmt(obv(bars)),
        "relative_volume": _fmt(relative_volume(volumes, 20)),
    }


def _fmt(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")

"""Initial strategy library. Every function returns an idea or nothing. None of them place orders."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from services.indicators.library import Bar, ema, macd, relative_volume, rsi, sma, vwap
from services.util import q_money

IdeaEvidence = dict


@dataclass(frozen=True)
class Idea:
    side: str
    stop_distance: Decimal
    rationale: str
    indicators: dict
    evidence: list[IdeaEvidence] = field(default_factory=list)


def _long(stop_distance: Decimal, rationale: str, indicators: dict, evidence: list[dict]) -> Idea | None:
    if stop_distance <= 0:
        return None
    return Idea("BUY", stop_distance, rationale, indicators, evidence)


def _closes(bars: list[Bar]) -> list[Decimal]:
    return [bar.close for bar in bars]


def opening_range_breakout(bars: list[Bar], config: dict) -> Idea | None:
    window = int(config.get("range_bars", 15))
    if len(bars) < window + 2:
        return None
    opening = bars[:window]
    hi = max(bar.high for bar in opening)
    lo = min(bar.low for bar in opening)
    last = bars[-1].close
    if last <= hi:
        return None
    return _long(
        max(last - lo, last * Decimal("0.003")),
        f"Close {q_money(last)} broke the {window}-bar opening range high {q_money(hi)}.",
        {"opening_high": format(q_money(hi), "f"), "opening_low": format(q_money(lo), "f")},
        [{"source": "bar_range:opening", "high": format(hi, "f"), "low": format(lo, "f")}],
    )


def vwap_reclaim(bars: list[Bar], config: dict) -> Idea | None:
    if len(bars) < 30:
        return None
    last = bars[-1].close
    current = vwap(bars)
    prior = vwap(bars[:-5])
    if current is None or prior is None:
        return None
    was_below = bars[-6].close < prior
    reclaimed = last > current and was_below
    if not reclaimed:
        return None
    return _long(
        max(last - current, last * Decimal("0.002")),
        f"Price reclaimed VWAP {q_money(current)} after trading below it.",
        {"vwap": format(q_money(current), "f")},
        [{"source": "indicator:vwap", "value": format(current, "f")}],
    )


def vwap_mean_reversion(bars: list[Bar], config: dict) -> Idea | None:
    if len(bars) < 30:
        return None
    value = vwap(bars)
    if value is None:
        return None
    last = bars[-1].close
    stretch = (value - last) / value if value else Decimal("0")
    if stretch < Decimal(str(config.get("stretch", "0.004"))):
        return None
    return _long(
        max(value - last, last * Decimal("0.002")),
        f"Price {q_money(last)} is stretched below VWAP {q_money(value)}. Long the reversion.",
        {"vwap": format(q_money(value), "f"), "stretch": format(stretch, "f")},
        [{"source": "indicator:vwap", "value": format(value, "f")}],
    )


def ema_trend(bars: list[Bar], config: dict) -> Idea | None:
    fast_n = int(config.get("fast_period", 9))
    slow_n = int(config.get("slow_period", 21))
    closes = _closes(bars)
    fast = ema(closes, fast_n)
    slow = ema(closes, slow_n)
    if fast is None or slow is None or fast <= slow or closes[-1] < fast:
        return None
    stop_pct = Decimal(str(config.get("stop_pct", "0.0035")))
    return _long(
        max(closes[-1] * stop_pct, Decimal("0.01")),
        f"EMA({fast_n}) {q_money(fast)} is above EMA({slow_n}) {q_money(slow)} and price holds above the fast average.",
        {"fast_ema": format(q_money(fast), "f"), "slow_ema": format(q_money(slow), "f")},
        [
            {"source": f"indicator:ema_{fast_n}", "value": format(fast, "f")},
            {"source": f"indicator:ema_{slow_n}", "value": format(slow, "f")},
        ],
    )


def rsi_reversal(bars: list[Bar], config: dict) -> Idea | None:
    closes = _closes(bars)
    period = int(config.get("rsi_period", 14))
    if len(closes) < period + 8:
        return None
    now = rsi(closes, period)
    prior = rsi(closes[:-3], period)
    if now is None or prior is None:
        return None
    if not (prior < Decimal("40") and now > prior):
        return None
    return _long(
        max(closes[-1] * Decimal("0.004"), Decimal("0.0001")),
        f"RSI({period}) turned up from {q_money(prior)} to {q_money(now)}.",
        {"rsi": format(q_money(now), "f"), "rsi_prior": format(q_money(prior), "f")},
        [{"source": "indicator:rsi", "value": format(now, "f"), "prior": format(prior, "f")}],
    )


def macd_momentum(bars: list[Bar], config: dict) -> Idea | None:
    reading = macd(_closes(bars))
    if reading is None:
        return None
    line, signal, hist = reading
    if hist <= 0 or line <= signal:
        return None
    last = bars[-1].close
    return _long(
        max(last * Decimal("0.0035"), Decimal("0.0001")),
        f"MACD histogram is positive ({q_money(hist)}) and the line is above the signal.",
        {"macd": format(line, "f"), "macd_signal": format(signal, "f"), "macd_hist": format(hist, "f")},
        [{"source": "indicator:macd", "histogram": format(hist, "f")}],
    )


def relative_volume_break(bars: list[Bar], config: dict) -> Idea | None:
    lookback = int(config.get("rvol_lookback", 20))
    rvol = relative_volume([bar.volume for bar in bars], lookback)
    if rvol is None or rvol < Decimal(str(config.get("rvol_min", "1.8"))):
        return None
    closes = _closes(bars)
    baseline = sma(closes[:-1], 20)
    if baseline is None or closes[-1] <= baseline:
        return None
    return _long(
        max(closes[-1] - baseline, closes[-1] * Decimal("0.002")),
        f"Relative volume {q_money(rvol)} accompanies a close above the 20-bar average.",
        {"relative_volume": format(q_money(rvol), "f")},
        [{"source": "indicator:relative_volume", "value": format(rvol, "f")}],
    )


def momentum(bars: list[Bar], config: dict) -> Idea | None:
    lookback = int(config.get("lookback", 20))
    closes = _closes(bars)
    if len(closes) < lookback + 1:
        return None
    change = (closes[-1] - closes[-lookback]) / closes[-lookback]
    if change <= Decimal(str(config.get("min_return", "0.004"))):
        return None
    return _long(
        max(closes[-1] * Decimal("0.0035"), Decimal("0.0001")),
        f"{lookback}-bar return is {q_money(change * 100)} percent.",
        {"return": format(change, "f")},
        [{"source": f"bar_return:{lookback}", "value": format(change, "f")}],
    )


def support_resistance(bars: list[Bar], config: dict) -> Idea | None:
    lookback = int(config.get("lookback", 20))
    if len(bars) < lookback + 2:
        return None
    prior = bars[-(lookback + 1) : -1]
    resistance = max(bar.high for bar in prior)
    support = min(bar.low for bar in prior)
    last = bars[-1].close
    if last <= resistance:
        return None
    return _long(
        max(last - support, last * Decimal("0.003")),
        f"Close {q_money(last)} cleared resistance {q_money(resistance)}.",
        {"resistance": format(q_money(resistance), "f"), "support": format(q_money(support), "f")},
        [{"source": "swing:resistance", "value": format(resistance, "f")}],
    )


def relative_strength(bars: list[Bar], config: dict, benchmark: list[Bar] | None) -> Idea | None:
    lookback = int(config.get("lookback", 20))
    if benchmark is None or len(bars) < lookback + 1 or len(benchmark) < lookback + 1:
        return None
    symbol_ret = (bars[-1].close - bars[-lookback].close) / bars[-lookback].close
    bench_ret = (benchmark[-1].close - benchmark[-lookback].close) / benchmark[-lookback].close
    if symbol_ret <= bench_ret:
        return None
    return _long(
        max(bars[-1].close * Decimal("0.0035"), Decimal("0.0001")),
        f"Return {q_money(symbol_ret * 100)} percent beat the benchmark {q_money(bench_ret * 100)} percent.",
        {"symbol_return": format(symbol_ret, "f"), "benchmark_return": format(bench_ret, "f")},
        [
            {"source": "return:symbol", "value": format(symbol_ret, "f")},
            {"source": "return:benchmark", "value": format(bench_ret, "f")},
        ],
    )


def pairs(bars: list[Bar], config: dict, other: list[Bar] | None) -> Idea | None:
    lookback = int(config.get("lookback", 30))
    if other is None or len(bars) < lookback or len(other) < lookback:
        return None
    ratios = [left.close / right.close for left, right in zip(bars[-lookback:], other[-lookback:]) if right.close]
    if len(ratios) < lookback:
        return None
    mean = sum(ratios, Decimal("0")) / Decimal(len(ratios))
    var = sum((ratio - mean) ** 2 for ratio in ratios) / Decimal(len(ratios))
    std = Decimal(str(math_sqrt(var)))
    if std <= 0:
        return None
    z = (ratios[-1] - mean) / std
    # Positive z means the primary leg is rich. Buy the other leg (cheap) only when we are
    # evaluating the cheap symbol. The runner calls this with the cheap symbol first.
    if z > Decimal("-1.0"):
        return None
    last = bars[-1].close
    return _long(
        max(last * Decimal("0.004"), Decimal("0.0001")),
        f"Pair z-score {q_money(z)} says this leg is cheap versus its partner.",
        {"zscore": format(z, "f"), "ratio": format(ratios[-1], "f")},
        [{"source": "pair:zscore", "value": format(z, "f")}],
    )


def math_sqrt(value: Decimal) -> float:
    import math

    return math.sqrt(float(value)) if value > 0 else 0.0


def multi_timeframe(bars: list[Bar], config: dict) -> Idea | None:
    if len(bars) < 40:
        return None
    closes = _closes(bars)
    fast = ema(closes, int(config.get("fast_period", 9)))
    slow = ema(closes, int(config.get("slow_period", 21)))
    higher: list[Bar] = []
    chunk: list[Bar] = []
    for bar in bars:
        chunk.append(bar)
        if len(chunk) == 5:
            higher.append(
                Bar(
                    open=chunk[0].open,
                    high=max(item.high for item in chunk),
                    low=min(item.low for item in chunk),
                    close=chunk[-1].close,
                    volume=sum((item.volume for item in chunk), Decimal("0")),
                )
            )
            chunk = []
    high_closes = [bar.close for bar in higher]
    fast_h = ema(high_closes, 5)
    slow_h = ema(high_closes, 8)
    if None in {fast, slow, fast_h, slow_h}:
        return None
    if fast <= slow or fast_h <= slow_h:
        return None
    return _long(
        max(closes[-1] * Decimal("0.0035"), Decimal("0.0001")),
        "The 1-minute EMA trend and the 5-minute confirmation EMA trend agree.",
        {"ema_fast": format(fast, "f"), "htf_fast": format(fast_h, "f")},
        [
            {"source": "indicator:ema_1m", "fast": format(fast, "f"), "slow": format(slow, "f")},
            {"source": "indicator:ema_5m", "fast": format(fast_h, "f"), "slow": format(slow_h, "f")},
        ],
    )


EVALUATORS = {
    "orb": lambda bars, config, _bench, _other: opening_range_breakout(bars, config),
    "vwap_reclaim": lambda bars, config, _bench, _other: vwap_reclaim(bars, config),
    "vwap_mean_reversion": lambda bars, config, _bench, _other: vwap_mean_reversion(bars, config),
    "ema_trend": lambda bars, config, _bench, _other: ema_trend(bars, config),
    "rsi_reversal": lambda bars, config, _bench, _other: rsi_reversal(bars, config),
    "macd_momentum": lambda bars, config, _bench, _other: macd_momentum(bars, config),
    "relative_volume": lambda bars, config, _bench, _other: relative_volume_break(bars, config),
    "momentum": lambda bars, config, _bench, _other: momentum(bars, config),
    "support_resistance": lambda bars, config, _bench, _other: support_resistance(bars, config),
    "relative_strength": lambda bars, config, bench, _other: relative_strength(bars, config, bench),
    "pairs": lambda bars, config, _bench, other: pairs(bars, config, other),
    "multi_timeframe": lambda bars, config, _bench, _other: multi_timeframe(bars, config),
}


def evaluate_strategy(
    key: str,
    bars: list[Bar],
    config: dict,
    benchmark: list[Bar] | None = None,
    other: list[Bar] | None = None,
) -> Idea | None:
    evaluator = EVALUATORS.get(key)
    if evaluator is None:
        return None
    return evaluator(bars, config, benchmark, other)

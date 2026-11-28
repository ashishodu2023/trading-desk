"""Opening-range breakout signal rules for Stampfill."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from typing import Any

from bot.bars import (
    Bar,
    cumulative_vwap,
    opening_range_bars,
    parse_hhmm,
    post_range_bars,
)


@dataclass(frozen=True)
class OrbSignal:
    symbol: str
    entry_ts: object
    entry_price: Decimal
    stop: Decimal
    target: Decimal
    or_high: Decimal
    or_low: Decimal
    or_volume: int
    bar_volume: int
    vwap: Decimal
    stop_pct: Decimal
    rationale: str


@dataclass(frozen=True)
class SignalReject:
    reason: str


def evaluate_orb(
    symbol: str,
    bars: list[Bar],
    config: dict[str, Any],
) -> OrbSignal | SignalReject:
    """Find the first valid long ORB after the opening range.

    Rules:
    - OR high/low from 09:30–09:45 ET
    - First later bar that closes above OR high, above VWAP, and ≥ 1.3× OR volume
    - Stop = OR low; target = entry + 1.5 × (entry − stop)
    - Stop distance must be 0.2%–1.5% of entry price
    - No new entries at/after cutoff (default 15:00)
    """
    if not bars:
        return SignalReject("no bars")

    or_cfg = config.get("opening_range", {})
    entry_cfg = config.get("entry", {})
    exit_cfg = config.get("exit", {})

    start = parse_hhmm(or_cfg.get("start", "09:30"))
    end = parse_hhmm(or_cfg.get("end", "09:45"))
    cutoff = parse_hhmm(entry_cfg.get("cutoff", "15:00"))
    min_vol_mult = Decimal(str(entry_cfg.get("min_volume_vs_or", 1.3)))
    reward_r = Decimal(str(exit_cfg.get("reward_r", 1.5)))
    stop_pct_min = Decimal(str(exit_cfg.get("stop_pct_min", 0.002)))
    stop_pct_max = Decimal(str(exit_cfg.get("stop_pct_max", 0.015)))

    or_bars = opening_range_bars(bars, start, end)
    if len(or_bars) < 1:
        return SignalReject("opening range incomplete")

    or_high = max(bar.high for bar in or_bars)
    or_low = min(bar.low for bar in or_bars)
    or_volume = sum(bar.volume for bar in or_bars)
    if or_volume <= 0:
        return SignalReject("opening range volume is zero")

    # VWAP is cumulative across the full RTH series in order
    ordered = sorted(bars, key=lambda b: b.ts)
    vwaps = cumulative_vwap(ordered)
    vwap_by_ts = {bar.ts: vw for bar, vw in zip(ordered, vwaps)}

    candidates = post_range_bars(ordered, end, cutoff)
    for bar in candidates:
        vwap = vwap_by_ts.get(bar.ts)
        if vwap is None:
            continue
        if bar.close <= or_high:
            continue
        if bar.close <= vwap:
            continue
        if Decimal(bar.volume) < min_vol_mult * Decimal(or_volume):
            continue

        entry = bar.close
        stop = or_low
        stop_dist = entry - stop
        if stop_dist <= 0:
            return SignalReject("stop is not below entry")
        stop_pct = stop_dist / entry
        if stop_pct < stop_pct_min or stop_pct > stop_pct_max:
            return SignalReject(
                f"stop {stop_pct:.4%} outside band {stop_pct_min:.2%}–{stop_pct_max:.2%}"
            )
        target = entry + reward_r * stop_dist
        return OrbSignal(
            symbol=symbol,
            entry_ts=bar.ts,
            entry_price=entry,
            stop=stop,
            target=target,
            or_high=or_high,
            or_low=or_low,
            or_volume=or_volume,
            bar_volume=bar.volume,
            vwap=vwap,
            stop_pct=stop_pct,
            rationale=(
                f"{symbol} closed {entry} above OR high {or_high}, "
                f"above VWAP {vwap:.4f}, volume {bar.volume} ≥ {min_vol_mult}× OR vol {or_volume}"
            ),
        )

    return SignalReject("no qualifying breakout bar before entry cutoff")


def after_entry_cutoff(bar_time: time, config: dict[str, Any]) -> bool:
    cutoff = parse_hhmm(config.get("entry", {}).get("cutoff", "15:00"))
    return bar_time >= cutoff

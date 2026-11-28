"""ORB signal rule tests for Daymark."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from bot.bars import Bar, synthesize_breakout_day
from bot.config import load_strategy
from bot.signal import SignalReject, evaluate_orb

ET = ZoneInfo("America/New_York")


def _bar(day: date, t: time, o: str, h: str, l: str, c: str, v: int) -> Bar:
    return Bar(
        datetime.combine(day, t, tzinfo=ET),
        Decimal(o),
        Decimal(h),
        Decimal(l),
        Decimal(c),
        v,
    )


def test_demo_series_produces_breakout():
    config = load_strategy()
    bars = synthesize_breakout_day("DEMO")
    signal = evaluate_orb("DEMO", bars, config)
    assert not isinstance(signal, SignalReject)
    assert signal.entry_price > signal.or_high
    assert signal.entry_price > signal.vwap
    assert signal.bar_volume >= int(Decimal("1.3") * signal.or_volume)
    assert signal.stop == signal.or_low
    stop_dist = signal.entry_price - signal.stop
    assert signal.target == signal.entry_price + Decimal("1.5") * stop_dist
    assert Decimal("0.002") <= signal.stop_pct <= Decimal("0.015")


def test_rejects_when_close_not_above_or_high():
    config = load_strategy()
    day = date(2024, 6, 3)
    bars = [
        _bar(day, time(9, 30), "100", "101", "99.5", "100.5", 100_000),
        _bar(day, time(9, 35), "100.5", "101", "99.8", "100.8", 100_000),
        _bar(day, time(9, 40), "100.8", "101.2", "99.6", "100.9", 100_000),
        _bar(day, time(10, 0), "100.9", "101.1", "100.5", "101.0", 500_000),
    ]
    result = evaluate_orb("TEST", bars, config)
    assert isinstance(result, SignalReject)


def test_rejects_stop_outside_band():
    config = load_strategy()
    day = date(2024, 6, 3)
    # Wide OR (~5%) so breakout stop fails the 1.5% max band
    bars = [
        _bar(day, time(9, 30), "100", "100.5", "95", "100", 100_000),
        _bar(day, time(9, 35), "100", "100.8", "95.2", "100.2", 100_000),
        _bar(day, time(9, 40), "100.2", "101", "95", "100.5", 100_000),
        _bar(day, time(10, 0), "100.5", "102", "100.4", "101.5", 500_000),
    ]
    result = evaluate_orb("WIDE", bars, config)
    assert isinstance(result, SignalReject)
    assert "outside band" in result.reason


def test_no_entries_at_or_after_cutoff():
    config = load_strategy()
    day = date(2024, 6, 3)
    bars = [
        _bar(day, time(9, 30), "100", "100.5", "99.5", "100.2", 100_000),
        _bar(day, time(9, 35), "100.2", "100.7", "99.6", "100.4", 100_000),
        _bar(day, time(9, 40), "100.4", "100.8", "99.4", "100.3", 100_000),
        # First breakout only at/after 15:00 — should be ignored
        _bar(day, time(15, 0), "100.3", "101.6", "100.2", "101.4", 500_000),
    ]
    result = evaluate_orb("LATE", bars, config)
    assert isinstance(result, SignalReject)
    assert "no qualifying" in result.reason


def test_requires_volume_multiple():
    config = load_strategy()
    day = date(2024, 6, 3)
    bars = [
        _bar(day, time(9, 30), "100", "100.5", "99.5", "100.2", 100_000),
        _bar(day, time(9, 35), "100.2", "100.7", "99.6", "100.4", 100_000),
        _bar(day, time(9, 40), "100.4", "100.8", "99.4", "100.3", 100_000),
        # Close above OR high + VWAP-ish but weak volume
        _bar(day, time(10, 0), "100.3", "101.6", "100.2", "101.4", 50_000),
    ]
    result = evaluate_orb("QUIET", bars, config)
    assert isinstance(result, SignalReject)

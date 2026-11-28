"""Paper session helpers — never places broker orders."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from bot.bars import Bar, synthesize_breakout_day, try_yahoo_rth_5m
from bot.journal import append_event
from bot.risk import PortfolioState, evaluate_entry
from bot.signal import OrbSignal, SignalReject, evaluate_orb


@dataclass
class PaperFill:
    symbol: str
    shares: int
    entry: Decimal
    stop: Decimal
    target: Decimal
    rationale: str


def run_symbol(
    symbol: str,
    bars: list[Bar],
    equity: Decimal,
    config: dict[str, Any],
    state: PortfolioState | None = None,
) -> dict[str, Any]:
    state = state or PortfolioState(equity=equity)
    signal = evaluate_orb(symbol, bars, config)
    if isinstance(signal, SignalReject):
        return {"symbol": symbol, "status": "no_signal", "reason": signal.reason}

    decision = evaluate_entry(symbol, signal.entry_price, signal.stop, state, config)
    if not decision.ok:
        return {
            "symbol": symbol,
            "status": "blocked",
            "reason": decision.reason,
            "signal": _signal_dict(signal),
        }

    fill = PaperFill(
        symbol=symbol,
        shares=decision.shares,
        entry=signal.entry_price,
        stop=signal.stop,
        target=signal.target,
        rationale=signal.rationale,
    )
    state.open_names.append(symbol)
    state.new_entries_today += 1
    return {
        "symbol": symbol,
        "status": "paper_entry",
        "fill": asdict(fill),
        "risk": {
            "shares": decision.shares,
            "notional": str(decision.notional),
            "risk_dollars": str(decision.risk_dollars),
        },
        "signal": _signal_dict(signal),
        "note": "paper only — no broker order placed",
    }


def _signal_dict(signal: OrbSignal) -> dict[str, Any]:
    return {
        "entry_ts": str(signal.entry_ts),
        "entry_price": str(signal.entry_price),
        "stop": str(signal.stop),
        "target": str(signal.target),
        "or_high": str(signal.or_high),
        "or_low": str(signal.or_low),
        "or_volume": signal.or_volume,
        "bar_volume": signal.bar_volume,
        "vwap": str(signal.vwap),
        "stop_pct": f"{signal.stop_pct:.4%}",
        "rationale": signal.rationale,
    }


def demo_session(equity: Decimal, config: dict[str, Any]) -> dict[str, Any]:
    bars = synthesize_breakout_day("DEMO")
    state = PortfolioState(equity=equity)
    result = run_symbol("DEMO", bars, equity, config, state)
    append_event({"cmd": "demo", "result": result, "mode": config.get("mode", "paper")})
    return {
        "mode": config.get("mode", "paper"),
        "source": "offline_demo",
        "equity": str(equity),
        "results": [result],
        "pdt_note": _pdt_note(config),
    }


def scan_session(equity: Decimal, config: dict[str, Any]) -> dict[str, Any]:
    universe = list(config.get("universe", ["SPY", "QQQ"]))
    state = PortfolioState(equity=equity)
    results: list[dict[str, Any]] = []
    source = "yahoo"
    fallback_reason = ""

    for symbol in universe:
        bars, src = try_yahoo_rth_5m(symbol)
        if bars is None:
            source = "offline_fallback"
            fallback_reason = src
            bars = synthesize_breakout_day(symbol)
            # Only demo one synthetic name when offline so risk caps stay meaningful
            result = run_symbol(symbol, bars, equity, config, state)
            results.append({**result, "data_source": f"offline_fallback ({src})"})
            break
        result = run_symbol(symbol, bars, equity, config, state)
        results.append({**result, "data_source": "yahoo"})

    payload = {
        "mode": config.get("mode", "paper"),
        "source": source,
        "equity": str(equity),
        "results": results,
        "pdt_note": _pdt_note(config),
    }
    if fallback_reason:
        payload["fallback_reason"] = (
            f"Yahoo unavailable or empty — using offline breakout sample. ({fallback_reason})"
        )
    append_event({"cmd": "scan", "result": payload})
    return payload


def _pdt_note(config: dict[str, Any]) -> str:
    pdt = config.get("pdt", {})
    if pdt.get("exempt") or pdt.get("pdt_exempt"):
        return "PDT exempt flag is set — only use if the account is at or above $25,000."
    max_rt = pdt.get("max_round_trips", 3)
    days = pdt.get("lookback_business_days", 5)
    return (
        f"Same-day flatten counts as a day trade. Default cap is {max_rt} round trips "
        f"over {days} business days so smaller accounts stay under the PDT rule."
    )

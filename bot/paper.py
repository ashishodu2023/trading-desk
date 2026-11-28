"""Paper session helpers — ORB signals become desk proposals; never auto-live."""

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
        "stop_pct": str(signal.stop_pct),
        "stop_pct_display": f"{signal.stop_pct:.4%}",
        "rationale": signal.rationale,
    }


def _try_propose(
    symbol: str,
    signal: OrbSignal,
    decision_shares: int,
    config: dict[str, Any],
) -> dict[str, Any] | None:
    """Push the ORB idea into the approval desk when the local DB is available."""
    try:
        from apps.backend.app.config import get_settings
        from database.seed import seed
        from database.session import configure, init_db, session_scope
        from services.orb_bridge.propose import propose_orb_to_desk

        # Re-bind to current DATABASE_URL (tests/monkeypatch may change it).
        configure(get_settings().database_url)
        init_db()
        with session_scope() as session:
            seed(session)
            return propose_orb_to_desk(
                session,
                symbol=symbol,
                entry_price=signal.entry_price,
                stop=signal.stop,
                target=signal.target,
                stop_pct=signal.stop_pct,
                reward_r=Decimal(str(config.get("exit", {}).get("reward_r", "1.5"))),
                rationale=signal.rationale,
                indicators=_signal_dict(signal),
                orb_shares=decision_shares,
            )
    except Exception as exc:  # pragma: no cover — desk optional for pure CLI smoke
        return {
            "ok": False,
            "status": "desk_unavailable",
            "message": f"Could not reach approval desk: {exc}",
            "live_trading": False,
        }


def run_symbol(
    symbol: str,
    bars: list[Bar],
    equity: Decimal,
    config: dict[str, Any],
    state: PortfolioState | None = None,
    *,
    propose: bool = True,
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
    base = {
        "symbol": symbol,
        "fill": asdict(fill),
        "risk": {
            "shares": decision.shares,
            "notional": str(decision.notional),
            "risk_dollars": str(decision.risk_dollars),
        },
        "signal": _signal_dict(signal),
        "note": "paper only — no broker order placed; live trading off",
        "live_trading": False,
    }

    if not propose:
        # Preview-only path used by the bridge before it creates the desk proposal.
        return {**base, "status": "signal_ready"}

    desk = _try_propose(symbol, signal, decision.shares, config)
    if desk and desk.get("proposal_id"):
        state.open_names.append(symbol)
        state.new_entries_today += 1
        return {
            **base,
            "status": "proposed",
            "proposal": desk,
            "note": (
                "ORB signal became a Stampfill approval-desk proposal. "
                "Approve it in the React desk to paper-fill. No order was placed yet."
            ),
        }

    # Desk unavailable — keep a paper preview, still no live order.
    state.open_names.append(symbol)
    state.new_entries_today += 1
    return {
        **base,
        "status": "paper_preview",
        "proposal": desk,
        "note": (
            "ORB paper preview only — approval desk was unavailable. "
            "No broker order placed."
        ),
    }


def demo_session(equity: Decimal, config: dict[str, Any], *, propose: bool = True) -> dict[str, Any]:
    bars = synthesize_breakout_day("SPY")
    state = PortfolioState(equity=equity)
    result = run_symbol("SPY", bars, equity, config, state, propose=propose)
    append_event({"cmd": "demo", "result": result, "mode": config.get("mode", "paper")})
    return {
        "mode": config.get("mode", "paper"),
        "source": "offline_demo",
        "equity": str(equity),
        "results": [result],
        "pdt_note": _pdt_note(config),
        "product": "Stampfill",
        "live_trading": False,
    }


def scan_session(equity: Decimal, config: dict[str, Any], *, propose: bool = True) -> dict[str, Any]:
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
            result = run_symbol(symbol, bars, equity, config, state, propose=propose)
            results.append({**result, "data_source": f"offline_fallback ({src})"})
            break
        result = run_symbol(symbol, bars, equity, config, state, propose=propose)
        results.append({**result, "data_source": "yahoo"})

    payload = {
        "mode": config.get("mode", "paper"),
        "source": source,
        "equity": str(equity),
        "results": results,
        "pdt_note": _pdt_note(config),
        "product": "Stampfill",
        "live_trading": False,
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

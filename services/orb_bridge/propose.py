"""Turn an ORB signal into a hashed, risk-checked approval-desk proposal.

Never places an order. Live trading stays off. The human must approve.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from database.models import Account, Instrument, RiskProfile, Signal, Strategy, StrategyVersion, TradeProposal
from services.approvals.proposals import create_proposal, intent_from_signal, profile_view, record_risk_event
from services.market_data.catalog import CATALOG
from services.market_data.feed import latest_quote, refresh_feed
from services.order_management.pnl import gross_exposure, mark_to_market, position_qty
from services.risk_engine.controls import blocks_new_entries, get_control
from services.risk_engine.engine import AccountSnapshot, evaluate
from services.strategies.ema_trend import size_quantity
from services.util import D, q_money, q_qty, utcnow

CHART_DESK_URL = "http://127.0.0.1:4173"
STAMPFILL_ORB_KEY = "stampfill_orb"
# Legacy key kept for DB rows created before the Stampfill rename.
_LEGACY_ORB_KEY = "daymark_orb"


def desk_symbol(symbol: str) -> str:
    """Map offline sample labels onto a seeded desk instrument."""
    raw = (symbol or "").strip().upper()
    if raw in {"", "DEMO"}:
        return "SPY"
    if raw in CATALOG:
        return raw
    return "SPY"


def chart_url(symbol: str) -> str:
    return f"{CHART_DESK_URL}/?symbol={desk_symbol(symbol)}"


def ensure_stampfill_orb_strategy(session: Session) -> tuple[Strategy, StrategyVersion]:
    now = utcnow()
    strategy = session.query(Strategy).filter_by(key=STAMPFILL_ORB_KEY).one_or_none()
    if strategy is None:
        legacy = session.query(Strategy).filter_by(key=_LEGACY_ORB_KEY).one_or_none()
        if legacy is not None:
            legacy.key = STAMPFILL_ORB_KEY
            legacy.name = "Stampfill ORB (5m)"
            strategy = legacy
            session.flush()
    if strategy is None:
        strategy = Strategy(
            key=STAMPFILL_ORB_KEY,
            name="Stampfill ORB (5m)",
            description=(
                "Long-only opening-range breakout on 5-minute bars with VWAP and volume filters. "
                "A signal never places an order."
            ),
            enabled=True,
            created_at=now,
        )
        session.add(strategy)
        session.flush()
    elif strategy.name != "Stampfill ORB (5m)" or strategy.key != STAMPFILL_ORB_KEY:
        strategy.key = STAMPFILL_ORB_KEY
        strategy.name = "Stampfill ORB (5m)"
    version = (
        session.query(StrategyVersion)
        .filter_by(strategy_id=strategy.id, is_active=True)
        .order_by(StrategyVersion.version.desc())
        .one_or_none()
    )
    config = {
        "bar_timeframe": "5m",
        "reward_r": "1.5",
        "stop_pct_min": "0.002",
        "stop_pct_max": "0.015",
        "min_volume_vs_or": "1.3",
        "symbols": ["SPY", "QQQ", "AAPL", "IWM"],
        "primary": "SPY",
        "places_order": False,
        "source": "bot.orb",
    }
    if version is None:
        version = StrategyVersion(
            strategy_id=strategy.id,
            version=1,
            config_json=json.dumps(config, sort_keys=True),
            is_active=True,
            created_at=now,
        )
        session.add(version)
        session.flush()
    else:
        version.config_json = json.dumps(config, sort_keys=True)
        version.is_active = True
    return strategy, version


def ensure_daymark_orb_strategy(session: Session) -> tuple[Strategy, StrategyVersion]:
    """Back-compat alias for ensure_stampfill_orb_strategy."""
    return ensure_stampfill_orb_strategy(session)


def _snapshot(session: Session, account: Account, instrument: Instrument, quote) -> AccountSnapshot:
    mark = mark_to_market(session, account)
    control = get_control(session, account.id)
    return AccountSnapshot(
        equity=mark.equity,
        cash=mark.cash,
        sod_equity=mark.sod_equity,
        position_qty=position_qty(session, account.id, instrument.id),
        today_pnl=mark.today_pnl,
        feed=quote.source,
        session=quote.session,
        gross_exposure=gross_exposure(session, account),
        kill_switch=bool(control.kill_switch),
        paused=bool(control.paused),
        halt_new_entries=blocks_new_entries(control),
    )


def propose_orb_to_desk(
    session: Session,
    *,
    symbol: str,
    entry_price: Decimal,
    stop: Decimal,
    target: Decimal,
    stop_pct: Decimal,
    reward_r: Decimal,
    rationale: str,
    indicators: dict[str, Any] | None = None,
    orb_shares: int | None = None,
) -> dict[str, Any]:
    """Create a desk Signal + hashed proposal from an ORB idea. Does not fill."""
    account = session.query(Account).order_by(Account.id.asc()).one()
    profile = (
        session.query(RiskProfile)
        .filter_by(account_id=account.id, is_active=True)
        .order_by(RiskProfile.id.asc())
        .one()
    )
    mapped = desk_symbol(symbol)
    instrument = session.query(Instrument).filter_by(symbol=mapped).one()
    _strategy, version = ensure_daymark_orb_strategy(session)

    refresh_feed(session)
    quote = latest_quote(session, instrument.id)
    if quote is None:
        return {
            "ok": False,
            "status": "no_quote",
            "symbol": mapped,
            "message": "No demo quote available for the desk instrument.",
            "chart_url": chart_url(mapped),
            "live_trading": False,
        }

    # Map ORB geometry onto the live demo mark so approve revalidation stays coherent.
    desk_entry = D(quote.ask) if D(quote.ask) > 0 else D(quote.last)
    stop_fraction = D(stop_pct) if stop_pct and stop_pct > 0 else (D(entry_price) - D(stop)) / D(entry_price)
    if stop_fraction <= 0:
        stop_fraction = D("0.005")
    desk_stop = q_money(desk_entry * (Decimal("1") - stop_fraction))
    r_mult = D(reward_r) if reward_r and reward_r > 0 else Decimal("1.5")
    desk_target = q_money(desk_entry + r_mult * (desk_entry - desk_stop))

    mark = mark_to_market(session, account)
    qty = size_quantity(
        equity=mark.equity,
        cash=mark.cash,
        entry=desk_entry,
        stop=desk_stop,
        risk_pct=D(profile.new_position_risk_pct),
        notional_pct=D(profile.max_order_notional_pct),
        allow_leverage=bool(profile.allow_leverage),
        risk_budget_fraction=D("0.80"),
        notional_budget_fraction=D("0.90"),
        multiplier=D(instrument.multiplier or 1),
        integral=True,
    )
    if orb_shares and orb_shares > 0:
        # Prefer the tighter of ORB-sized and desk-sized lots.
        qty = min(qty, Decimal(orb_shares))
    if qty <= 0:
        return {
            "ok": False,
            "status": "size_zero",
            "symbol": mapped,
            "message": "Desk risk sizing rounded the position to zero.",
            "chart_url": chart_url(mapped),
            "live_trading": False,
        }

    signal = Signal(
        strategy_version_id=version.id,
        instrument_id=instrument.id,
        account_id=account.id,
        side="BUY",
        entry_price=q_money(desk_entry),
        stop_price=desk_stop,
        target_price=desk_target,
        quantity=q_qty(qty),
        timeframe="5m",
        rationale=rationale,
        indicators=indicators
        or {
            "orb_entry": str(entry_price),
            "orb_stop": str(stop),
            "orb_target": str(target),
            "stop_pct": str(stop_pct),
            "reward_r": str(r_mult),
            "source_symbol": symbol,
            "desk_symbol": mapped,
        },
        research={"source": "stampfill_orb_bot", "chart_url": chart_url(mapped)},
        status="generated",
        created_at=utcnow(),
    )
    session.add(signal)
    session.flush()

    snapshot = _snapshot(session, account, instrument, quote)
    decision = evaluate(
        intent_from_signal(signal, desk_entry, D(instrument.multiplier or 1)),
        snapshot,
        profile_view(profile),
    )
    event = record_risk_event(
        session,
        account_id=account.id,
        signal_id=signal.id,
        proposal_id=None,
        stage="pre_approval",
        decision=decision,
        snapshot=snapshot,
    )
    proposal = create_proposal(
        session,
        signal=signal,
        profile=profile,
        snapshot=snapshot,
        decision=decision,
        risk_event_id=event.id,
    )
    session.flush()
    return {
        "ok": decision.outcome in {"PASS", "PASS_WITH_WARNING"},
        "status": "proposed" if proposal.status == "pending" else proposal.status,
        "symbol": mapped,
        "source_symbol": symbol,
        "signal_id": signal.id,
        "proposal_id": proposal.id,
        "proposal_hash": proposal.proposal_hash,
        "proposal_status": proposal.status,
        "risk_outcome": decision.outcome,
        "risk_reasons": decision.reasons,
        "quantity": format(D(proposal.quantity), "f"),
        "entry_price": format(D(signal.entry_price), "f"),
        "stop_price": format(D(signal.stop_price), "f"),
        "target_price": format(D(signal.target_price), "f"),
        "expires_at": proposal.expires_at.isoformat(),
        "chart_url": chart_url(mapped),
        "message": (
            "ORB signal became a hashed Stampfill proposal. Approve it in the desk to paper-fill."
            if proposal.status == "pending"
            else "ORB signal reached the desk but risk blocked the proposal. No order was placed."
        ),
        "note": "paper path only — no broker order placed; live trading off",
        "live_trading": False,
    }


def run_orb_demo_to_proposal(session: Session, equity: Decimal | None = None) -> dict[str, Any]:
    """Offline ORB demo → desk proposal. Used by API and tests."""
    from bot.bars import synthesize_breakout_day
    from bot.config import load_strategy
    from bot.journal import append_event
    from bot.paper import run_symbol
    from bot.risk import PortfolioState

    config = load_strategy()
    paper_equity = D(equity) if equity is not None else D("10000")
    bars = synthesize_breakout_day("SPY")
    state = PortfolioState(equity=paper_equity)
    result = run_symbol("SPY", bars, paper_equity, config, state, propose=False)
    if result.get("status") != "signal_ready":
        append_event({"cmd": "orb_demo_propose", "result": result, "mode": "paper"})
        return {
            "ok": False,
            "mode": "paper",
            "source": "offline_demo",
            "orb": result,
            "proposal": None,
            "live_trading": False,
        }

    signal = result.get("signal") or {}
    fill = result.get("fill") or {}
    proposed = propose_orb_to_desk(
        session,
        symbol=result.get("symbol") or "SPY",
        entry_price=D(signal.get("entry_price") or fill.get("entry")),
        stop=D(signal.get("stop") or fill.get("stop")),
        target=D(signal.get("target") or fill.get("target")),
        stop_pct=D(signal.get("stop_pct") or "0"),
        reward_r=D(str(config.get("exit", {}).get("reward_r", "1.5"))),
        rationale=signal.get("rationale") or fill.get("rationale") or "Stampfill ORB demo",
        indicators={
            "or_high": signal.get("or_high"),
            "or_low": signal.get("or_low"),
            "or_volume": signal.get("or_volume"),
            "bar_volume": signal.get("bar_volume"),
            "vwap": signal.get("vwap"),
            "stop_pct": signal.get("stop_pct"),
        },
        orb_shares=int(fill.get("shares") or result.get("risk", {}).get("shares") or 0) or None,
    )
    payload = {
        "ok": proposed.get("ok", False),
        "mode": "paper",
        "source": "offline_demo",
        "equity": str(paper_equity),
        "orb": result,
        "proposal": proposed,
        "live_trading": False,
    }
    append_event({"cmd": "orb_demo_propose", "result": payload, "mode": "paper"})
    return payload

"""Risk gates for Stampfill ORB paper trades."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN
from typing import Any


@dataclass
class PortfolioState:
    equity: Decimal
    open_names: list[str] = field(default_factory=list)
    new_entries_today: int = 0
    realized_pnl_today: Decimal = Decimal("0")
    round_trips_5d: int = 0


@dataclass(frozen=True)
class RiskDecision:
    ok: bool
    reason: str
    shares: int = 0
    notional: Decimal = Decimal("0")
    risk_dollars: Decimal = Decimal("0")


def _d(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def size_position(
    equity: Decimal,
    entry: Decimal,
    stop: Decimal,
    config: dict[str, Any],
) -> tuple[int, Decimal, Decimal]:
    """Shares from 0.5% equity risk, capped at 15% position."""
    risk_cfg = config.get("risk", {})
    risk_pct = _d(risk_cfg.get("risk_per_trade_pct", "0.005"))
    max_pos_pct = _d(risk_cfg.get("max_position_pct", "0.15"))
    stop_dist = entry - stop
    if stop_dist <= 0 or entry <= 0 or equity <= 0:
        return 0, Decimal("0"), Decimal("0")

    risk_dollars = equity * risk_pct
    shares_by_risk = int((risk_dollars / stop_dist).to_integral_value(rounding=ROUND_DOWN))
    max_notional = equity * max_pos_pct
    shares_by_cap = int((max_notional / entry).to_integral_value(rounding=ROUND_DOWN))
    shares = max(0, min(shares_by_risk, shares_by_cap))
    notional = (Decimal(shares) * entry).quantize(Decimal("0.01"))
    return shares, notional, risk_dollars.quantize(Decimal("0.01"))


def evaluate_entry(
    symbol: str,
    entry: Decimal,
    stop: Decimal,
    state: PortfolioState,
    config: dict[str, Any],
) -> RiskDecision:
    """Apply Stampfill risk caps before a new local entry."""
    risk_cfg = config.get("risk", {})
    pdt_cfg = config.get("pdt", {})

    max_names = int(risk_cfg.get("max_open_names", 2))
    max_entries = int(risk_cfg.get("max_new_entries_per_day", 2))
    daily_loss = _d(risk_cfg.get("daily_loss_stop_pct", "0.015"))
    pdt_exempt = bool(pdt_cfg.get("exempt", False) or pdt_cfg.get("pdt_exempt", False))
    max_rt = int(pdt_cfg.get("max_round_trips", 3))

    if state.equity <= 0:
        return RiskDecision(False, "equity must be positive")

    loss_limit = -(state.equity * daily_loss)
    if state.realized_pnl_today <= loss_limit:
        return RiskDecision(
            False,
            f"daily loss stop hit ({state.realized_pnl_today} ≤ {loss_limit})",
        )

    if symbol in state.open_names:
        return RiskDecision(False, f"{symbol} already open")

    if len(state.open_names) >= max_names:
        return RiskDecision(False, f"max open names ({max_names}) reached")

    if state.new_entries_today >= max_entries:
        return RiskDecision(False, f"max new entries today ({max_entries}) reached")

    if not pdt_exempt and state.round_trips_5d >= max_rt:
        return RiskDecision(
            False,
            (
                f"PDT cap: {state.round_trips_5d} round trips in lookback "
                f"(limit {max_rt}); set pdt.exempt true only if account ≥ $25,000"
            ),
        )

    shares, notional, risk_dollars = size_position(state.equity, entry, stop, config)
    if shares <= 0:
        return RiskDecision(False, "position size rounded to zero")

    return RiskDecision(
        True,
        "pass",
        shares=shares,
        notional=notional,
        risk_dollars=risk_dollars,
    )


def flatten_due(now_hhmm: str, config: dict[str, Any]) -> bool:
    flatten_by = str(config.get("exit", {}).get("flatten_by", "15:45"))
    return now_hhmm >= flatten_by

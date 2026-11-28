"""Pure risk decisions: PASS, PASS_WITH_WARNING, REJECT, or HALT_NEW_ENTRIES."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from services.util import D, q_money

OUTCOMES = ("PASS", "PASS_WITH_WARNING", "REJECT", "HALT_NEW_ENTRIES")


@dataclass(frozen=True)
class RiskIntent:
    side: str
    quantity: Decimal
    price: Decimal
    stop_price: Decimal | None
    target_price: Decimal | None
    multiplier: Decimal = Decimal("1")


@dataclass(frozen=True)
class AccountSnapshot:
    equity: Decimal
    cash: Decimal
    sod_equity: Decimal
    position_qty: Decimal
    today_pnl: Decimal
    feed: str
    session: str
    gross_exposure: Decimal = Decimal("0")
    kill_switch: bool = False
    paused: bool = False
    halt_new_entries: bool = False


@dataclass(frozen=True)
class ProfileView:
    new_position_risk_pct: Decimal
    daily_loss_limit_pct: Decimal
    max_order_notional_pct: Decimal
    allow_short: bool
    allow_leverage: bool
    max_gross_exposure_pct: Decimal = Decimal("0.50")


@dataclass(frozen=True)
class RiskDecision:
    outcome: str
    reasons: list[dict]
    max_loss: Decimal
    reward: Decimal
    notional: Decimal
    warnings: list[str] = field(default_factory=list)


def _reject(code: str, message: str) -> dict:
    return {"code": code, "severity": "reject", "message": message}


def _warn(code: str, message: str) -> dict:
    return {"code": code, "severity": "warning", "message": message}


def _halt(code: str, message: str) -> dict:
    return {"code": code, "severity": "halt", "message": message}


def _pct(value: Decimal) -> str:
    return f"{(D(value) * Decimal(100)):.2f}%"


def evaluate(intent: RiskIntent, snapshot: AccountSnapshot, profile: ProfileView) -> RiskDecision:
    reasons: list[dict] = []
    side = intent.side.upper()
    qty = D(intent.quantity)
    price = D(intent.price)
    if qty <= 0 or price <= 0:
        reasons.append(_reject("INVALID_ORDER", "Quantity and price must be positive."))
        return RiskDecision("REJECT", reasons, q_money(0), q_money(0), q_money(0))

    multiplier = D(intent.multiplier) if intent.multiplier else Decimal("1")
    notional = q_money(qty * price * multiplier)
    stop = D(intent.stop_price) if intent.stop_price is not None else None
    target = D(intent.target_price) if intent.target_price is not None else None
    per_share_risk = Decimal("0")
    if stop is not None:
        per_share_risk = (price - stop) if side == "BUY" else (stop - price)
        if per_share_risk < 0:
            reasons.append(_reject("STOP_INVALID", "Stop is on the wrong side of the price."))
            per_share_risk = Decimal("0")
    max_loss = q_money(per_share_risk * qty * multiplier) if stop is not None else q_money(0)
    if target is not None:
        per_reward = (target - price) if side == "BUY" else (price - target)
        reward = q_money(per_reward * qty * multiplier) if per_reward > 0 else q_money(0)
    else:
        reward = q_money(0)

    position_qty = D(snapshot.position_qty)
    projected = position_qty + qty if side == "BUY" else position_qty - qty
    risk_increasing = (side == "BUY" and qty > 0) or (side == "SELL" and projected < 0)

    if side == "SELL" and not profile.allow_short and projected < 0:
        reasons.append(
            _reject(
                "SHORT_SALE",
                "Short selling is off. The sell quantity is larger than the long position.",
            )
        )

    if risk_increasing and (snapshot.kill_switch or snapshot.paused or snapshot.halt_new_entries):
        reasons.append(
            _halt(
                "HALT_NEW_ENTRIES",
                "New entries are halted. Open positions are left in place. "
                "Nothing is liquidated without a separate approved order.",
            )
        )

    if risk_increasing:
        equity = D(snapshot.equity)
        gross_cap = q_money(equity * D(profile.max_gross_exposure_pct))
        projected_gross = q_money(D(snapshot.gross_exposure) + notional)
        if equity > 0 and projected_gross > gross_cap:
            reasons.append(
                _reject(
                    "GROSS_EXPOSURE",
                    f"Gross exposure {projected_gross} would exceed {gross_cap}. "
                    "Longs and shorts are not netted, and buying power is not combined across brokers.",
                )
            )
        notional_cap = q_money(equity * D(profile.max_order_notional_pct))
        if equity > 0 and notional > notional_cap:
            reasons.append(
                _reject(
                    "OVERSIZED_NOTIONAL",
                    f"Order notional {notional} exceeds {notional_cap} "
                    f"({_pct(profile.max_order_notional_pct)} of equity).",
                )
            )
        loss_limit = q_money(D(snapshot.sod_equity) * D(profile.daily_loss_limit_pct))
        if D(snapshot.today_pnl) <= -loss_limit:
            reasons.append(
                _reject(
                    "DAILY_LOSS_LIMIT",
                    f"Today P&L {q_money(snapshot.today_pnl)} breaches the daily loss limit "
                    f"of {loss_limit} ({_pct(profile.daily_loss_limit_pct)} of start-of-day equity).",
                )
            )
        risk_cap = q_money(equity * D(profile.new_position_risk_pct))
        if max_loss > risk_cap:
            reasons.append(
                _reject(
                    "POSITION_RISK",
                    f"Max loss {max_loss} exceeds the new-position risk budget {risk_cap} "
                    f"({_pct(profile.new_position_risk_pct)} of equity).",
                )
            )
        elif max_loss > q_money(risk_cap * Decimal("0.75")):
            reasons.append(
                _warn(
                    "RISK_BUDGET_HIGH",
                    "This order uses more than 75% of the per-position risk budget.",
                )
            )
        if side == "BUY" and not profile.allow_leverage and notional > D(snapshot.cash):
            reasons.append(
                _reject(
                    "LEVERAGE_DISABLED",
                    f"Order notional {notional} exceeds cash {q_money(snapshot.cash)}. Leverage is off.",
                )
            )

    if snapshot.feed in {"demo_delayed", "paper_sample", "offline_demo"}:
        reasons.append(
            _warn(
                "DEMO_DELAYED_FEED",
                "Quote is synthetic paper data marked delayed, not a live entitled feed.",
            )
        )
    elif snapshot.feed in {"yahoo", "alpaca"}:
        reasons.append(
            _warn(
                "PUBLIC_MARKET_DATA",
                f"Quote source is public {snapshot.feed} data (may be delayed); not a guaranteed entitled feed.",
            )
        )
    if snapshot.session != "regular":
        reasons.append(
            _warn(
                "MARKET_CLOSED",
                f"The US cash session is {snapshot.session} (America/New_York). "
                "Sample bars are still available so this path can be reviewed.",
            )
        )

    if any(reason["severity"] == "halt" for reason in reasons):
        outcome = "HALT_NEW_ENTRIES"
    elif any(reason["severity"] == "reject" for reason in reasons):
        outcome = "REJECT"
    elif any(reason["severity"] == "warning" for reason in reasons):
        outcome = "PASS_WITH_WARNING"
    else:
        outcome = "PASS"
    return RiskDecision(
        outcome=outcome,
        reasons=reasons,
        max_loss=max_loss,
        reward=reward,
        notional=notional,
    )

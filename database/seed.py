"""Demo user, multi-asset instruments, strategy library, and a conservative risk profile."""

from __future__ import annotations

import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from database.models import (
    Account,
    Instrument,
    ModelVersion,
    RiskControl,
    RiskProfile,
    Strategy,
    StrategyVersion,
    User,
)
from services.market_data.catalog import CATALOG
from services.ml.baseline import MODEL_NAME, MODEL_VERSION
from services.strategies.catalog import SHARED_CONFIG, STRATEGY_LIBRARY
from services.util import q_money, q_pct, utcnow

DEMO_EMAIL = "demo@paper.local"
STARTING_CASH = Decimal("0.0000")
LEGACY_SEEDED_CASH = Decimal("100000.0000")


def _ensure_instruments(session: Session) -> None:
    for spec in CATALOG.values():
        row = session.query(Instrument).filter_by(symbol=spec.symbol).one_or_none()
        if row is None:
            session.add(
                Instrument(
                    symbol=spec.symbol,
                    name=spec.name,
                    asset_class=spec.asset_class,
                    currency=spec.currency,
                    exchange=spec.exchange,
                    tick_size=q_money(spec.tick_size),
                    multiplier=q_money(spec.multiplier),
                    session_calendar=spec.session_calendar,
                )
            )
        else:
            row.name = spec.name
            row.multiplier = q_money(spec.multiplier)
            row.session_calendar = spec.session_calendar
            row.asset_class = spec.asset_class
            row.exchange = spec.exchange
            row.tick_size = q_money(spec.tick_size)
    session.flush()


def _ensure_strategies(session: Session) -> None:
    now = utcnow()
    for item in STRATEGY_LIBRARY:
        strategy = session.query(Strategy).filter_by(key=item["key"]).one_or_none()
        if strategy is None and item["key"] == "stampfill_orb":
            strategy = session.query(Strategy).filter_by(key="daymark_orb").one_or_none()
            if strategy is not None:
                strategy.key = "stampfill_orb"
        if strategy is None:
            strategy = Strategy(
                key=item["key"],
                name=item["name"],
                description=item["description"],
                enabled=True,
                created_at=now,
            )
            session.add(strategy)
            session.flush()
        else:
            strategy.name = item["name"]
            strategy.description = item["description"]
            strategy.enabled = True
        version = (
            session.query(StrategyVersion)
            .filter_by(strategy_id=strategy.id, version=1)
            .one_or_none()
        )
        config = {**SHARED_CONFIG, **item["config"]}
        if version is None:
            session.add(
                StrategyVersion(
                    strategy_id=strategy.id,
                    version=1,
                    config_json=json.dumps(config, sort_keys=True),
                    is_active=True,
                    created_at=now,
                )
            )
        elif strategy.key != "ema_trend":
            version.config_json = json.dumps(config, sort_keys=True)
            version.is_active = True
    session.flush()


def _ensure_model(session: Session) -> None:
    row = session.query(ModelVersion).filter_by(name=MODEL_NAME, is_production=True).one_or_none()
    if row is None:
        session.add(
            ModelVersion(
                name=MODEL_NAME,
                version=MODEL_VERSION,
                status="production",
                is_production=True,
                notes="Fixed local weights. Backtests must not promote a replacement.",
                created_at=utcnow(),
            )
        )
        session.flush()


def _ensure_control(session: Session, account: Account) -> None:
    row = session.query(RiskControl).filter_by(account_id=account.id).one_or_none()
    if row is None:
        session.add(
            RiskControl(
                account_id=account.id,
                paused=False,
                kill_switch=False,
                halt_new_entries=False,
                updated_at=utcnow(),
                note="New entries allowed. Kill switch is off.",
            )
        )
        session.flush()


def seed(session: Session) -> None:
    now = utcnow()
    user = session.query(User).filter_by(email=DEMO_EMAIL).one_or_none()
    if user is None:
        user = User(email=DEMO_EMAIL, display_name="Demo Trader", created_at=now)
        session.add(user)
        session.flush()
        account = Account(
            user_id=user.id,
            name="Stampfill",
            currency="USD",
            cash=q_money(STARTING_CASH),
            sod_equity=q_money(STARTING_CASH),
            sod_date=now.astimezone(ZoneInfo("America/New_York")).date(),
            created_at=now,
        )
        session.add(account)
        session.flush()
        session.add(
            RiskProfile(
                account_id=account.id,
                name="Conservative",
                new_position_risk_pct=q_pct("0.0025"),
                daily_loss_limit_pct=q_pct("0.01"),
                max_order_notional_pct=q_pct("0.10"),
                max_gross_exposure_pct=q_pct("0.50"),
                allow_short=False,
                allow_leverage=False,
                is_active=True,
                created_at=now,
            )
        )
        session.flush()
    else:
        account = session.query(Account).filter_by(user_id=user.id).one()
        # Rename legacy "Paper" books and clear the old $100k seed when still flat.
        from database.models import Position

        if account.name == "Paper":
            open_qty = session.query(Position).filter_by(account_id=account.id).count()
            if open_qty == 0 and q_money(account.sod_equity) == q_money(LEGACY_SEEDED_CASH):
                account.cash = q_money(STARTING_CASH)
                account.sod_equity = q_money(STARTING_CASH)
            account.name = "Stampfill"
    _ensure_instruments(session)
    _ensure_strategies(session)
    _ensure_model(session)
    _ensure_control(session, account)

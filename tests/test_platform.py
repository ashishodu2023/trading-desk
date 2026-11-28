"""Platform checks: kill switch, non-equity paper fill, backtest isolation, exposure."""

from decimal import Decimal

from database.models import Account, Fill, Instrument, ModelVersion, Order, Position, TradeProposal, User
from database.seed import DEMO_EMAIL
from services.agents.catalog import tool_names
from services.approvals.service import approve_proposal
from services.backtest.replay import run_backtest, walk_forward
from services.indicators.library import Bar, snapshot
from services.market_data.feed import refresh_feed
from services.risk_engine.controls import set_kill_switch
from services.risk_engine.engine import AccountSnapshot, ProfileView, RiskIntent, evaluate
from services.util import D
from services.workflow.machine import run_cycle
def _user_id(session) -> int:
    return session.query(User).filter_by(email=DEMO_EMAIL).one().id


def _bar(price: str, volume: str = "1000") -> Bar:
    px = Decimal(price)
    return Bar(open=px, high=px, low=px, close=px, volume=Decimal(volume))


def test_kill_switch_blocks_new_paper_orders_and_does_not_liquidate(session):
    state = run_cycle(session)
    proposal = session.get(TradeProposal, state["proposal_id"])
    assert proposal.status == "pending"
    account = session.query(Account).one()
    set_kill_switch(session, account, True)
    result = approve_proposal(session, proposal.id, proposal.proposal_hash, _user_id(session))
    assert result.ok is False
    assert result.code == "HALTED"
    assert session.query(Order).count() == 0
    assert session.query(Fill).count() == 0
    assert session.query(Position).count() == 0


def test_nvda_momentum_proposal_approves_to_one_paper_order(session):
    state = run_cycle(session, strategy_key="momentum", symbol="NVDA")
    assert state["stopped_reason"] is None
    proposal = session.get(TradeProposal, state["proposal_id"])
    instrument = session.get(Instrument, proposal.instrument_id)
    assert instrument.asset_class == "equity"
    assert instrument.symbol == "NVDA"
    assert session.query(Order).count() == 0
    first = approve_proposal(session, proposal.id, proposal.proposal_hash, _user_id(session))
    assert first.ok is True
    assert session.query(Order).count() == 1
    assert session.query(Fill).count() == 1
    second = approve_proposal(session, proposal.id, proposal.proposal_hash, _user_id(session))
    assert second.idempotent_replay is True
    assert session.query(Order).count() == 1
    position = session.query(Position).filter_by(instrument_id=instrument.id).one()
    assert D(position.quantity) > 0
    assert D(position.quantity) == D(position.quantity).to_integral_value()


def test_backtest_creates_no_orders_and_does_not_promote(session):
    refresh_feed(session)
    before_orders = session.query(Order).count()
    before_prod = session.query(ModelVersion).filter_by(is_production=True).count()
    assert before_prod == 1
    run = run_backtest(
        session,
        "ema_trend",
        "SPY",
        {"fast_period": 9, "slow_period": 21, "stop_pct": "0.0035"},
    )
    assert run.orders_created == 0
    assert session.query(Order).count() == before_orders
    assert session.query(ModelVersion).filter_by(is_production=True).count() == before_prod
    research = session.get(ModelVersion, run.model_version_id)
    assert research.is_production is False
    assert research.status == "research"


def test_indicators_are_shared_by_live_snapshot_and_replay(session):
    refresh_feed(session)
    spy = session.query(Instrument).filter_by(symbol="SPY").one()
    from services.market_data.feed import latest_bars

    bars = [
        Bar(open=D(row.open), high=D(row.high), low=D(row.low), close=D(row.close), volume=D(row.volume))
        for row in latest_bars(session, spy.id)
    ]
    live = snapshot(bars)
    replay = walk_forward(bars, "ema_trend", {"fast_period": 9, "slow_period": 21, "stop_pct": "0.0035"})
    assert live["rsi_14"] == replay["indicator_check"]["rsi_14"]
    assert live["vwap"] == replay["indicator_check"]["vwap"]
    assert set(live) >= {
        "sma_20",
        "ema_9",
        "vwap",
        "adx_14",
        "rsi_14",
        "macd",
        "stoch_rsi",
        "atr_14",
        "bollinger_mid",
        "obv",
        "relative_volume",
    }


def test_agents_have_no_broker_execution_tool():
    names = tool_names()
    assert "submit_order" not in names
    assert "dispatch_paper" not in names
    assert "read_market_data" in names


def test_gross_exposure_is_not_netted():
    decision = evaluate(
        RiskIntent("BUY", Decimal("20"), Decimal("100"), Decimal("99"), Decimal("102")),
        AccountSnapshot(
            equity=Decimal("100000"),
            cash=Decimal("100000"),
            sod_equity=Decimal("100000"),
            position_qty=Decimal("0"),
            today_pnl=Decimal("0"),
            feed="demo_delayed",
            session="regular",
            gross_exposure=Decimal("49000"),
        ),
        ProfileView(
            new_position_risk_pct=Decimal("0.0025"),
            daily_loss_limit_pct=Decimal("0.01"),
            max_order_notional_pct=Decimal("0.10"),
            allow_short=False,
            allow_leverage=False,
            max_gross_exposure_pct=Decimal("0.50"),
        ),
    )
    assert decision.outcome == "REJECT"
    assert any(reason["code"] == "GROSS_EXPOSURE" for reason in decision.reasons)


def test_snapshot_function_on_a_short_series():
    bars = [_bar(str(100 + i * 0.1)) for i in range(30)]
    reading = snapshot(bars)
    assert reading["sma_20"] is not None
    assert reading["rsi_14"] is not None

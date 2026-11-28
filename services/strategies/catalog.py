"""Versioned strategy definitions. Signals produced from these configs never place orders."""

from __future__ import annotations

STRATEGY_LIBRARY = [
    {
        "key": "stampfill_orb",
        "name": "Stampfill ORB (5m)",
        "description": (
            "Long-only opening-range breakout on 5-minute bars with VWAP and volume filters. "
            "Wired from python -m bot into hashed approval-desk proposals. A signal never places an order."
        ),
        "config": {
            "bar_timeframe": "5m",
            "reward_r": "1.5",
            "symbols": ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL", "IWM"],
            "primary": "SPY",
            "source": "bot.orb",
        },
    },
    {
        "key": "orb",
        "name": "Opening Range Breakout",
        "description": "Buys a break of the first 15 one-minute bars. A signal never places an order.",
        "config": {"range_bars": 15, "symbols": ["SPY", "QQQ", "IWM", "AAPL"], "primary": "SPY"},
    },
    {
        "key": "vwap_reclaim",
        "name": "VWAP Reclaim",
        "description": "Buys a reclaim of session VWAP after price has traded below it. A signal never places an order.",
        "config": {"symbols": ["IWM", "TSLA"], "primary": "IWM"},
    },
    {
        "key": "vwap_mean_reversion",
        "name": "VWAP Mean Reversion",
        "description": "Buys a stretch below VWAP. A signal never places an order.",
        "config": {"symbols": ["MSFT", "GOOGL"], "primary": "MSFT", "stretch": "0.004"},
    },
    {
        "key": "ema_trend",
        "name": "EMA Trend",
        "description": "Long-only EMA trend. A signal carries entry, stop, target, and quantity. It does not place an order.",
        "config": {
            "fast_period": 9,
            "slow_period": 21,
            "symbols": ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"],
            "primary": "SPY",
        },
    },
    {
        "key": "rsi_reversal",
        "name": "RSI Reversal",
        "description": "Buys an RSI turn up from a weak reading. A signal never places an order.",
        "config": {"rsi_period": 14, "symbols": ["AMZN", "META"], "primary": "AMZN"},
    },
    {
        "key": "macd_momentum",
        "name": "MACD Momentum",
        "description": "Buys a positive MACD histogram. A signal never places an order.",
        "config": {"symbols": ["SPY", "QQQ", "NVDA"], "primary": "SPY"},
    },
    {
        "key": "relative_volume",
        "name": "Relative Volume",
        "description": "Buys a close above the 20-bar average when relative volume is elevated. A signal never places an order.",
        "config": {"rvol_lookback": 20, "rvol_min": "1.8", "symbols": ["SPY", "TSLA"], "primary": "SPY"},
    },
    {
        "key": "momentum",
        "name": "Momentum",
        "description": "Buys a positive 20-bar return. A signal never places an order.",
        "config": {"lookback": 20, "min_return": "0.004", "symbols": ["NVDA", "QQQ", "META"], "primary": "NVDA"},
    },
    {
        "key": "support_resistance",
        "name": "Support and Resistance",
        "description": "Buys a break of the prior swing high. A signal never places an order.",
        "config": {"lookback": 20, "symbols": ["SPY", "AAPL", "GOOGL"], "primary": "SPY"},
    },
    {
        "key": "relative_strength",
        "name": "Relative Strength",
        "description": "Buys the symbol when its return beats SPY. A signal never places an order.",
        "config": {"lookback": 20, "symbols": ["QQQ", "NVDA"], "benchmark": "SPY", "primary": "QQQ"},
    },
    {
        "key": "pairs",
        "name": "Pairs",
        "description": "Buys the cheap leg of GLD versus GDX when the z-score is stretched. A signal never places an order.",
        "config": {"lookback": 30, "symbols": ["GLD"], "partner": "GDX", "primary": "GLD"},
    },
    {
        "key": "multi_timeframe",
        "name": "Multi-timeframe",
        "description": "Requires the 1-minute and 5-minute EMA trends to agree. A signal never places an order.",
        "config": {"fast_period": 9, "slow_period": 21, "symbols": ["SPY", "QQQ", "MSFT"], "primary": "SPY"},
    },
]

SHARED_CONFIG = {
    "stop_pct": "0.0035",
    "reward_r": "2",
    "risk_budget_fraction": "0.80",
    "notional_budget_fraction": "0.90",
    "bar_timeframe": "1m",
}

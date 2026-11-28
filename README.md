# Daymark

Daymark is a local approval desk for paper trading across markets. A strategy can suggest a trade. A person still has to approve that exact proposal before anything fills. Live broker orders stay off.

This is not financial advice. You can lose money, including the whole paper account if you later connect a funded broker and choose to send an order.

## How a trade moves

1. A demo feed marks the instrument. Every print is labeled `demo_delayed`.
2. A versioned strategy writes a signal. A signal never places an order.
3. The risk engine returns `PASS`, `PASS_WITH_WARNING`, `REJECT`, or `HALT_NEW_ENTRIES`.
4. Daymark stores a hashed proposal with an expiry.
5. You approve that exact unexpired hash. Daymark rechecks the quote and the risk rules.
6. Only then does the local paper book fill. Reject and edit are separate. An edit recomputes the hash and runs risk again.

The workflow stops at `await_approval`. Order dispatch lives only in order management after that approval.

## Run it

Python 3.12 and Node 20+ are enough. Docker is optional. SQLite is the local default.

From the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second shell:

```bash
cd apps/frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000.

On startup the API migrates the local database, seeds anything missing, and runs one EMA-trend demo cycle. **Approve paper order** fills the local book. Demo marks stay put for 15 seconds, so cash, equity, today P&L, and positions match on Dashboard, Portfolio, Risk, and Approvals.

```bash
source .venv/bin/activate
PYTHONPATH=. pytest
```

## Markets and checks

Daymark covers equity, ETF, option, future, forex, and crypto. Each instrument has a session calendar. Strategies include opening-range breakout, VWAP reclaim, VWAP mean reversion, EMA trend, RSI reversal, MACD momentum, relative volume, momentum, support and resistance, relative strength, pairs, and multi-timeframe. Indicators shared by the demo path and the backtest are SMA, EMA, VWAP, ADX, RSI, MACD, stochastic RSI, ATR, Bollinger, OBV, and relative volume.

The seeded book is a $100,000 paper account. New-position risk is 0.25% of equity, the daily-loss limit is 1%, an order cannot exceed 10% of equity, and gross exposure cannot exceed 50%. Shorts and leverage are off. Pause and the kill switch block new risk-increasing paper orders. They do not liquidate. A zero or negative quantity is rejected. A missing or stale quote, a halted instrument, and a non-demo print in a closed session are refused. Demo proposals last 120 seconds. The product default is 30 seconds.

There is no separate chart app and no `python -m bot` command. The desk you run is this API plus the React app on port 5173.

## Connect a broker

Bring your own keys. Do not commit them.

Alpaca is paper-only. Set the paper key, the paper secret, and the paper base URL:

```bash
export ALPACA_API_KEY=your-paper-key
export ALPACA_SECRET_KEY=your-paper-secret
export ALPACA_PAPER_BASE_URL=https://paper-api.alpaca.markets
```

If either key is missing, Broker connections shows Alpaca as `not_connected` and says paper credentials are not set. Nothing is sent to Alpaca. When both keys are set, that screen can read the paper account and paper positions. Sending a paper order still requires a proposal a person already approved, plus a fresh risk check. `https://api.alpaca.markets` is refused.

IBKR, Schwab, OANDA, Coinbase, and Kraken stay `not_connected`. This process does not call their APIs. Approving a proposal in Daymark still fills only the local paper book. Live trading cannot be turned on with an environment variable.

## Postgres

```bash
docker compose up -d
DATABASE_URL=postgresql+psycopg://trading:trading@127.0.0.1:5432/trading \
  PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

`database/models.py` is what the process applies. `database/migrations/` is the PostgreSQL shape of the same tables.

## Project layout

- `apps/backend` — FastAPI API
- `apps/frontend` — React approval desk
- `services/` — demo feed, strategies, risk, approvals, paper broker
- `database/` — SQLAlchemy models, seed, and migrations
- `tests/` — risk rejects, expiry, duplicate approval, and the rule that a signal does not order

Pages: Dashboard, Markets, Signals, Approvals, Orders, Portfolio, Risk, Strategies, Backtest, Broker connections, and Audit.

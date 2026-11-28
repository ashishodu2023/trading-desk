# Paper desk

A local modular monolith for an AI-assisted multi-market paper desk.

**demo feed → versioned strategy signal → deterministic risk → hashed proposal → human approval → paper fill → positions and P&L.**

Live broker order submission is disabled. A proposal can become a paper order only after a person approves that exact unexpired hash and a fresh quote plus risk check both pass. The workflow graph stops at `await_approval`. Agents have no broker execution tool. IBKR, Schwab, OANDA, Coinbase, and Kraken stay disconnected. Alpaca is paper-only and stays disconnected until paper credentials are present in the environment.

## Run it

Python 3.12 and Node 20+ are enough. Docker is optional. SQLite is the local default.

```bash
cd /workspace
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# API on http://127.0.0.1:8000
PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second shell:

```bash
cd /workspace/apps/frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000.

Alpaca paper, optional. Do not put a live key or the live host in these variables, and do not commit them.

```bash
export ALPACA_API_KEY=your-paper-key
export ALPACA_SECRET_KEY=your-paper-secret
export ALPACA_PAPER_BASE_URL=https://paper-api.alpaca.markets
```

If either key is missing, Broker connections shows Alpaca as `not_connected` and says paper credentials are not set. Nothing is sent to Alpaca. When both keys are set, the Brokers screen can read the paper account and paper positions. Sending a paper order still requires a proposal that a person already approved, and a fresh risk check. `https://api.alpaca.markets` is refused. Approving a proposal on this desk still fills only the local paper book.

On startup the API migrates the local database, seeds anything missing, and runs one EMA-trend demo cycle. **Approve paper order** fills it. Demo marks are held for 15 seconds, so cash, equity, today P&L, and positions match on Dashboard, Portfolio, Risk, and Approvals.

```bash
cd /workspace
source .venv/bin/activate
PYTHONPATH=. pytest
```

## What is live in this process

- Instrument types: equity, ETF, option, future, forex, crypto. Each has a session calendar (US cash, US options, CME futures, global FX, or 24x7 crypto). Every quote and bar is labeled `demo_delayed`.
- Strategy library, version 1: opening-range breakout, VWAP reclaim, VWAP mean reversion, EMA trend, RSI reversal, MACD momentum, relative volume, momentum, support/resistance, relative strength, pairs, and multi-timeframe. A signal never places an order.
- Indicators shared by the demo path and the backtest: SMA, EMA, VWAP, ADX, RSI, MACD, stochastic RSI, ATR, Bollinger, OBV, relative volume.
- Risk outcomes: `PASS`, `PASS_WITH_WARNING`, `REJECT`, `HALT_NEW_ENTRIES`. Pause and the kill switch block new risk-increasing paper orders. They do not liquidate. Gross exposure is the sum of absolute position values on this paper account. Buying power is this account's cash and is not combined across brokers.
- Approval center for every asset class: hash, expiry (product default 30 seconds, demo cycle 120 seconds), revalidated quote and risk, idempotent paper fill, reject, and edit-and-revalidate.
- Paper broker adapter covers every asset class. The registry lists IBKR, Schwab, OANDA, Coinbase, and Kraken as `not_connected`. Alpaca is paper-only: without `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` it stays `not_connected`.
- LangGraph stages: `load_market_data`, `generate_signal`, `risk_check`, `create_proposal`, then `await_approval`. Order dispatch lives only in order management after approval.
- Local directional baseline (`directional-baseline` v1) logs a probability and an uncertainty on library signals. Backtests store a research model and do not promote it. Research notes are structured claims with source refs. No external LLM key is used.
- UI: Dashboard, Markets, Signals, Approvals, Orders, Portfolio, Risk, Strategies, Backtest, Broker connections, Audit.

## Postgres

```bash
docker compose up -d
DATABASE_URL=postgresql+psycopg://trading:trading@127.0.0.1:5432/trading \
  PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

`database/models.py` is what the process applies. `database/migrations/001_initial.sql` and `database/migrations/002_platform.sql` are the PostgreSQL shape of the same tables.

## Edge behavior

Expired, duplicate, and hash-mismatched approvals do not create another order. Editing quantity or price recomputes the hash and runs risk again. A kill switch or a pause blocks a pending proposal and does not liquidate. Daily-loss, short sale, oversized notional, and a zero or negative quantity are rejects. A missing or stale quote, a halted instrument, and a non-demo print in a closed session are refused. Demo quotes outside the cash session stay reviewable and are marked with a warning. Paper market orders fill in full; a partial slice cannot exceed the leaves or move cash twice. Dashboard and Portfolio read the same 15-second demo mark.

## Stubs

- IBKR, Schwab, OANDA, Coinbase, and Kraken are not connected. This process does not call their APIs.
- Alpaca accepts only the paper base URL, and only from environment variables. Missing keys leave it not connected. A paper order is sent only after human approval and a fresh risk check. Live orders stay off.
- Live trading cannot be enabled with an environment variable.
- There is no live market-data entitlement. Every print is synthetic and marked demo.
- There is no external language model. Research text is built from the signal's own evidence.
- The ML baseline is a fixed local scorer. A backtest does not replace the production model.
- One MES contract is larger than the 10% notional cap on the $100,000 paper book, so that future stays quotable and may not size a proposal.
- Emergency liquidation does not exist. The kill switch only halts new entries.
- Auth is the single seeded demo user.

## Safety boundary

- `live_trading` is hard-coded off.
- Workflow sources do not call `submit_order` or `dispatch_paper`.
- Non-paper adapters raise if something tries to submit.

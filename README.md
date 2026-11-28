# Stampfill

[![CI](https://img.shields.io/github/actions/workflow/status/ashishodu2023/trading-desk/ci.yml?branch=main&label=CI)](https://github.com/ashishodu2023/trading-desk/actions/workflows/ci.yml)
[![Last commit](https://img.shields.io/github/last-commit/ashishodu2023/trading-desk)](https://github.com/ashishodu2023/trading-desk/commits/main)
[![Issues](https://img.shields.io/github/issues/ashishodu2023/trading-desk)](https://github.com/ashishodu2023/trading-desk/issues)
[![Pull requests](https://img.shields.io/github/issues-pr/ashishodu2023/trading-desk)](https://github.com/ashishodu2023/trading-desk/pulls)

**Live website:** [https://stampfill.com](https://stampfill.com)

Also available at [https://www.stampfill.com](https://www.stampfill.com). The React desk is hosted on Vercel (custom domain above); the API runs on Railway.

[Stampfill](https://stampfill.com) is one product: an opening-range breakout (ORB) paper bot, a Node ORB chart desk, and a React approval desk that share the same identity. Strategies can suggest trades. A person must approve the exact hashed proposal before the local book fills. Live broker orders stay off.

This is not financial advice. You can lose money, including everything deposited in a broker or agent account.

### Stampfill desk

<p align="center">
  <img src="docs/screenshots/01-dashboard.png" alt="Stampfill dashboard" width="900" />
</p>

<p align="center">
  <img src="docs/screenshots/05-approvals.png" alt="Stampfill approvals" width="900" />
</p>

<p align="center">
  <img src="docs/screenshots/11-brokers.png" alt="Stampfill brokers" width="900" />
</p>

## How a trade moves

1. The ORB bot (`python -m bot demo|scan`) or a desk strategy writes a signal. A signal never places an order.
2. Stampfill ORB signals are bridged into the approval desk as hashed, risk-checked proposals (status `pending`).
3. The risk engine returns `PASS`, `PASS_WITH_WARNING`, `REJECT`, or `HALT_NEW_ENTRIES`.
4. You approve that exact unexpired hash. Stampfill rechecks the quote and the risk rules.
5. Only then does the local book fill. Reject and edit are separate. An edit recomputes the hash and runs risk again.
6. Optional: after approval, send the same hash to **Alpaca** from Brokers. Live hosts are refused.

Autonomous live trading is not enabled.

## Run the whole stack

Python 3.12 and Node 20+ are enough. Docker is optional. SQLite is the local default.

```bash
git clone https://github.com/ashishodu2023/trading-desk.git
cd trading-desk
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 1. API (port 8000)

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

### 2. React approval desk (port 5173)

```bash
cd apps/frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000. Brand: **Stampfill** ([stampfill.com](https://stampfill.com)).

Markets / Charts / Approvals pull public bars and quotes in this order: **Yahoo** → **Alpaca** Data API (when `ALPACA_API_KEY` + `ALPACA_SECRET_KEY` are set; optional `ALPACA_DATA_BASE_URL`, default `https://data.alpaca.markets`) → **Stooq**. Each response is labeled with its source. This path never submits live orders.

### 3. ORB chart desk (port 4173)

From the repo root (with the API optional — chart uses Yahoo → Alpaca → Stooq):

```bash
npm install
npm start
```

Open http://127.0.0.1:4173/?symbol=SPY. Deep links from Signals and Approvals use the same URL shape. The chart desk links back to the React desk.

### 4. ORB paper bot → desk proposals

```bash
source .venv/bin/activate
python -m bot demo
python -m bot scan --equity 10000
python -m bot check
python -m bot status
```

`demo` and `scan` create Stampfill approval-desk proposals when the local SQLite desk DB is available (default under `data/`). Use `--no-propose` for a journal-only preview. Neither command places a live order.

Mint an ORB proposal without the UI:

```bash
curl -s -X POST http://127.0.0.1:8000/api/orb/demo-propose | python3 -m json.tool
```

React page chrome is the Stampfill desk UI; use the API client helpers in `apps/frontend/src/api.ts` (`orbDemoPropose`, `saveBrokerCredentials`, `testBroker`) when wiring buttons into that look.

### 5. Tests

```bash
source .venv/bin/activate
PYTHONPATH=. pytest
```

## ORB strategy (paper)

1. Build the high and low from 9:30–9:45 a.m. New York time on 5-minute bars.
2. Buy the first later bar that closes above that high, closes above VWAP, and trades at least 1.3× the opening-range volume.
3. Stop is the opening-range low. Target is 1.5R. Stop distance must be 0.2%–1.5% of price.
4. Risk 0.5% of the account per trade in the bot gate, cap a position at 15%, hold at most 2 names, and take at most 2 new entries a day.
5. Stop for the day after a 1.5% realized loss. No new entries after 3:00 p.m. Flatten by 3:45 p.m.
6. PDT default: 3 round trips / 5 business days unless `pdt.exempt` is true in `config/strategy.json`.

Edit limits in `config/strategy.json`. `"mode"` stays `"paper"` until you deliberately change it. Live Robinhood orders also require the exact phrase `place live orders` in the message. Stampfill does not turn that on for you.

## Brokers

Bring your own keys. Do not commit them. The Brokers page saves keys under `data/broker_credentials.json` (gitignored).

- **Stampfill local book** — always available after human approval; no keys. Status shows connected/ready.
- **Alpaca** — practice host only. Enter keys in the UI or set `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, and `ALPACA_PAPER_BASE_URL=https://paper-api.alpaca.markets`. Live host `api.alpaca.markets` is refused. Sending an order still requires an approved proposal plus a fresh risk check.
- **IBKR, Schwab, OANDA, Coinbase, Kraken** — save keys + connectivity test stubs. No live API calls.
- **Robinhood MCP** — stub + MCP probe (`python -m bot check`). Connectivity tests never place orders.

## Approval desk markets

Stampfill seeds real US equity and ETF symbols (SPY, QQQ, IWM, AAPL, MSFT, NVDA, TSLA, AMZN, META, GOOGL, plus GLD/GDX for pairs). Account equity/cash in the desk stay blank until a broker (Alpaca) connects with real balances. Desk risk: 0.25% new-position risk, 1% daily loss, 10% max order notional, 50% max gross exposure. Shorts and leverage are off. Pause and kill switch block new risk-increasing orders; they do not liquidate.

## Layout

- `bot/` — Stampfill ORB CLI (`demo`, `scan`, `check`, `status`)
- `config/strategy.json` — ORB universe and risk limits
- `chart-desk/` — Node ORB chart on port 4173
- `apps/backend` — FastAPI (Stampfill API; Railway)
- `apps/frontend` — React approval desk (Vercel; local port 5173)
- `Dockerfile` / `railway.json` — Railway API image
- `apps/frontend/vercel.json` — Vercel SPA settings
- `services/orb_bridge/` — ORB signal → hashed proposal
- `services/` — market feed, strategies, risk, approvals, local + Alpaca adapters
- `database/` — SQLAlchemy models, seed, migrations
- `tests/` — including ORB → proposal → approve → local fill
- `.cursor/mcp.json` — Robinhood MCP endpoint (optional)

Pages: Dashboard, Markets, Signals, Charts, Approvals, Orders, Portfolio, Risk, Strategies, Backtest, Brokers, Audit.

**Live:** [https://stampfill.com](https://stampfill.com) · [www](https://www.stampfill.com) · desk on Vercel · API on Railway

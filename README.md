# Daymark

Daymark is one local product: an opening-range breakout (ORB) paper bot, a Node ORB chart desk, and a React approval desk that share the same identity. Strategies can suggest trades. A person must approve the exact hashed proposal before the local paper book fills. Live broker orders stay off.

This is not financial advice. You can lose money, including everything deposited in a broker or agent account.

## How a trade moves

1. The ORB bot (`python -m bot demo|scan`) or a desk strategy writes a signal. A signal never places an order.
2. Daymark ORB signals are bridged into the approval desk as hashed, risk-checked proposals (status `pending`).
3. The risk engine returns `PASS`, `PASS_WITH_WARNING`, `REJECT`, or `HALT_NEW_ENTRIES`.
4. You approve that exact unexpired hash. Daymark rechecks the quote and the risk rules.
5. Only then does the local paper book fill. Reject and edit are separate. An edit recomputes the hash and runs risk again.
6. Optional: after approval, send the same hash to **Alpaca paper** from Brokers. Live hosts are refused.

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

Open http://127.0.0.1:5173. Vite proxies `/api` to port 8000. Brand: **Daymark**.

Markets / Charts / Approvals prefer public market data: Alpaca Data API when `ALPACA_API_KEY` + `ALPACA_SECRET_KEY` are set (optional `ALPACA_DATA_BASE_URL`, default `https://data.alpaca.markets`), otherwise Yahoo. Paper-sample quotes are used only if the public API fails. This path never submits live orders.

### 3. ORB chart desk (port 4173)

From the repo root (with the API optional — chart uses Alpaca/Yahoo with offline fallback):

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

`demo` and `scan` create Daymark approval-desk proposals when the local SQLite desk DB is available (default under `data/`). Use `--no-propose` for a journal-only preview. Neither command places a live order.

Mint an ORB proposal without the UI:

```bash
curl -s -X POST http://127.0.0.1:8000/api/orb/demo-propose | python3 -m json.tool
```

React page chrome is owned by the Daymark Quantum restyle; use the API client helpers in `apps/frontend/src/api.ts` (`orbDemoPropose`, `saveBrokerCredentials`, `testBroker`) when wiring buttons into that look.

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

Edit limits in `config/strategy.json`. `"mode"` stays `"paper"` until you deliberately change it. Live Robinhood orders also require the exact phrase `place live orders` in the message. Daymark does not turn that on for you.

## Brokers

Bring your own keys. Do not commit them. The Brokers page saves keys under `data/broker_credentials.json` (gitignored).

- **Daymark paper book** — always available after human approval; no keys.
- **Alpaca** — paper only. Enter keys in the UI or set `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, and `ALPACA_PAPER_BASE_URL=https://paper-api.alpaca.markets`. Live host `api.alpaca.markets` is refused. Sending a paper order still requires an approved proposal plus a fresh risk check.
- **IBKR, Schwab, OANDA, Coinbase, Kraken** — save keys + connectivity test stubs. No live API calls.
- **Robinhood MCP** — stub + MCP probe (`python -m bot check`). Connectivity tests never place orders.

## Approval desk markets

Daymark seeds real US equity and ETF symbols (SPY, QQQ, IWM, AAPL, MSFT, NVDA, TSLA, AMZN, META, GOOGL, plus GLD/GDX for pairs) with a $100,000 paper account. Desk risk: 0.25% new-position risk, 1% daily loss, 10% max order notional, 50% max gross exposure. Shorts and leverage are off. Pause and kill switch block new risk-increasing paper orders; they do not liquidate.

## Postgres (optional)

```bash
docker compose up -d
DATABASE_URL=postgresql+psycopg://trading:trading@127.0.0.1:5432/trading \
  PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

## Deploy on Railway

One web service builds the React desk and serves it from FastAPI (`Dockerfile` + `railway.json`). SQLite is fine for a first deploy; attach Railway Postgres and set `DATABASE_URL` when you want persistence (Heroku-style `postgres://` / `postgresql://` URLs are normalized to `postgresql+psycopg://`).

Do not commit secrets. Put tokens and broker keys only in Railway (or Cursor) environment variables.

### Option A — Railway CLI (token required)

1. Create a Railway account and a project linked to `ashishodu2023/trading-desk`.
2. Add a Cursor / shell secret named `RAILWAY_TOKEN` (Project Token or Account Token from Railway → Account → Tokens). Never paste the token into chat.
3. Then:

```bash
npm i -g @railway/cli
railway login --token "$RAILWAY_TOKEN"   # or: export RAILWAY_TOKEN=...
railway link                              # select the Daymark project
railway up                                # deploys this repo
railway domain                            # generate a public *.up.railway.app URL
```

Optional vars on the service: `DATABASE_URL` (Railway Postgres plugin). Do not set any live-trading flags; the app ignores them.

### Option B — Railway dashboard (no CLI)

1. New Project → Deploy from GitHub → `ashishodu2023/trading-desk` → `main`.
2. Railway detects `railway.json` / `Dockerfile`.
3. Generate a domain. Open `/api/health` (expects `"live_trading": false`) then `/` for the desk.

## Layout

- `bot/` — Daymark ORB CLI (`demo`, `scan`, `check`, `status`)
- `config/strategy.json` — ORB universe and risk limits
- `chart-desk/` — Node ORB chart on port 4173
- `apps/backend` — FastAPI (Daymark API)
- `apps/frontend` — React approval desk on port 5173
- `services/orb_bridge/` — ORB signal → hashed proposal
- `services/` — demo feed, strategies, risk, approvals, paper + Alpaca paper adapters
- `database/` — SQLAlchemy models, seed, migrations
- `tests/` — including ORB → proposal → approve → paper fill
- `.cursor/mcp.json` — Robinhood MCP endpoint (optional)

Pages: Dashboard, Markets, Signals, Approvals, Orders, Portfolio, Risk, Strategies, Backtest, Brokers, Audit.

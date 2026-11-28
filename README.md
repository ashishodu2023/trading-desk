# Daymark

Daymark is two local paper paths in one repo:

1. **ORB paper CLI + chart desk** — long-only opening-range breakout on liquid US stocks (5-minute bars), optional Robinhood MCP wiring later.
2. **Multi-market approval desk** — strategies propose trades; a person must approve the exact hashed proposal before the local paper book fills.

This is not financial advice. You can lose money, including everything deposited in a broker or agent account.

---

## 1. ORB paper bot (Robinhood-ready, paper by default)

Powered by Robinhood MCP when you connect it. Live orders stay off until you deliberately change mode **and** use the exact live phrase.

### Strategy

1. Build the high and low from 9:30–9:45 a.m. New York time.
2. Buy the first later bar that closes above that high, closes above VWAP, and trades at least 1.3× the opening-range volume.
3. Stop is the opening-range low. Target is 1.5 times the stop distance. Both must leave a stop between 0.2% and 1.5% of price.
4. Risk 0.5% of the account per trade, cap a position at 15%, hold at most 2 names, and take at most 2 new entries a day.
5. Stop for the day after a 1.5% realized loss.
6. No new entries after 3:00 p.m. Flatten by 3:45 p.m.
7. Because the bot flattens the same day, each entry counts as a day trade. The default cap is 3 round trips over 5 business days so a smaller account stays under the pattern-day-trader rule. Set `"exempt": true` under `pdt` in `config/strategy.json` only if your account is at or above the $25,000 threshold.

Edit the numbers in `config/strategy.json`. `"mode"` stays `"paper"` until you deliberately change it.

### Paper trading

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m bot demo
python -m bot scan --equity 10000
python -m bot check
python -m bot status
```

`demo` uses a built-in breakout and does not use the network. `scan` replays today's regular-hours 5-minute bars from Yahoo Finance when available; otherwise it prints a clear offline fallback and papers a sample breakout. Neither command can place an order.

### Chart desk

A Node page draws the same opening-range rules on today’s 5-minute bars. It uses public prices (Yahoo, with offline fallback) and cannot place a Robinhood order.

```bash
npm install
npm start
```

Then open http://localhost:4173 . Equivalent: `npm start` inside `chart-desk/`.

### Connect Robinhood (optional)

The agent can trade only a dedicated Robinhood Agentic account, funded with money you choose. It can still read your other Robinhood accounts.

1. In Cursor, open Settings → Cursor Settings → Tools & MCPs.
2. Connect **robinhood-trading**. The project file `.cursor/mcp.json` already points at `https://agent.robinhood.com/mcp/trading`. `python -m bot check` should report HTTP 401, which means the server is up and waiting for that sign-in. Click Connect once. If the browser says the redirect URI does not match, change only `redirect_uri` from `http://localhost:8787/callback` to `cursor://anysphere.cursor-mcp/oauth/callback`.
3. Finish Robinhood's sign-in and open the MCP account when prompted.
4. In the Robinhood app, turn **Trade approvals** on for that account. Leave it on until you have watched paper results and you want orders to go through without a tap.

Ask in this chat to scan or explain a setup. The bot will not place a live order unless `config/strategy.json` says `"live"` and your message contains the exact words `place live orders`. Options, crypto, shorts, and market orders stay off.

### ORB layout

- `config/strategy.json` — universe and risk limits
- `bot/` — signal, risk gate, and paper session
- `chart-desk/` — Node ORB chart on port 4173
- `.cursor/rules/day-trader.mdc` — the same limits, applied when the agent uses Robinhood
- `data/journal.jsonl` — local log of paper runs (gitignored)

---

## 2. Multi-market approval desk

A strategy can suggest a trade. A person still has to approve that exact proposal before anything fills. Live broker orders stay off.

### How a trade moves

1. A demo feed marks the instrument. Every print is labeled `demo_delayed`.
2. A versioned strategy writes a signal. A signal never places an order.
3. The risk engine returns `PASS`, `PASS_WITH_WARNING`, `REJECT`, or `HALT_NEW_ENTRIES`.
4. Daymark stores a hashed proposal with an expiry.
5. You approve that exact unexpired hash. Daymark rechecks the quote and the risk rules.
6. Only then does the local paper book fill. Reject and edit are separate. An edit recomputes the hash and runs risk again.

The workflow stops at `await_approval`. Order dispatch lives only in order management after that approval.

### Run the approval desk

Python 3.12 and Node 20+ are enough. Docker is optional. SQLite is the local default.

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

On startup the API migrates the local database, seeds anything missing, and runs one EMA-trend demo cycle. **Approve paper order** fills the local book.

```bash
source .venv/bin/activate
PYTHONPATH=. pytest
```

### Markets and checks

Daymark covers equity, ETF, option, future, forex, and crypto. Each instrument has a session calendar. Strategies include opening-range breakout, VWAP reclaim, VWAP mean reversion, EMA trend, RSI reversal, MACD momentum, relative volume, momentum, support and resistance, relative strength, pairs, and multi-timeframe.

The seeded book is a $100,000 paper account. New-position risk is 0.25% of equity, the daily-loss limit is 1%, an order cannot exceed 10% of equity, and gross exposure cannot exceed 50%. Shorts and leverage are off. Pause and the kill switch block new risk-increasing paper orders. They do not liquidate.

### Connect a broker (approval desk)

Bring your own keys. Do not commit them.

Alpaca is paper-only:

```bash
export ALPACA_API_KEY=your-paper-key
export ALPACA_SECRET_KEY=your-paper-secret
export ALPACA_PAPER_BASE_URL=https://paper-api.alpaca.markets
```

IBKR, Schwab, OANDA, Coinbase, and Kraken stay `not_connected`. Approving a proposal in Daymark still fills only the local paper book. Live trading cannot be turned on with an environment variable.

### Postgres

```bash
docker compose up -d
DATABASE_URL=postgresql+psycopg://trading:trading@127.0.0.1:5432/trading \
  PYTHONPATH=. uvicorn apps.backend.app.main:app --host 127.0.0.1 --port 8000
```

### Approval desk layout

- `apps/backend` — FastAPI API
- `apps/frontend` — React approval desk (port 5173)
- `services/` — demo feed, strategies, risk, approvals, paper broker
- `database/` — SQLAlchemy models, seed, and migrations
- `tests/` — risk, approvals, ORB signal/risk gates, and the rule that a signal does not order

Pages: Dashboard, Markets, Signals, Approvals, Orders, Portfolio, Risk, Strategies, Backtest, Broker connections, and Audit.

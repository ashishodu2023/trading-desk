import { useEffect, useState } from "react";
import { api, BacktestResult, BacktestRow } from "../api";
import { SymbolPicker } from "../components/SymbolPicker";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";
import { SUGGESTED_SYMBOLS } from "../symbols";

export function Backtest() {
  const [rows, setRows] = useState<BacktestRow[] | null>(null);
  const [latest, setLatest] = useState<BacktestResult | null>(null);
  const [indicators, setIndicators] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [symbol, setSymbol] = useState("");

  async function load() {
    const payload = await api.backtests();
    setRows(payload.backtests || []);
  }

  useEffect(() => {
    void load().catch((err: Error) => {
      setError(err.message);
      setRows([]);
    });
  }, []);

  useEffect(() => {
    setIndicators("");
    if (!symbol) return;
    api
      .indicators(symbol)
      .then((payload) => {
        const rsi = payload.indicators.rsi_14;
        const vwap = payload.indicators.vwap;
        if (rsi == null && vwap == null) {
          setIndicators("");
          return;
        }
        setIndicators(`${symbol} RSI ${rsi ?? "—"} · VWAP ${vwap ?? "—"}`);
      })
      .catch(() => setIndicators(""));
  }, [symbol]);

  async function run() {
    if (!symbol) {
      setError("Enter a ticker before running a replay.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api.runBacktest("ema_trend", symbol);
      setLatest(result);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backtest failed");
    } finally {
      setBusy(false);
    }
  }

  const list = rows || [];

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Walk-forward replay</p>
          <h1>Backtest</h1>
        </div>
        <div className="symbol-picker-row">
          <SymbolPicker value={symbol} onChange={setSymbol} options={[...SUGGESTED_SYMBOLS]} id="backtest-symbol" />
          <button className="primary" disabled={busy || !symbol} onClick={() => void run()}>
            {busy ? "Running…" : symbol ? `Replay EMA · ${symbol}` : "Replay EMA"}
          </button>
        </div>
      </header>
      <p className="muted">
        Replay uses desk bars for the selected symbol only. It does not create orders or promote a model.
        {indicators ? ` ${indicators}` : ""}
      </p>
      <ErrorBanner message={error} />
      {latest && (
        <article className="card">
          <p>
            Hypothetical P&amp;L per unit {money(latest.hypothetical_pnl_per_unit)}. Orders created {latest.orders_created}.
            Production models stayed at {latest.production_models}.
          </p>
        </article>
      )}
      {rows !== null && list.length === 0 && (
        <EmptyState title="No replays yet" detail="Run a walk-forward replay to see results here." />
      )}
      {list.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Symbol</th>
                <th>Trades</th>
                <th>P&amp;L / unit</th>
                <th>Orders</th>
              </tr>
            </thead>
            <tbody>
              {list.map((row) => (
                <tr key={row.id}>
                  <td>{row.strategy_key}</td>
                  <td>{row.symbol}</td>
                  <td>{row.trades}</td>
                  <td>{money(row.hypothetical_pnl_per_unit)}</td>
                  <td>{row.orders_created}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

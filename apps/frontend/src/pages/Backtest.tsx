import { useEffect, useState } from "react";
import { api, BacktestResult, BacktestRow } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

export function Backtest() {
  const [rows, setRows] = useState<BacktestRow[]>([]);
  const [latest, setLatest] = useState<BacktestResult | null>(null);
  const [indicators, setIndicators] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    const payload = await api.backtests();
    setRows(payload.backtests);
  }

  useEffect(() => {
    void load().catch((err: Error) => setError(err.message));
    api
      .indicators("SPY")
      .then((payload) => setIndicators(`SPY RSI ${payload.indicators.rsi_14 ?? "—"} · VWAP ${payload.indicators.vwap ?? "—"}`))
      .catch(() => setIndicators(""));
  }, []);

  async function run() {
    setBusy(true);
    setError("");
    try {
      const result = await api.runBacktest("ema_trend", "SPY");
      setLatest(result);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backtest failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Walk-forward replay</p>
          <h1>Backtest</h1>
        </div>
        <button className="primary" disabled={busy} onClick={() => void run()}>
          Replay EMA trend on SPY
        </button>
      </header>
      <p className="muted">
        The same indicator code scores sample bars. A decision uses only bars already seen. This replay does not create
        orders and does not promote a model. {indicators}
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
      {rows.length === 0 && <EmptyState title="No replays yet" detail="A walk-forward replay does not create orders or promote a model." />}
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
          {rows.map((row) => (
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
    </section>
  );
}

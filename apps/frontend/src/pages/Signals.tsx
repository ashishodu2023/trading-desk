import { useEffect, useState } from "react";
import { api, Signal } from "../api";
import { OrbChart } from "../components/OrbChart";
import { EmptyState, ErrorBanner } from "../components/States";
import { money, shares, when } from "../format";

export function Signals() {
  const [rows, setRows] = useState<Signal[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setRows((await api.signals()).signals);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Signals failed");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function runCycle() {
    setBusy(true);
    try {
      await api.cycle();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cycle failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Signals</h1>
          <p>EMA trend writes an entry, stop, target, and quantity. A signal never places an order.</p>
        </div>
        <button className="btn primary" disabled={busy} onClick={() => void runCycle()}>
          {busy ? "Running…" : "Run paper cycle"}
        </button>
      </div>
      <ErrorBanner message={error} />
      <OrbChart symbol={rows[0]?.symbol || "SPY"} height={280} compact />
      <div className="stack">
        {rows.length === 0 && (
          <EmptyState title="No signals" detail="A strategy writes an idea here. It does not place an order." />
        )}
        {rows.map((signal) => (
          <article className="panel" key={signal.id}>
            <div className="meta">
              <span className="badge quiet">No order</span>
              <span>
                {signal.strategy_name} v{signal.strategy_version} · {signal.timeframe}
              </span>
              <span>{when(signal.created_at)}</span>
            </div>
            <h2>
              {signal.symbol} {signal.side} {shares(signal.quantity)}
            </h2>
            <div className="facts">
              <div className="fact">
                <span>Entry</span>
                <b>{money(signal.entry_price)}</b>
              </div>
              <div className="fact">
                <span>Stop</span>
                <b>{money(signal.stop_price)}</b>
              </div>
              <div className="fact">
                <span>Target</span>
                <b>{money(signal.target_price)}</b>
              </div>
            </div>
            <p className="note">{signal.rationale}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

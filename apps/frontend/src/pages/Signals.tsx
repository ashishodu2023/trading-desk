import { useEffect, useState } from "react";
import { api, Signal } from "../api";
import { OrbChart } from "../components/OrbChart";
import { SymbolPicker } from "../components/SymbolPicker";
import { EmptyState, ErrorBanner } from "../components/States";
import { money, shares, when } from "../format";
import { SUGGESTED_SYMBOLS } from "../symbols";

export function Signals() {
  const [rows, setRows] = useState<Signal[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [symbol, setSymbol] = useState("");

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
    if (!symbol) {
      setError("Enter a ticker before running a cycle.");
      return;
    }
    setBusy(true);
    try {
      await api.cycle(undefined, symbol);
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
          <p>Type any ticker, then run a cycle. EMA trend writes entry/stop/target for that symbol. A signal never places an order.</p>
        </div>
        <div className="symbol-picker-row">
          <SymbolPicker value={symbol} onChange={setSymbol} options={[...SUGGESTED_SYMBOLS]} id="signals-symbol" />
          <button className="btn primary" disabled={busy || !symbol} onClick={() => void runCycle()}>
            {busy ? "Running…" : symbol ? `Run cycle · ${symbol}` : "Run cycle"}
          </button>
        </div>
      </div>
      <ErrorBanner message={error} />
      {!symbol ? (
        <EmptyState title="Enter a ticker" detail="Search or type any symbol to chart and run a cycle." />
      ) : (
        <OrbChart symbol={symbol} onSymbolChange={setSymbol} height={280} compact />
      )}
      <div className="stack">
        {rows.length === 0 && (
          <EmptyState title="No signals" detail="A strategy writes an idea here. It does not place an order." />
        )}
        {rows.map((signal) => (
          <article
            className="panel"
            key={signal.id}
            onClick={() => setSymbol(signal.symbol)}
            style={{ cursor: "pointer" }}
          >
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

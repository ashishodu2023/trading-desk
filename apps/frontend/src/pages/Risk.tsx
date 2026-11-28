import { useEffect, useState } from "react";
import { api, RiskState } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

export function Risk() {
  const [state, setState] = useState<RiskState | null>(null);
  const [error, setError] = useState("");

  async function load() {
    try {
      setState(await api.risk());
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load risk");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function act(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Risk action failed");
    }
  }

  if (!state) {
    return error ? <ErrorBanner message={error} /> : <EmptyState title="Loading risk" detail="Reading the paper account controls." />;
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Deterministic checks</p>
          <h1>Risk</h1>
        </div>
      </header>
      <ErrorBanner message={error} />
      <div className="metrics">
        <div>
          <span>Equity</span>
          <strong>{money(state.account.equity)}</strong>
        </div>
        <div>
          <span>Cash</span>
          <strong>{money(state.account.cash)}</strong>
        </div>
        <div>
          <span>Gross exposure</span>
          <strong>{money(state.account.gross_exposure ?? "0")}</strong>
        </div>
        <div>
          <span>Today P&amp;L</span>
          <strong>{money(state.account.today_pnl)}</strong>
        </div>
      </div>
      <article className="card">
        <p>
          New entries are {state.halt_new_entries ? "halted" : "allowed"}. Pause {state.paused ? "on" : "off"}. Kill
          switch {state.kill_switch ? "on" : "off"}.
        </p>
        <p className="muted">{state.note}</p>
        <p className="muted">
          Buying power is this paper account only. Exposure is the sum of absolute position values and is not netted
          across brokers. Emergency liquidation stays off.
        </p>
        <div className="row">
          <button onClick={() => void act(api.pause)}>Pause new entries</button>
          <button onClick={() => void act(api.resume)}>Resume</button>
          <button className="danger" onClick={() => void act(api.kill)}>
            Kill switch
          </button>
          <button onClick={() => void act(api.clearKill)}>Clear kill switch</button>
        </div>
      </article>
    </section>
  );
}

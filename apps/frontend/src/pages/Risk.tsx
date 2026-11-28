import { useEffect, useState } from "react";
import { api, RiskState } from "../api";
import { cashLabel, connectHint, equityLabel, exposureLabel, hasLiveBalances, pnlLabel } from "../balances";
import { EmptyState, ErrorBanner } from "../components/States";

export function Risk({ onOpenBrokers }: { onOpenBrokers?: () => void }) {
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
    return error ? <ErrorBanner message={error} /> : <EmptyState title="Loading risk" detail="Reading the account controls." />;
  }

  const live = hasLiveBalances(state.account);

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Deterministic checks</p>
          <h1>Risk</h1>
        </div>
      </header>
      <ErrorBanner message={error} />
      {!live && (
        <EmptyState
          title="Connect broker"
          detail="Risk dollars stay blank until real broker balances load."
          actionLabel={onOpenBrokers ? "Open Brokers" : undefined}
          onAction={onOpenBrokers}
        />
      )}
      <div className="metrics">
        <div>
          <span>Equity</span>
          <strong>{equityLabel(state.account)}</strong>
          {!live && <p className="note">{connectHint(state.account)}</p>}
        </div>
        <div>
          <span>Cash</span>
          <strong>{cashLabel(state.account)}</strong>
        </div>
        <div>
          <span>Gross exposure</span>
          <strong>{exposureLabel(state.account)}</strong>
        </div>
        <div>
          <span>Today P&amp;L</span>
          <strong>{pnlLabel(state.account)}</strong>
        </div>
      </div>
      <article className="card">
        <p>
          New entries are {state.halt_new_entries ? "halted" : "allowed"}. Pause {state.paused ? "on" : "off"}. Kill
          switch {state.kill_switch ? "on" : "off"}.
        </p>
        <p className="muted">{state.note}</p>
        <p className="muted">
          Buying power follows the connected broker account. Exposure is the sum of absolute position values and is not
          netted across brokers. Emergency liquidation stays off.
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

import { useEffect, useState } from "react";
import { api, StrategyRow } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";

export function Strategies({ onOpenApprovals }: { onOpenApprovals: () => void }) {
  const [rows, setRows] = useState<StrategyRow[]>([]);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api
      .strategies()
      .then((payload) => setRows(payload.strategies))
      .catch((err: Error) => setError(err.message));
  }, []);

  async function run(row: StrategyRow) {
    const symbol = row.config.symbols?.[0];
    setBusy(row.key);
    setError("");
    try {
      const result = await api.cycle(row.key, symbol);
      setNote(
        result.proposal
          ? `${row.name} drafted ${result.proposal.symbol}. It is waiting in Approvals and has not been ordered.`
          : `${row.name} did not draft a proposal.`,
      );
      onOpenApprovals();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Strategy run failed");
    } finally {
      setBusy("");
    }
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Versioned library</p>
          <h1>Strategies</h1>
        </div>
      </header>
      <p className="muted">A strategy writes a signal. It never places an order.</p>
      <ErrorBanner message={error} />
      {rows.length === 0 && !error && <EmptyState title="No strategies" detail="No strategy versions are available from the API yet." />}
      {note && <p className="receipt">{note}</p>}
      <div className="stack">
        {rows.map((row) => (
          <article key={row.key} className="card">
            <div className="split">
              <div>
                <h2>{row.name}</h2>
                <p className="muted">
                  {row.key} · v{row.version ?? "—"} · {row.config.symbols?.join(", ") || "symbol chosen at run"}
                </p>
                <p>{row.description}</p>
              </div>
              <button className="primary" disabled={busy === row.key} onClick={() => void run(row)}>
                Run
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

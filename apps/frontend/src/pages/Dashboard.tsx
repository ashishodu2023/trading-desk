import { useCallback, useState } from "react";
import { api, Dashboard as DashboardData } from "../api";
import { Tick } from "../components/Tick";
import { EmptyState, ErrorBanner } from "../components/States";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { money, pnlClass, signed, shares } from "../format";

export function Dashboard({ onOpenApprovals }: { onOpenApprovals: () => void }) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.dashboard());
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dashboard failed");
    }
  }, []);

  useVisibleInterval(() => {
    void load();
  }, 12_000);

  async function runCycle() {
    setBusy(true);
    try {
      await api.cycle();
      await load();
      onOpenApprovals();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cycle failed");
    } finally {
      setBusy(false);
    }
  }

  async function runOrbDemo() {
    setBusy(true);
    try {
      await api.orbDemoPropose();
      await load();
      onOpenApprovals();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ORB sample propose failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p>
            {data ? `${data.user.display_name} · ${data.feed.timezone} session ${data.feed.session}` : "Loading Stampfill"}
            {data ? ` · bars ${data.feed.session_label}` : ""}
          </p>
        </div>
        <div className="row" style={{ marginTop: 0 }}>
          <button className="btn" onClick={() => void runOrbDemo()} disabled={busy}>
            {busy ? "Running…" : "ORB propose"}
          </button>
          <button className="btn primary" onClick={() => void runCycle()} disabled={busy}>
            {busy ? "Running…" : "Run cycle"}
          </button>
        </div>
      </div>
      <ErrorBanner message={error} />
      {!data && !error && <EmptyState title="Loading desk" detail="Fetching account, positions, and broker registry." />}
      {!data && error && <EmptyState title="Dashboard unavailable" detail="The desk could not load. Check the API, then refresh." />}
      <div className="grid">
        <article className="card">
          <span className="label">Account equity</span>
          <strong><Tick value={data ? money(data.account.equity) : "—"} /></strong>
        </article>
        <article className="card">
          <span className="label">Cash</span>
          <strong><Tick value={data ? money(data.account.cash) : "—"} /></strong>
        </article>
        <article className="card">
          <span className="label">Today P&L</span>
          <strong className={data ? pnlClass(data.account.today_pnl) : ""}><Tick value={data ? signed(data.account.today_pnl) : "—"} /></strong>
        </article>
        <article className="card">
          <span className="label">Local book</span>
          <strong>{data?.broker.connected ? "Connected" : "—"}</strong>
        </article>
      </div>
      <div className="stack">
        <section className="panel">
          <div className="page-head">
            <h2>Open positions</h2>
            <button className="btn" onClick={onOpenApprovals}>
              {data ? `${data.pending_approvals} pending approval${data.pending_approvals === 1 ? "" : "s"}` : "Approvals"}
            </button>
          </div>
          {data && data.positions.length === 0 && (
            <EmptyState title="Flat book" detail="Approve a proposal to open a position. Nothing here is a live order." />
          )}
          {data && data.positions.length > 0 && (
            <table>
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Qty</th>
                  <th>Avg</th>
                  <th>Mark</th>
                  <th>Unrealized</th>
                </tr>
              </thead>
              <tbody>
                {data.positions.map((row) => (
                  <tr key={row.symbol}>
                    <td>{row.symbol}</td>
                    <td>{shares(row.quantity)}</td>
                    <td>{money(row.avg_price)}</td>
                    <td>{money(row.mark)}</td>
                    <td className={pnlClass(row.unrealized_pnl)}>{signed(row.unrealized_pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section className="panel">
          <span className="label">Broker registry</span>
          <div className="registry" style={{ marginTop: 10 }}>
            {data?.registry.map((broker) => (
              <span key={broker.id} className={broker.status === "connected" ? "on" : ""}>
                {broker.label} · {broker.status}
                {broker.live_trading ? " · live" : ""}
              </span>
            ))}
          </div>
          <p className="note" style={{ marginTop: 12 }}>
            {data?.feed.disclaimer} Pre-trade workflow: {data?.orchestration ?? "…"}.
          </p>
        </section>
      </div>
    </section>
  );
}

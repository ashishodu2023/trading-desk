import { useCallback, useState } from "react";
import { api, Dashboard as DashboardData } from "../api";
import { cashLabel, connectHint, equityLabel, hasLiveBalances, pnlLabel } from "../balances";
import { Tick } from "../components/Tick";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { EmptyState, ErrorBanner } from "../components/States";
import { money, pnlClass, signed, shares } from "../format";

function brokerStatusLabel(status: string | undefined, connected?: boolean): string {
  const raw = (status || "").toLowerCase();
  if (raw === "paper") return connected === false ? "not connected" : "connected";
  if (raw === "ready" || raw === "reachable") return "ready";
  if (raw === "connected") return "connected";
  if (raw === "not_connected") return "not connected";
  if (!raw) return "—";
  return raw.includes("paper") ? (connected === false ? "not connected" : "ready") : status || "—";
}

export function Dashboard({
  onOpenApprovals,
  onOpenBrokers,
}: {
  onOpenApprovals: () => void;
  onOpenBrokers?: () => void;
}) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setData(await api.dashboard());
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dashboard failed");
    }
  }

  const refresh = useCallback(() => {
    void load();
  }, []);

  useVisibleInterval(() => {
    refresh();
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
      setError(err instanceof Error ? err.message : "ORB propose failed");
    } finally {
      setBusy(false);
    }
  }

  const live = hasLiveBalances(data?.account);
  const hint = connectHint(data?.account);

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
      {!live && data && (
        <EmptyState
          title="Connect broker"
          detail="Account equity and cash stay blank until Alpaca credentials connect and real balances load."
          actionLabel={onOpenBrokers ? "Open Brokers" : undefined}
          onAction={onOpenBrokers}
        />
      )}
      <div className="grid">
        <article className="card">
          <span className="label">Account equity</span>
          <strong><Tick value={data ? equityLabel(data.account) : "—"} /></strong>
          {!live && <p className="note">{hint}</p>}
        </article>
        <article className="card">
          <span className="label">Cash</span>
          <strong><Tick value={data ? cashLabel(data.account) : "—"} /></strong>
          {!live && <p className="note">{hint}</p>}
        </article>
        <article className="card">
          <span className="label">Today P&L</span>
          <strong className={live && data?.account.today_pnl ? pnlClass(data.account.today_pnl) : ""}>
            <Tick value={data ? pnlLabel(data.account) : "—"} />
          </strong>
        </article>
        <article className="card">
          <span className="label">Broker status</span>
          <strong>{brokerStatusLabel(data?.broker?.status, data?.broker?.connected)}</strong>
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
            <EmptyState title="Flat book" detail="Approve a proposal to open a position. A signal never places an order." />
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
              <span key={broker.id} className={broker.status === "connected" || broker.status === "ready" ? "on" : ""}>
                {broker.label} · {brokerStatusLabel(broker.status)}
                {broker.live_trading ? " · live data" : ""}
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

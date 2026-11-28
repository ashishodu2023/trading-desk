import { useState } from "react";
import { api, Dashboard, Position } from "../api";
import { cashLabel, connectHint, equityLabel, hasLiveBalances, pnlLabel } from "../balances";
import { Tick } from "../components/Tick";
import { EmptyState, ErrorBanner } from "../components/States";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { money, pnlClass, signed, shares } from "../format";

export function Positions({ onOpenBrokers }: { onOpenBrokers?: () => void }) {
  const [rows, setRows] = useState<Position[]>([]);
  const [account, setAccount] = useState<Dashboard["account"] | null>(null);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const payload = await api.positions();
      setRows(payload.positions);
      setAccount(payload.account);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Positions failed");
    } finally {
      setLoaded(true);
    }
  }

  useVisibleInterval(() => {
    void load();
  }, 12_000);

  const live = hasLiveBalances(account);
  const hint = connectHint(account);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Portfolio</h1>
          <p>
            {live
              ? "Broker balances and marks from the connected account."
              : "Connect a broker to load real equity and cash. Until then balances stay blank."}
          </p>
        </div>
      </div>
      <ErrorBanner message={error} />
      {!live && loaded && (
        <EmptyState
          title="Connect broker"
          detail="Portfolio equity and cash stay blank until Alpaca credentials connect."
          actionLabel={onOpenBrokers ? "Open Brokers" : undefined}
          onAction={onOpenBrokers}
        />
      )}
      <div className="grid">
        <article className="card">
          <span className="label">Account equity</span>
          <strong><Tick value={equityLabel(account)} /></strong>
          {!live && <p className="note">{hint}</p>}
        </article>
        <article className="card">
          <span className="label">Cash</span>
          <strong><Tick value={cashLabel(account)} /></strong>
          {!live && <p className="note">{hint}</p>}
        </article>
        <article className="card">
          <span className="label">Today P&amp;L</span>
          <strong className={live && account?.today_pnl ? pnlClass(account.today_pnl) : ""}>
            <Tick value={pnlLabel(account)} />
          </strong>
        </article>
      </div>
      <section className="panel table-wrap">
        {loaded && rows.length === 0 && <EmptyState title="No open positions" detail="The book is flat." />}
        {!loaded && !error && <EmptyState title="Loading portfolio" detail="Reading open positions." />}
        {rows.length > 0 && (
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
              {rows.map((row) => (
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
    </section>
  );
}

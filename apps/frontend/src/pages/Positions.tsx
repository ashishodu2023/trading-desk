import { useCallback, useState } from "react";
import { api, Dashboard, Position } from "../api";
import { Tick } from "../components/Tick";
import { EmptyState, ErrorBanner } from "../components/States";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { money, pnlClass, signed, shares } from "../format";

export function Positions() {
  const [rows, setRows] = useState<Position[]>([]);
  const [account, setAccount] = useState<Dashboard["account"] | null>(null);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const payload = await api.positions();
      setRows(payload.positions);
      setAccount(payload.account);
      setError("");
      setLoaded(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Positions failed");
      setLoaded(true);
    }
  }, []);

  useVisibleInterval(() => {
    void load();
  }, 12_000);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Portfolio</h1>
          <p>Same local book as the dashboard, marked on the shared delayed quote.</p>
        </div>
      </div>
      <ErrorBanner message={error} />
      <div className="grid">
        <article className="card">
          <span className="label">Account equity</span>
          <strong><Tick value={account ? money(account.equity) : "—"} /></strong>
        </article>
        <article className="card">
          <span className="label">Cash</span>
          <strong><Tick value={account ? money(account.cash) : "—"} /></strong>
        </article>
        <article className="card">
          <span className="label">Today P&L</span>
          <strong className={account ? pnlClass(account.today_pnl) : ""}>
            <Tick value={account ? signed(account.today_pnl) : "—"} />
          </strong>
        </article>
      </div>
      <section className="panel table-wrap">
        {loaded && rows.length === 0 && (
          <EmptyState title="No open positions" detail="The book is flat. Cash is still the whole account." />
        )}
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

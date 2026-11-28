import { useCallback, useEffect, useState } from "react";
import { api, Dashboard, Position } from "../api";
import { cashLabel, connectHint, equityLabel, hasLiveBalances, pnlLabel } from "../balances";
import { Tick } from "../components/Tick";
import { EmptyState, ErrorBanner } from "../components/States";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { money, pnlClass, signed, shares } from "../format";

export function Positions() {
  const [rows, setRows] = useState<Position[]>([]);
  const [account, setAccount] = useState<Dashboard["account"] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const payload = await api.positions();
        if (!cancelled) {
          setRows(payload.positions);
          setAccount(payload.account);
          setError("");
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Positions failed");
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  useVisibleInterval(() => {
    void load();
  }, 12_000);

  const live = hasLiveBalances(account);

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
      {!live && <EmptyState title="Connect broker" detail="Portfolio dollars appear only after Alpaca credentials connect." />}
      <div className="metrics">
        <div>
          <span>Equity</span>
          <strong><Tick value={equityLabel(account)} /></strong>
          {!live && <p className="note">{connectHint(account)}</p>}
        </div>
        <div>
          <span>Cash</span>
          <strong><Tick value={cashLabel(account)} /></strong>
        </div>
        <div>
          <span>Today P&amp;L</span>
          <strong className={live && account?.today_pnl ? pnlClass(account.today_pnl) : ""}>
            <Tick value={pnlLabel(account)} />
          </strong>
        </div>
      </div>
      <ErrorBanner message={error} />
      <section className="panel table-wrap">
        {rows.length === 0 && <EmptyState title="No open positions" detail="The book is flat." />}
        {rows.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Class</th>
                <th>Qty</th>
                <th>Avg</th>
                <th>Mark</th>
                <th>Value</th>
                <th>Unrealized</th>
                <th>Realized</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.symbol}>
                  <td>{row.symbol}</td>
                  <td>{row.asset_class ?? "—"}</td>
                  <td>{shares(row.quantity)}</td>
                  <td>{money(row.avg_price)}</td>
                  <td>{money(row.mark)}</td>
                  <td>{money(row.market_value)}</td>
                  <td className={pnlClass(row.unrealized_pnl)}>{signed(row.unrealized_pnl)}</td>
                  <td className={pnlClass(row.realized_pnl)}>{signed(row.realized_pnl)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}

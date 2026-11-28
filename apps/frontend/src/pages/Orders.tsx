import { useEffect, useState } from "react";
import { api, PaperOrder } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money, shares, when } from "../format";

export function Orders() {
  const [rows, setRows] = useState<PaperOrder[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const payload = await api.orders();
        if (!cancelled) {
          setRows(payload.orders);
          setError("");
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Orders failed");
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Orders</h1>
          <p>Paper fills only. The broker column stays paper, and live trading stays off.</p>
        </div>
      </div>
      <ErrorBanner message={error} />
      <section className="panel table-wrap">
        {rows.length === 0 && (
          <EmptyState title="No paper orders" detail="Approving a proposal is the only way an order is created." />
        )}
        {rows.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Symbol</th>
                <th>Side</th>
                <th>Qty</th>
                <th>Status</th>
                <th>Filled</th>
                <th>Leaves</th>
                <th>Fill</th>
                <th>Broker</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((order) => (
                <tr key={order.id}>
                  <td>{when(order.created_at)}</td>
                  <td>{order.symbol}</td>
                  <td>{order.side}</td>
                  <td>{shares(order.quantity)}</td>
                  <td>{order.partial ? "partial" : order.status}</td>
                  <td>{shares(order.filled_qty)}</td>
                  <td>{shares(order.leaves_qty ?? "0")}</td>
                  <td>{order.avg_fill_price ? money(order.avg_fill_price) : "—"}</td>
                  <td>{order.broker}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}

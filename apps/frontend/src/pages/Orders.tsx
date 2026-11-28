import { useCallback, useState } from "react";
import { api, PaperOrder } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { useVisibleInterval } from "../hooks/useVisibleInterval";
import { money, shares, when } from "../format";

export function Orders() {
  const [rows, setRows] = useState<PaperOrder[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const payload = await api.orders();
      setRows(payload.orders);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Orders failed");
    }
  }, []);

  useVisibleInterval(() => {
    void load();
  }, 10_000);

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Orders</h1>
          <p>Fills land here only after an approved proposal. Live venues stay off.</p>
        </div>
      </div>
      <ErrorBanner message={error} />
      <section className="panel table-wrap">
        {rows.length === 0 && (
          <EmptyState title="No orders" detail="Approving a proposal is the only way an order is created." />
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
                  <td>{order.broker === "paper" ? "local" : order.broker}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}

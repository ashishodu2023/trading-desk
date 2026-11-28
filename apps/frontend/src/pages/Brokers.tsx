import { useEffect, useState } from "react";
import { AlpacaPaper, api, BrokerRow, Proposal } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

export function Brokers() {
  const [rows, setRows] = useState<BrokerRow[]>([]);
  const [alpaca, setAlpaca] = useState<AlpacaPaper | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .brokers()
      .then((payload) => {
        setRows(payload.brokers);
        setAlpaca(payload.alpaca_paper ?? null);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  const missing = alpaca ? !alpaca.credentials : true;

  async function sendApproved() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const payload = await api.proposals();
      const approved = payload.proposals.find((row: Proposal) => row.status === "approved");
      if (!approved) {
        setError("No approved proposal is available. Approve one on this desk first.");
        return;
      }
      const result = await api.alpacaPaperOrder(approved.id, approved.proposal_hash);
      setNotice(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Alpaca paper did not accept the order.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Paper only</p>
          <h1>Broker connections</h1>
        </div>
      </header>
      <p className="muted">
        Live trading stays off. The local paper book does not need a broker key. Alpaca is used only when paper credentials are set, and only after a person approves the proposal.
      </p>
      <ErrorBanner message={error} />
      {notice && <p className="receipt">{notice}</p>}
      {missing && (
        <EmptyState
          title="Paper credentials are not set"
          detail="Alpaca stays not connected. Set ALPACA_API_KEY, ALPACA_SECRET_KEY, and ALPACA_PAPER_BASE_URL to the paper host. Live orders stay off."
        />
      )}
      {alpaca?.connected && alpaca.account && (
        <>
          <div className="grid">
            <article className="card">
              <span className="label">Alpaca paper equity</span>
              <strong>{money(alpaca.account.equity ?? "")}</strong>
            </article>
            <article className="card">
              <span className="label">Alpaca paper cash</span>
              <strong>{money(alpaca.account.cash ?? "")}</strong>
            </article>
            <article className="card">
              <span className="label">Live trading</span>
              <strong>Off</strong>
            </article>
          </div>
          <section className="panel table-wrap">
            <h2>Alpaca paper positions</h2>
            {alpaca.positions.length === 0 && <EmptyState title="No Alpaca paper positions" detail="The paper account has no open positions." />}
            {alpaca.positions.length > 0 && (
              <table>
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Quantity</th>
                    <th>Market value</th>
                  </tr>
                </thead>
                <tbody>
                  {alpaca.positions.map((row) => (
                    <tr key={row.symbol}>
                      <td>{row.symbol}</td>
                      <td>{row.quantity}</td>
                      <td>{money(row.market_value ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <button className="edit-toggle" disabled={busy} onClick={sendApproved}>
              {busy ? "Checking…" : "Send an approved proposal to Alpaca paper"}
            </button>
          </section>
        </>
      )}
      {rows.length === 0 && !error && <EmptyState title="No brokers" detail="The registry has not loaded. Live venues stay disconnected." />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Broker</th>
              <th>Status</th>
              <th>Mode</th>
              <th>Live trading</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.label}</td>
                <td>{row.status}</td>
                <td>{row.mode ?? (row.id === "paper" ? "paper" : "—")}</td>
                <td>{row.live_trading ? "on" : "off"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

import { useEffect, useState } from "react";
import { AlpacaPaper, api, BrokerRow, Proposal } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

type DraftMap = Record<string, Record<string, string>>;

export function Brokers() {
  const [rows, setRows] = useState<BrokerRow[]>([]);
  const [alpaca, setAlpaca] = useState<AlpacaPaper | null>(null);
  const [chartUrl, setChartUrl] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [drafts, setDrafts] = useState<DraftMap>({});

  async function load() {
    const payload = await api.brokers();
    setRows(payload.brokers);
    setAlpaca(payload.alpaca_paper ?? null);
    setChartUrl(payload.chart_desk_url ?? "");
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message));
  }, []);

  const missing = alpaca ? !alpaca.credentials : true;

  function setField(brokerId: string, field: string, value: string) {
    setDrafts((prev) => ({
      ...prev,
      [brokerId]: { ...(prev[brokerId] ?? {}), [field]: value },
    }));
  }

  async function onSave(broker: BrokerRow) {
    setBusy(`save:${broker.id}`);
    setError("");
    setNotice("");
    try {
      const fields = drafts[broker.id] ?? {};
      const result = await api.saveBrokerCredentials(broker.id, fields);
      setNotice(result.message);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save credentials");
    } finally {
      setBusy("");
    }
  }

  async function onTest(broker: BrokerRow) {
    setBusy(`test:${broker.id}`);
    setError("");
    setNotice("");
    try {
      const result = await api.testBroker(broker.id);
      setNotice(result.message);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connectivity test failed");
    } finally {
      setBusy("");
    }
  }

  async function sendApproved() {
    setBusy("alpaca-order");
    setError("");
    setNotice("");
    try {
      const payload = await api.proposals();
      const approved = payload.proposals.find((row: Proposal) => row.status === "approved");
      if (!approved) {
        setError("No approved proposal is available. Approve one in Daymark first.");
        return;
      }
      const result = await api.alpacaPaperOrder(approved.id, approved.proposal_hash);
      setNotice(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Alpaca paper did not accept the order.");
    } finally {
      setBusy("");
    }
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Paper only</p>
          <h1>Broker connections</h1>
          <p>Save keys locally, test connectivity, keep live trading off.</p>
        </div>
        {chartUrl ? (
          <a className="btn" href={chartUrl} target="_blank" rel="noreferrer">
            Standalone chart desk
          </a>
        ) : null}
      </header>
      <p className="muted">
        Live trading stays off. The local paper book does not need a broker key. Alpaca is used only when paper
        credentials are set, and only after a person approves the proposal.
      </p>
      <ErrorBanner message={error} />
      {notice && <p className="receipt">{notice}</p>}
      {missing && (
        <EmptyState
          title="Paper credentials are not set"
          detail="Alpaca stays not connected. Enter keys below or set ALPACA_API_KEY, ALPACA_SECRET_KEY, and ALPACA_PAPER_BASE_URL to the paper host. Live orders stay off."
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
            {alpaca.positions.length === 0 && (
              <EmptyState title="No Alpaca paper positions" detail="The paper account has no open positions." />
            )}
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
            <button className="edit-toggle" disabled={!!busy} onClick={() => void sendApproved()}>
              {busy === "alpaca-order" ? "Checking…" : "Send an approved proposal to Alpaca paper"}
            </button>
          </section>
        </>
      )}
      {rows.length === 0 && !error && (
        <EmptyState title="No brokers" detail="The registry has not loaded. Live venues stay disconnected." />
      )}
      <div className="stack">
        {rows.map((row) => {
          const fields = row.fields ?? [];
          const canKeys = fields.length > 0 || row.supports_key_entry;
          return (
            <article key={row.id} className="panel">
              <div className="split">
                <div>
                  <h2>{row.label}</h2>
                  <p className="muted">
                    {row.status}
                    {row.mode ? ` · ${row.mode}` : ""}
                    {row.credentials ? " · credentials saved" : ""}
                    {row.live_trading ? " · live on" : " · live off"}
                  </p>
                  {row.message ? <p className="note">{row.message}</p> : null}
                </div>
                <div className="row" style={{ marginTop: 0 }}>
                  <button className="btn" disabled={!!busy} onClick={() => void onTest(row)}>
                    {busy === `test:${row.id}` ? "Testing…" : "Test"}
                  </button>
                </div>
              </div>
              {canKeys && (
                <form
                  className="edit-box"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void onSave(row);
                  }}
                >
                  {fields.map((field) => (
                    <label key={field}>
                      {field.replace(/_/g, " ")}
                      <input
                        type={field.toLowerCase().includes("secret") || field.toLowerCase().includes("pass") ? "password" : "text"}
                        autoComplete="off"
                        value={drafts[row.id]?.[field] ?? ""}
                        onChange={(event) => setField(row.id, field, event.target.value)}
                      />
                    </label>
                  ))}
                  <button className="primary" type="submit" disabled={!!busy}>
                    {busy === `save:${row.id}` ? "Saving…" : "Save credentials"}
                  </button>
                </form>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}

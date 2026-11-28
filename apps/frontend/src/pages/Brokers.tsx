import { useEffect, useState } from "react";
import { AlpacaPaper, api, BrokerRow, Proposal } from "../api";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

type DraftMap = Record<string, Record<string, string>>;

function statusLabel(status: string | undefined): string {
  const raw = (status || "").toLowerCase();
  if (raw === "paper" || raw === "ready" || raw === "connected" || raw === "reachable") return raw === "paper" ? "connected" : raw === "reachable" ? "ready" : raw;
  if (raw === "not_connected") return "not connected";
  if (!raw) return "—";
  // Never surface legacy "paper" wording in the desk.
  return raw.includes("paper") ? "ready" : status || "—";
}

function modeLabel(mode: string | undefined, connected: boolean): string {
  const raw = (mode || "").toLowerCase();
  if (!raw || raw === "paper" || raw === "stub") {
    return connected ? "ready" : "";
  }
  return raw;
}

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
    setAlpaca(payload.alpaca ?? payload.alpaca_paper ?? null);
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
      // Backend probes Alpaca on save; refresh list so status / balances update.
      setNotice(result.message);
      setDrafts((prev) => ({ ...prev, [broker.id]: {} }));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save credentials");
    } finally {
      setBusy("");
    }
  }

  async function onTest(broker: BrokerRow) {
    if (broker.id === "local") {
      setNotice("Stampfill local book is always available. No API keys required.");
      return;
    }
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
        setError("No approved proposal is available. Approve one in Stampfill first.");
        return;
      }
      const result = await api.alpacaPaperOrder(approved.id, approved.proposal_hash);
      setNotice(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Alpaca did not accept the order.");
    } finally {
      setBusy("");
    }
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Approval required</p>
          <h1>Broker connections</h1>
          <p>Save Alpaca API keys, test connectivity, load balances / positions / quotes. Orders still need approval.</p>
        </div>
        {chartUrl ? (
          <a className="btn" href={chartUrl} target="_blank" rel="noreferrer">
            Standalone chart desk
          </a>
        ) : null}
      </header>
      <p className="muted">
        Enter Alpaca keys below to connect. Balances and quotes come from the broker API after a successful test.
      </p>
      <ErrorBanner message={error} />
      {notice && <p className="receipt">{notice}</p>}
      {missing && (
        <EmptyState
          title="Alpaca credentials are not set"
          detail="Enter api_key, api_secret, and optional base_url (defaults to the Alpaca practice host). Live order routing stays gated by approval."
        />
      )}
      {alpaca?.connected && alpaca.account && (
        <>
          <div className="grid">
            <article className="card">
              <span className="label">Account equity</span>
              <strong>{money(alpaca.account.equity ?? "")}</strong>
            </article>
            <article className="card">
              <span className="label">Cash</span>
              <strong>{money(alpaca.account.cash ?? "")}</strong>
            </article>
            <article className="card">
              <span className="label">Status</span>
              <strong>{statusLabel(alpaca.status)}</strong>
            </article>
          </div>
          <section className="panel table-wrap">
            <h2>Alpaca positions</h2>
            {alpaca.positions.length === 0 && (
              <EmptyState title="No Alpaca positions" detail="The connected account has no open positions." />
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
            {(alpaca.quotes?.length ?? 0) > 0 && (
              <>
                <h2 style={{ marginTop: 16 }}>Alpaca quotes</h2>
                <table>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Bid</th>
                      <th>Ask</th>
                      <th>Last</th>
                      <th>Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {alpaca.quotes!.map((row) => (
                      <tr key={row.symbol}>
                        <td>{row.symbol}</td>
                        <td>{money(row.bid)}</td>
                        <td>{money(row.ask)}</td>
                        <td>{money(row.last)}</td>
                        <td>{row.source}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            <button className="edit-toggle" disabled={!!busy} onClick={() => void sendApproved()}>
              {busy === "alpaca-order" ? "Checking…" : "Send an approved proposal to Alpaca"}
            </button>
          </section>
        </>
      )}
      {rows.length === 0 && !error && (
        <EmptyState title="No brokers" detail="The registry has not loaded." />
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
                    {statusLabel(row.status)}
                    {(() => {
                      const connected = !!(row.connected || row.status === "connected" || row.status === "ready");
                      const mode = modeLabel(row.mode, connected);
                      return mode ? ` · ${mode}` : "";
                    })()}
                    {row.credentials ? " · credentials saved" : ""}
                    {row.live_trading ? " · live data" : ""}
                  </p>
                  {row.message ? <p className="note">{row.message}</p> : null}
                </div>
                <div className="row" style={{ marginTop: 0 }}>
                  {row.id !== "local" ? (
                    <button className="btn" disabled={!!busy} onClick={() => void onTest(row)}>
                      {busy === `test:${row.id}` ? "Connecting…" : "Connect"}
                    </button>
                  ) : (
                    <span className="pill">Connected</span>
                  )}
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
                        placeholder={
                          field === "base_url"
                            ? "https://paper-api.alpaca.markets"
                            : field === "api_key"
                              ? "PK…"
                              : field === "api_secret"
                                ? "Secret key"
                                : ""
                        }
                        value={drafts[row.id]?.[field] ?? ""}
                        onChange={(event) => setField(row.id, field, event.target.value)}
                      />
                    </label>
                  ))}
                  <button className="primary" type="submit" disabled={!!busy}>
                    {busy === `save:${row.id}` ? "Connecting…" : "Save & connect"}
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

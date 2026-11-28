import { useEffect, useState } from "react";
import { api, Proposal } from "../api";
import { Countdown } from "../components/Countdown";
import { OrbChart } from "../components/OrbChart";
import { EmptyState, ErrorBanner } from "../components/States";
import { money, shares } from "../format";

function riskClass(outcome: string): string {
  if (outcome === "PASS") return "pass";
  if (outcome === "PASS_WITH_WARNING") return "warn";
  return "reject";
}

function skewFrom(serverNow: string): number {
  const parsed = Date.parse(serverNow);
  if (Number.isNaN(parsed)) return 0;
  return Date.now() - parsed;
}

export function Approvals({ onViewOrders }: { onViewOrders: () => void }) {
  const [rows, setRows] = useState<Proposal[]>([]);
  const [skew, setSkew] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [error, setError] = useState("");
  const [receipt, setReceipt] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState({ quantity: "", stop_price: "", target_price: "" });
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const payload = await api.proposals();
      setRows(payload.proposals);
      setSkew(skewFrom(payload.server_now));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load proposals");
    }
  }

  useEffect(() => {
    void load();
    const poll = window.setInterval(() => void load(), 1000);
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => {
      window.clearInterval(poll);
      window.clearInterval(tick);
    };
  }, []);

  function secondsLeft(proposal: Proposal): number {
    const expiry = Date.parse(proposal.expires_at);
    if (Number.isNaN(expiry)) return proposal.seconds_remaining;
    return Math.max(0, Math.floor((expiry - (now - skew)) / 1000));
  }

  function openEdit(proposal: Proposal) {
    setEditing(proposal.id);
    setDraft({
      quantity: String(Number(proposal.quantity)),
      stop_price: proposal.stop_price,
      target_price: proposal.target_price,
    });
  }

  async function runCycle() {
    setBusy(true);
    try {
      await api.cycle();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cycle failed");
    } finally {
      setBusy(false);
    }
  }

  async function runOrbDemo() {
    setBusy(true);
    setError("");
    try {
      const result = await api.orbDemoPropose();
      const id = result.proposal?.proposal_id;
      setReceipt(
        result.ok
          ? `ORB paper sample minted proposal ${id ?? "—"}${result.chart_url ? ` · chart ${result.chart_url}` : ""}. Approve still required before any paper fill.`
          : result.orb?.reason || "ORB sample did not mint a proposal.",
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ORB sample propose failed");
    } finally {
      setBusy(false);
    }
  }

  async function onApprove(proposal: Proposal) {
    setBusy(true);
    setError("");
    try {
      const result = await api.approve(proposal.id, proposal.proposal_hash);
      const fill = result.order?.avg_fill_price ? money(result.order.avg_fill_price) : "—";
      const pnl = result.account ? money(result.account.today_pnl) : "—";
      setReceipt(
        `Paper fill ${result.order?.client_order_id ?? ""} at ${fill}. Cash ${
          result.account ? money(result.account.cash) : "—"
        }. Today P&L ${pnl}.`,
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approve failed");
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function onReject(proposal: Proposal) {
    setBusy(true);
    setError("");
    try {
      await api.reject(proposal.id, proposal.proposal_hash);
      setReceipt("Proposal rejected. No paper order was created.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed");
    } finally {
      setBusy(false);
    }
  }

  async function onEdit(proposal: Proposal) {
    setBusy(true);
    setError("");
    try {
      const result = await api.edit(proposal.id, proposal.proposal_hash, draft.quantity, draft.stop_price, draft.target_price);
      setReceipt(result.message);
      setEditing(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Edit failed");
    } finally {
      setBusy(false);
    }
  }

  const open = rows.filter((row) => row.status === "pending" || row.status === "blocked");
  const history = rows.filter((row) => row.status !== "pending" && row.status !== "blocked");

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Approval center</h1>
          <p>Approve, reject, and edit are separate actions. Approve rechecks the hash, the clock, the quote, and risk before a paper fill.</p>
        </div>
        <div className="row" style={{ marginTop: 0 }}>
          <button className="btn" disabled={busy} onClick={() => void runOrbDemo()}>
            {busy ? "Working…" : "ORB paper propose"}
          </button>
          <button className="btn primary" disabled={busy} onClick={() => void runCycle()}>
            {busy ? "Working…" : "Run paper cycle"}
          </button>
        </div>
      </div>
      <ErrorBanner message={error} />
      {receipt && (
        <div className="panel receipt" style={{ marginBottom: 12 }}>
          <p>{receipt}</p>
          <button className="btn" style={{ marginTop: 8 }} onClick={onViewOrders}>
            View paper orders
          </button>
        </div>
      )}
      <OrbChart symbol={open[0]?.symbol || "SPY"} height={280} compact />
      <div className="stack">
        {open.length === 0 && (
          <EmptyState
            title="Nothing is waiting"
            detail="Run a paper cycle to mint a signal and a proposal. A signal does not place an order."
          />
        )}
        {open.map((proposal) => {
          const left = secondsLeft(proposal);
          const expired = left <= 0 || proposal.status === "expired";
          const blocked = proposal.risk_outcome === "REJECT" || proposal.risk_outcome === "HALT_NEW_ENTRIES" || proposal.status === "blocked";
          return (
            <article className={`panel proposal${expired ? " expired" : ""}${blocked ? " blocked" : ""}`} key={proposal.id}>
              <div>
                <div className="meta">
                  <span className={`badge ${riskClass(proposal.risk_outcome)}`}>{proposal.risk_outcome}</span>
                  <span>{proposal.order_type}</span>
                  <span className="badge quiet">
                    {proposal.quote?.source && !["demo_delayed", "paper_sample", "offline_demo"].includes(proposal.quote.source)
                      ? `Quote · ${proposal.quote.source}`
                      : "Paper / delayed"}
                  </span>
                  {expired && <span className="stamp">EXPIRED</span>}
                  {blocked && !expired && <span className="stamp">BLOCKED</span>}
                </div>
                <h2>
                  {proposal.symbol} {proposal.asset_class ?? "instrument"} {proposal.side} {shares(proposal.quantity)}
                </h2>
                <p className="note">{proposal.instrument_name}</p>
                <div className="facts">
                  <div className="fact">
                    <span>Bid / ask / last{proposal.quote?.source ? ` · ${proposal.quote.source}` : ""}</span>
                    <b>
                      {proposal.quote
                        ? `${money(proposal.quote.bid)} / ${money(proposal.quote.ask)} / ${money(proposal.quote.last)}`
                        : money(proposal.reference_price)}
                    </b>
                  </div>
                  <div className="fact">
                    <span>Max loss</span>
                    <b>{money(proposal.max_loss)}</b>
                  </div>
                  <div className="fact">
                    <span>Reward</span>
                    <b>{money(proposal.reward)}</b>
                  </div>
                </div>
                <p className="note">
                  Stop {money(proposal.stop_price)} · target {money(proposal.target_price)} · ref {money(proposal.reference_price)}
                  {proposal.quote ? ` · NY session ${proposal.quote.session}` : ""}
                </p>
                <div className="reasons">
                  {proposal.risk_reasons.map((reason) => (
                    <p key={reason.code} className={`reason ${reason.severity}`}>
                      {reason.code === "DEMO_DELAYED_FEED" ? "PAPER_DELAYED_FEED" : reason.code}: {reason.message}
                    </p>
                  ))}
                </div>
                {editing === proposal.id && (
                  <form
                    className="edit-box"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void onEdit(proposal);
                    }}
                  >
                    <label>
                      Quantity
                      <input value={draft.quantity} onChange={(event) => setDraft({ ...draft, quantity: event.target.value })} />
                    </label>
                    <label>
                      Stop
                      <input value={draft.stop_price} onChange={(event) => setDraft({ ...draft, stop_price: event.target.value })} />
                    </label>
                    <label>
                      Target
                      <input value={draft.target_price} onChange={(event) => setDraft({ ...draft, target_price: event.target.value })} />
                    </label>
                    <button className="revalidate" type="submit" disabled={busy}>
                      Revalidate terms
                    </button>
                  </form>
                )}
              </div>
              <div className="decision">
                <div>
                  <span className="label">Expires</span>
                  <Countdown seconds={left} late={expired} />
                </div>
                <button className="approve" disabled={busy || expired || blocked} onClick={() => void onApprove(proposal)}>
                  Approve paper order
                </button>
                <button className="reject" disabled={busy} onClick={() => void onReject(proposal)}>
                  Reject
                </button>
                <button className="edit-toggle" disabled={busy} onClick={() => (editing === proposal.id ? setEditing(null) : openEdit(proposal))}>
                  {editing === proposal.id ? "Close editor" : "Edit terms"}
                </button>
                <p className="note">Approval is idempotent. A second click will not create another paper order.</p>
              </div>
            </article>
          );
        })}
        {history.length > 0 && (
          <section className="panel table-wrap">
            <h2>Recent decisions</h2>
            <table>
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Status</th>
                  <th>Risk</th>
                  <th>Qty</th>
                </tr>
              </thead>
              <tbody>
                {history.map((proposal) => (
                  <tr key={proposal.id}>
                    <td>
                      {proposal.symbol} {proposal.side}
                    </td>
                    <td>{proposal.status === "expired" ? <span className="stamp">EXPIRED</span> : proposal.status}</td>
                    <td>{proposal.risk_outcome}</td>
                    <td>{shares(proposal.quantity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>
    </section>
  );
}

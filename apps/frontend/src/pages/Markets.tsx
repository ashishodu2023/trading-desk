import { useEffect, useState } from "react";
import { api, MarketRow } from "../api";
import { OrbChart } from "../components/OrbChart";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

function sourceLabel(row: MarketRow): string {
  const raw = (row.source || "").toLowerCase();
  if (raw === "alpaca") return "alpaca";
  if (raw === "yahoo") return "yahoo";
  if (row.demo || raw === "paper_sample" || raw === "demo_delayed" || raw === "offline_demo") return "paper sample";
  return row.source || "—";
}

export function Markets() {
  const [rows, setRows] = useState<MarketRow[]>([]);
  const [note, setNote] = useState("");
  const [feedSource, setFeedSource] = useState("");
  const [error, setError] = useState("");
  const [focus, setFocus] = useState("SPY");

  useEffect(() => {
    api
      .markets()
      .then((payload) => {
        setRows(payload.markets);
        setNote(payload.feed);
        setFeedSource(payload.source || "");
        const firstEquity = payload.markets.find((row) => row.asset_class === "equity" || row.asset_class === "etf");
        if (firstEquity) setFocus(firstEquity.symbol);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Public market data</p>
          <h1>Markets</h1>
          <p>
            Bid / ask / last from the public feed{feedSource ? ` (${feedSource})` : ""}. Falls back to paper sample only if
            the API fails.
          </p>
        </div>
      </header>
      <ErrorBanner message={error} />
      <OrbChart symbol={focus} height={300} compact />
      {rows.length === 0 && !error && <EmptyState title="No markets" detail="The market catalog is empty or has not loaded." />}
      <p className="muted">{note.replace(/\b[Dd]emo\b/g, "delayed")}</p>
      <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Symbol</th>
            <th>Class</th>
            <th>Session</th>
            <th>Bid</th>
            <th>Ask</th>
            <th>Last</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.symbol} className={row.symbol === focus ? "is-focus" : ""} onClick={() => setFocus(row.symbol)} style={{ cursor: "pointer" }}>
              <td>
                {row.symbol}
                <div className="muted">{row.name}</div>
              </td>
              <td>{row.asset_class}</td>
              <td>{row.session ?? "—"}</td>
              <td>{row.bid ? money(row.bid) : "—"}</td>
              <td>{row.ask ? money(row.ask) : "—"}</td>
              <td>{row.last ? money(row.last) : "—"}</td>
              <td>{sourceLabel(row)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </section>
  );
}

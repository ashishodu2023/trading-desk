import { useEffect, useState } from "react";
import { api, MarketRow } from "../api";
import { OrbChart } from "../components/OrbChart";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";

export function Markets() {
  const [rows, setRows] = useState<MarketRow[]>([]);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [focus, setFocus] = useState("SPY");

  useEffect(() => {
    api
      .markets()
      .then((payload) => {
        setRows(payload.markets);
        setNote(payload.feed);
        const firstEquity = payload.markets.find((row) => row.asset_class === "equity" || row.asset_class === "etf");
        if (firstEquity) setFocus(firstEquity.symbol);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Paper feeds</p>
          <h1>Markets</h1>
        </div>
      </header>
      <ErrorBanner message={error} />
      <OrbChart symbol={focus} height={300} compact />
      {rows.length === 0 && !error && <EmptyState title="No markets" detail="The market catalog has not loaded." />}
      <p className="muted">{note.replace(/\b[Dd]emo\b/g, "paper")}</p>
      <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Symbol</th>
            <th>Class</th>
            <th>Session</th>
            <th>Last</th>
            <th>Multiplier</th>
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
              <td>{row.last ? money(row.last) : "—"}</td>
              <td>{row.multiplier}</td>
              <td>{row.demo ? "paper" : row.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </section>
  );
}

import { useEffect, useMemo, useState } from "react";
import { api, MarketRow } from "../api";
import { OrbChart } from "../components/OrbChart";
import { SymbolPicker } from "../components/SymbolPicker";
import { EmptyState, ErrorBanner } from "../components/States";
import { money } from "../format";
import { SUGGESTED_SYMBOLS } from "../symbols";

function isPublicSource(row: MarketRow): boolean {
  const raw = (row.source || "").toLowerCase();
  return raw === "alpaca" || raw === "yahoo" || raw === "stooq";
}

function sourceLabel(row: MarketRow): string {
  const raw = (row.source || "").toLowerCase();
  if (raw === "alpaca" || raw === "yahoo" || raw === "stooq") return raw;
  if (row.demo || raw === "paper_sample" || raw === "demo_delayed" || raw === "offline_demo") return "unavailable";
  return row.source || "—";
}

export function Markets() {
  const [rows, setRows] = useState<MarketRow[]>([]);
  const [note, setNote] = useState("");
  const [feedSource, setFeedSource] = useState("");
  const [error, setError] = useState("");
  const [focus, setFocus] = useState("");
  const [lookup, setLookup] = useState<{ symbol: string; bid?: string; ask?: string; last?: string; source?: string } | null>(null);

  useEffect(() => {
    api
      .markets()
      .then((payload) => {
        setRows(payload.markets);
        setNote(payload.feed);
        setFeedSource(payload.source || "");
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!focus) {
      setLookup(null);
      return;
    }
    const fromTable = rows.find((row) => row.symbol === focus && isPublicSource(row));
    if (fromTable) {
      setLookup({
        symbol: focus,
        bid: fromTable.bid ?? undefined,
        ask: fromTable.ask ?? undefined,
        last: fromTable.last ?? undefined,
        source: fromTable.source ?? undefined,
      });
      return;
    }
    let cancelled = false;
    api
      .quote(focus)
      .then((payload) => {
        if (cancelled) return;
        setLookup({
          symbol: payload.symbol,
          bid: payload.bid,
          ask: payload.ask,
          last: payload.last,
          source: payload.source,
        });
      })
      .catch(() => {
        if (!cancelled) setLookup({ symbol: focus });
      });
    return () => {
      cancelled = true;
    };
  }, [focus, rows]);

  const symbols = useMemo(() => {
    const fromFeed = rows.map((row) => row.symbol);
    const merged = [...new Set([...fromFeed, ...SUGGESTED_SYMBOLS])];
    return merged;
  }, [rows]);

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">Public market data</p>
          <h1>Markets</h1>
          <p>
            Type any ticker for quotes and the ORB chart{feedSource ? ` · feed ${feedSource}` : ""}. Catalog rows are
            shortcuts, not a limit.
          </p>
        </div>
        <div className="symbol-picker-row">
          <SymbolPicker value={focus} onChange={setFocus} options={symbols} id="markets-symbol" placeholder="Type any ticker" />
        </div>
      </header>
      <ErrorBanner message={error} />
      {!focus ? (
        <EmptyState title="Enter a ticker" detail="Search or type a symbol to load public quotes and bars." />
      ) : (
        <>
          <div className="grid">
            <article className="card">
              <span className="label">{focus} bid</span>
              <strong>{lookup?.bid ? money(lookup.bid) : "—"}</strong>
            </article>
            <article className="card">
              <span className="label">{focus} ask</span>
              <strong>{lookup?.ask ? money(lookup.ask) : "—"}</strong>
            </article>
            <article className="card">
              <span className="label">{focus} last</span>
              <strong>{lookup?.last ? money(lookup.last) : "—"}</strong>
            </article>
            <article className="card">
              <span className="label">Source</span>
              <strong>{lookup?.source || "—"}</strong>
            </article>
          </div>
          <OrbChart symbol={focus} onSymbolChange={setFocus} options={symbols} height={300} compact />
        </>
      )}
      {rows.length === 0 && !error && <EmptyState title="No catalog" detail="The market catalog has not loaded." />}
      <p className="muted">{note}</p>
      {rows.length > 0 && (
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
              {rows.map((row) => {
                const live = isPublicSource(row);
                return (
                  <tr
                    key={row.symbol}
                    className={row.symbol === focus ? "is-focus" : ""}
                    onClick={() => setFocus(row.symbol)}
                    style={{ cursor: "pointer" }}
                  >
                    <td>
                      {row.symbol}
                      <div className="muted">{row.name}</div>
                    </td>
                    <td>{row.asset_class}</td>
                    <td>{row.session ?? "—"}</td>
                    <td>{live && row.bid ? money(row.bid) : "—"}</td>
                    <td>{live && row.ask ? money(row.ask) : "—"}</td>
                    <td>{live && row.last ? money(row.last) : "—"}</td>
                    <td>{sourceLabel(row)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

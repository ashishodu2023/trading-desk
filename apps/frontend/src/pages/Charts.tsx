import { useState } from "react";
import { OrbChart } from "../components/OrbChart";
import { EmptyState } from "../components/States";
import { SymbolPicker } from "../components/SymbolPicker";

export function Charts() {
  const [symbol, setSymbol] = useState("");
  return (
    <section>
      <header className="page-head">
        <div>
          <p className="kicker">In-desk</p>
          <h1>Charts</h1>
          <p>Type any US ticker for a 5-minute RTH ORB chart inside Stampfill. Bars come from the public feed for that symbol.</p>
        </div>
        <div className="symbol-picker-row">
          <SymbolPicker value={symbol} onChange={setSymbol} id="charts-symbol" placeholder="e.g. AAPL, NVDA, BAM" />
        </div>
      </header>
      {!symbol ? (
        <EmptyState title="Enter a ticker" detail="Search or type any symbol to load public 5m bars." />
      ) : (
        <OrbChart symbol={symbol} onSymbolChange={setSymbol} height={440} />
      )}
    </section>
  );
}

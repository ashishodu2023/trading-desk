import { useCallback, useState } from "react";
import { api, apiBaseConfigError, Dashboard as DashboardData } from "./api";
import { cashLabel, equityLabel, hasLiveBalances, pnlLabel } from "./balances";
import { ErrorBanner } from "./components/States";
import { pnlClass } from "./format";
import { Tick } from "./components/Tick";
import { useVisibleInterval } from "./hooks/useVisibleInterval";
import { Approvals } from "./pages/Approvals";
import { Audit } from "./pages/Audit";
import { Backtest } from "./pages/Backtest";
import { Brokers } from "./pages/Brokers";
import { Charts } from "./pages/Charts";
import { Dashboard } from "./pages/Dashboard";
import { Markets } from "./pages/Markets";
import { Orders } from "./pages/Orders";
import { Positions } from "./pages/Positions";
import { Risk } from "./pages/Risk";
import { Signals } from "./pages/Signals";
import { Strategies } from "./pages/Strategies";

export type View =
  | "dashboard"
  | "markets"
  | "signals"
  | "charts"
  | "approvals"
  | "orders"
  | "portfolio"
  | "risk"
  | "strategies"
  | "backtest"
  | "brokers"
  | "audit";

const LINKS: { id: View; label: string }[] = [
  { id: "dashboard", label: "Dashboard" },
  { id: "markets", label: "Markets" },
  { id: "signals", label: "Signals" },
  { id: "charts", label: "Charts" },
  { id: "approvals", label: "Approvals" },
  { id: "orders", label: "Orders" },
  { id: "portfolio", label: "Portfolio" },
  { id: "risk", label: "Risk" },
  { id: "strategies", label: "Strategies" },
  { id: "backtest", label: "Backtest" },
  { id: "brokers", label: "Brokers" },
  { id: "audit", label: "Audit" },
];

function Tape({ onOpenBrokers }: { onOpenBrokers: () => void }) {
  const [data, setData] = useState<DashboardData | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.dashboard());
    } catch {
      setData(null);
    }
  }, []);

  useVisibleInterval(() => {
    void load();
  }, 12_000);

  const account = data?.account;
  const liveBalances = hasLiveBalances(account);
  const feedSource = (data?.feed.source || "").toLowerCase();
  const liveFeed = feedSource === "yahoo" || feedSource === "alpaca" || feedSource === "stooq";
  const tapeTitle = liveFeed ? `PUBLIC · ${feedSource.toUpperCase()}` : "FEED · CHECK SOURCE";
  return (
    <header className="tape">
      <div>
        <b>{tapeTitle}</b>
        <p>
          {data ? `${data.feed.timezone} · ${data.feed.session} · ${data.feed.session_label}` : "Stampfill"}
          {" · "}
          {data?.feed.disclaimer ?? "Public market data when available. Not a guaranteed entitled feed."}
        </p>
      </div>
      <div className="book-pills">
        <span className="pill">Equity <Tick value={equityLabel(account)} /></span>
        <span className="pill">Cash <Tick value={cashLabel(account)} /></span>
        <span className={`pill ${liveBalances && account?.today_pnl ? pnlClass(account.today_pnl) : ""}`}>
          P&L <Tick value={pnlLabel(account)} />
        </span>
        <span className="pill hot">Approval required</span>
        {liveBalances ? (
          <span className="pill">Broker connected</span>
        ) : (
          <button type="button" className="pill connect-pill" onClick={onOpenBrokers}>
            Connect broker
          </button>
        )}
      </div>
    </header>
  );
}

export function App() {
  const [view, setView] = useState<View>("approvals");
  const openBrokers = () => setView("brokers");
  return (
    <div className="shell">
      <div className="ambient" aria-hidden="true" />
      <aside className="rail">
        <div className="brand">
          <strong>Stampfill</strong>
          <span>stampfill.com · review before fill</span>
        </div>
        <nav>
          {LINKS.map((link) => (
            <button key={link.id} className={view === link.id ? "active" : ""} onClick={() => setView(link.id)}>
              {link.label}
            </button>
          ))}
        </nav>
        <p className="fine">A signal never places an order.</p>
        <a className="site-link" href="https://stampfill.com" target="_blank" rel="noreferrer">
          stampfill.com
        </a>
      </aside>
      <main className="main">
        <Tape onOpenBrokers={openBrokers} />
        {apiBaseConfigError ? (
          <ErrorBanner title="API base missing" message={apiBaseConfigError} />
        ) : null}
        <div className="page" key={view}>
          {view === "dashboard" && (
            <Dashboard onOpenApprovals={() => setView("approvals")} onOpenBrokers={openBrokers} />
          )}
          {view === "markets" && <Markets />}
          {view === "signals" && <Signals />}
          {view === "charts" && <Charts />}
          {view === "approvals" && <Approvals onViewOrders={() => setView("orders")} />}
          {view === "orders" && <Orders />}
          {view === "portfolio" && <Positions onOpenBrokers={openBrokers} />}
          {view === "risk" && <Risk onOpenBrokers={openBrokers} />}
          {view === "strategies" && <Strategies onOpenApprovals={() => setView("approvals")} />}
          {view === "backtest" && <Backtest />}
          {view === "brokers" && <Brokers />}
          {view === "audit" && <Audit />}
        </div>
        <footer className="site-footer">
          <a href="https://stampfill.com" target="_blank" rel="noreferrer">
            stampfill.com
          </a>
        </footer>
      </main>
    </div>
  );
}

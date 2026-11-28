import { useEffect, useState } from "react";
import { api, Dashboard as DashboardData } from "./api";
import { money, pnlClass, signed } from "./format";
import { Tick } from "./components/Tick";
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

function Tape() {
  const [data, setData] = useState<DashboardData | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const next = await api.dashboard();
        if (!cancelled) setData(next);
      } catch {
        if (!cancelled) setData(null);
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const account = data?.account;
  return (
    <header className="tape">
      <div>
        <b>PAPER / DELAYED</b>
        <p>
          {data ? `${data.feed.timezone} · ${data.feed.session} · ${data.feed.session_label}` : "Daymark"}
          {" · "}
          {(data?.feed.disclaimer ?? "Paper delayed quotes. Not a live entitled feed.").replace(/\bDemo\b/gi, "Paper")}
        </p>
      </div>
      <div className="book-pills">
        <span className="pill">Equity <Tick value={account ? money(account.equity) : "—"} /></span>
        <span className="pill">Cash <Tick value={account ? money(account.cash) : "—"} /></span>
        <span className={`pill ${account ? pnlClass(account.today_pnl) : ""}`}>
          P&L <Tick value={account ? signed(account.today_pnl) : "—"} />
        </span>
        <span className="pill hot">Live trading off</span>
        <span className="pill">Broker paper</span>
      </div>
    </header>
  );
}

export function App() {
  const [view, setView] = useState<View>("approvals");
  return (
    <div className="shell">
      <div className="ambient" aria-hidden="true" />
      <aside className="rail">
        <div className="brand">
          <strong>Daymark</strong>
          <span>Review before fill</span>
        </div>
        <nav>
          {LINKS.map((link) => (
            <button key={link.id} className={view === link.id ? "active" : ""} onClick={() => setView(link.id)}>
              {link.label}
            </button>
          ))}
        </nav>
        <p className="fine">Live broker submission is disabled. A signal never places an order.</p>
      </aside>
      <main className="main">
        <Tape />
        <div className="page" key={view}>
          {view === "dashboard" && <Dashboard onOpenApprovals={() => setView("approvals")} />}
          {view === "markets" && <Markets />}
          {view === "signals" && <Signals />}
          {view === "charts" && <Charts />}
          {view === "approvals" && <Approvals onViewOrders={() => setView("orders")} />}
          {view === "orders" && <Orders />}
          {view === "portfolio" && <Positions />}
          {view === "risk" && <Risk />}
          {view === "strategies" && <Strategies onOpenApprovals={() => setView("approvals")} />}
          {view === "backtest" && <Backtest />}
          {view === "brokers" && <Brokers />}
          {view === "audit" && <Audit />}
        </div>
      </main>
    </div>
  );
}

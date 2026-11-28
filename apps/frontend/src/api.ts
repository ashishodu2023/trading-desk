export type RiskReason = {
  code: string;
  severity: string;
  message: string;
};

export type Quote = {
  symbol: string;
  bid: string;
  ask: string;
  last: string;
  source: string;
  session: string;
  as_of: string;
  disclaimer: string;
};

export type Proposal = {
  id: number;
  signal_id: number;
  symbol: string;
  instrument_name: string;
  asset_class?: string;
  side: string;
  quantity: string;
  order_type: string;
  limit_price: string | null;
  stop_price: string;
  target_price: string;
  reference_price: string;
  proposal_hash: string;
  status: string;
  risk_outcome: string;
  risk_reasons: RiskReason[];
  max_loss: string;
  reward: string;
  expires_at: string;
  seconds_remaining: number;
  client_order_id: string;
  quote: Quote | null;
  server_now: string;
};

export type Dashboard = {
  user: { email: string; display_name: string };
  account: {
    id: number;
    name: string;
    currency: string;
    cash: string | null;
    equity: string | null;
    sod_equity: string | null;
    today_pnl: string | null;
    gross_exposure?: string | null;
    buying_power?: string | null;
    paused?: boolean;
    kill_switch?: boolean;
    halt_new_entries?: boolean;
    balances_live?: boolean;
    balances_source?: string | null;
  };
  positions: Position[];
  pending_approvals: number;
  broker: {
    name: string;
    status: string;
    connected: boolean;
    live_trading: boolean;
  };
  registry: { id: string; status: string; live_trading: boolean; label: string }[];
  feed: {
    source: string;
    disclaimer: string;
    session: string;
    session_label: string;
    timezone: string;
  };
  orchestration: string;
  live_trading: boolean;
  server_now: string;
};

export type Signal = {
  id: number;
  symbol: string;
  instrument_name: string;
  side: string;
  entry_price: string;
  stop_price: string;
  target_price: string;
  quantity: string;
  timeframe: string;
  rationale: string;
  status: string;
  places_order: boolean;
  strategy_name: string;
  strategy_version: number | null;
  created_at: string;
  indicators: Record<string, string | number>;
};

export type PaperOrder = {
  id: number;
  symbol: string;
  side: string;
  quantity: string;
  order_type: string;
  status: string;
  filled_qty: string;
  leaves_qty?: string;
  partial?: boolean;
  avg_fill_price: string | null;
  client_order_id: string;
  broker: string;
  created_at: string;
  live_trading: boolean;
  fill: { price: string; quantity: string; filled_at: string } | null;
};

export type Position = {
  symbol: string;
  asset_class?: string;
  quantity: string;
  avg_price: string;
  mark: string;
  market_value: string;
  unrealized_pnl: string;
  realized_pnl: string;
};

export type ActionResponse = {
  ok: boolean;
  code: string;
  message: string;
  idempotent_replay: boolean;
  order: {
    id: number;
    status: string;
    avg_fill_price: string | null;
    quantity: string;
    client_order_id: string;
  } | null;
  account?: Dashboard["account"];
  proposal: Proposal | null;
};

const MISSING_API_BASE =
  "VITE_API_BASE is not set. In Vercel → Project → Settings → Environment Variables, " +
  "set VITE_API_BASE to your Railway API URL including https:// and with no trailing slash " +
  "(example: https://YOUR-SERVICE.up.railway.app), then Redeploy. " +
  "Locally leave it unset so Vite proxies /api to http://127.0.0.1:8000.";

const NON_JSON_API =
  "API returned HTML instead of JSON. Usually VITE_API_BASE is missing the https:// scheme " +
  "(host-only values become relative paths on stampfill.com and hit the Vercel SPA), " +
  "or the Railway API returned an error page. Use https://YOUR-SERVICE.up.railway.app " +
  "(no trailing slash) and Redeploy.";

/** Normalize host-only values so the browser does not treat them as relative paths. */
export function normalizeApiBase(raw: string): string {
  let value = String(raw ?? "").trim();
  if (!value) return "";
  // Strip accidental wrapping quotes from dashboard copy/paste.
  if (
    (value.startsWith('"') && value.endsWith('"')) ||
    (value.startsWith("'") && value.endsWith("'"))
  ) {
    value = value.slice(1, -1).trim();
  }
  value = value.replace(/\/+$/, "");
  if (!value) return "";
  if (!/^https?:\/\//i.test(value)) {
    value = `https://${value.replace(/^\/+/, "")}`;
  }
  // Common mistake: paste the health URL or /api suffix.
  value = value.replace(/\/api(?:\/.*)?$/i, "");
  return value.replace(/\/+$/, "");
}

function resolveApiBase(): string {
  return normalizeApiBase(String(import.meta.env.VITE_API_BASE ?? ""));
}

const BASE = resolveApiBase();

/** Set in production builds when VITE_API_BASE was missing at build time. */
export const apiBaseConfigError: string | null =
  import.meta.env.PROD && !BASE ? MISSING_API_BASE : null;

async function readJsonBody<T>(response: Response): Promise<T> {
  const contentType = response.headers.get("content-type") ?? "";
  const text = await response.text();
  const trimmed = text.trimStart();
  if (trimmed.startsWith("<") || (contentType.includes("text/html"))) {
    throw new Error(`${NON_JSON_API} (HTTP ${response.status})`);
  }
  if (!trimmed) {
    return {} as T;
  }
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new Error(
      `Request failed: response was not valid JSON (HTTP ${response.status}). ` +
        "Confirm VITE_API_BASE points at the Railway API and CORS allows this origin.",
    );
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (apiBaseConfigError) {
    throw new Error(apiBaseConfigError);
  }
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    let body: { detail?: { message?: string } | string } = {};
    try {
      body = await readJsonBody(response);
    } catch (err) {
      if (err instanceof Error && /HTML instead of JSON|not valid JSON/.test(err.message)) {
        throw err;
      }
      throw new Error(`Request failed (${response.status})`);
    }
    const detail = body?.detail;
    const message =
      typeof detail === "object" && detail?.message
        ? String(detail.message)
        : typeof detail === "string"
          ? detail
          : `Request failed (${response.status})`;
    throw new Error(message);
  }
  return readJsonBody<T>(response);
}

export const api = {
  dashboard: () => request<Dashboard>("/api/dashboard"),
  signals: () => request<{ signals: Signal[] }>("/api/signals"),
  proposals: () => request<{ proposals: Proposal[]; server_now: string }>("/api/proposals"),
  orders: () => request<{ orders: PaperOrder[] }>("/api/orders"),
  positions: () => request<{ positions: Position[]; account: Dashboard["account"] }>("/api/positions"),
  cycle: (strategyKey?: string, symbol?: string) => {
    const query = new URLSearchParams();
    if (strategyKey) query.set("strategy_key", strategyKey);
    if (symbol) query.set("symbol", symbol);
    const suffix = query.toString() ? `?${query}` : "";
    return request<{ proposal: Proposal | null; reused: boolean; backend: string }>(`/api/cycles${suffix}`, {
      method: "POST",
    });
  },
  approve: (id: number, proposal_hash: string) =>
    request<ActionResponse>(`/api/proposals/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ proposal_hash }),
    }),
  reject: (id: number, proposal_hash: string) =>
    request<ActionResponse>(`/api/proposals/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ proposal_hash, note: "Rejected in the approval center" }),
    }),
  edit: (id: number, proposal_hash: string, quantity: string, stop_price: string, target_price: string) =>
    request<ActionResponse>(`/api/proposals/${id}/edit`, {
      method: "POST",
      body: JSON.stringify({ proposal_hash, quantity, stop_price, target_price }),
    }),
  markets: () => request<{ markets: MarketRow[]; feed: string; source?: string }>("/api/markets"),
  strategies: () => request<{ strategies: StrategyRow[] }>("/api/strategies"),
  risk: () => request<RiskState>("/api/risk"),
  pause: () => request<{ paused: boolean; note: string }>("/api/risk/pause", { method: "POST" }),
  resume: () => request<{ paused: boolean; note: string }>("/api/risk/resume", { method: "POST" }),
  kill: () => request<{ kill_switch: boolean; orders_created: number; liquidated: boolean; note: string }>("/api/risk/kill", { method: "POST" }),
  clearKill: () => request<{ kill_switch: boolean; note: string }>("/api/risk/clear-kill", { method: "POST" }),
  audit: () => request<{ events: AuditRow[] }>("/api/audit"),
  brokers: () =>
    request<{
      brokers: BrokerRow[];
      live_trading: boolean;
      credentials: boolean;
      alpaca_paper?: AlpacaPaper;
      alpaca?: AlpacaPaper;
      chart_desk_url?: string;
      product?: string;
    }>("/api/brokers"),
  saveBrokerCredentials: (brokerId: string, fields: Record<string, string>) =>
    request<{
      ok: boolean;
      message: string;
      credentials: boolean;
      live_trading: boolean;
      status?: string;
      connected?: boolean;
    }>(`/api/brokers/${encodeURIComponent(brokerId)}/credentials`, {
      method: "POST",
      body: JSON.stringify(fields),
    }),
  testBroker: (brokerId: string, live_phrase_message?: string) =>
    request<{
      ok: boolean;
      message: string;
      live_trading: boolean;
      status?: string;
      connected?: boolean;
    }>(`/api/brokers/${encodeURIComponent(brokerId)}/test`, {
      method: "POST",
      body: JSON.stringify(live_phrase_message ? { live_phrase_message } : {}),
    }),
  alpacaPaperOrder: (proposal_id: number, proposal_hash: string) =>
    request<{ ok: boolean; message: string; live_trading: boolean }>("/api/brokers/alpaca/paper-order", {
      method: "POST",
      body: JSON.stringify({ proposal_id, proposal_hash }),
    }),
  orbDemoPropose: () =>
    request<{
      ok: boolean;
      proposal: {
        proposal_id?: number;
        proposal_hash?: string;
        proposal_status?: string;
        risk_outcome?: string;
        chart_url?: string;
      } | null;
      orb?: { status?: string; reason?: string };
      chart_url?: string;
      live_trading: boolean;
    }>("/api/orb/demo-propose", { method: "POST" }),
  bars: (symbol: string) =>
    request<BarsPayload>(`/api/bars?symbol=${encodeURIComponent(symbol)}`),
  quote: (symbol: string) =>
    request<{ symbol: string; bid: string; ask: string; last: string; source: string; as_of?: string | null }>(
      `/api/quote?symbol=${encodeURIComponent(symbol)}`,
    ),
  backtests: () => request<{ backtests: BacktestRow[] }>("/api/backtests"),
  runBacktest: (strategyKey: string, symbol: string) =>
    request<BacktestResult>(`/api/backtests?strategy_key=${encodeURIComponent(strategyKey)}&symbol=${encodeURIComponent(symbol)}`, {
      method: "POST",
    }),
  indicators: (symbol: string) => request<{ symbol: string; indicators: Record<string, string | null> }>(`/api/indicators?symbol=${encodeURIComponent(symbol)}`),
};

export type MarketRow = {
  symbol: string;
  name: string;
  asset_class: string;
  session: string | null;
  bid?: string | null;
  ask?: string | null;
  last: string | null;
  source: string | null;
  multiplier: string;
  demo: boolean;
};

export type StrategyRow = {
  key: string;
  name: string;
  description: string;
  version: number | null;
  places_order: boolean;
  config: { symbols?: string[] };
};

export type RiskState = {
  account: Dashboard["account"];
  paused: boolean;
  kill_switch: boolean;
  halt_new_entries: boolean;
  note: string;
  liquidation: string;
  buying_power: string;
};

export type AuditRow = {
  id: number;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  created_at: string;
};

export type BrokerRow = {
  id: string;
  label: string;
  status: string;
  connected?: boolean;
  live_trading: boolean;
  credentials?: boolean;
  mode?: string;
  message?: string;
  fields?: string[];
  supports_key_entry?: boolean;
};

export type AlpacaPaper = {
  status: string;
  connected: boolean;
  live_trading: boolean;
  credentials: boolean;
  mode: string;
  message: string;
  account: { cash?: string; equity?: string; buying_power?: string; status?: string } | null;
  positions: { symbol: string; quantity: string; market_value?: string; unrealized_pnl?: string; avg_price?: string }[];
  quotes?: { symbol: string; bid: string; ask: string; last: string; source: string }[];
};

export type BarsPayload = {
  symbol: string;
  source: string;
  bars: { ts: string; open: number; high: number; low: number; close: number; volume: number }[];
  fallback_reason?: string;
};

export type BacktestRow = {
  id: number;
  strategy_key: string;
  symbol: string;
  hypothetical_pnl_per_unit: string;
  trades: number;
  orders_created: number;
};

export type BacktestResult = {
  id: number;
  strategy_key: string;
  symbol: string;
  hypothetical_pnl_per_unit: string;
  orders_created: number;
  production_models: number;
  production_models_before: number;
  trades: { side: string; entry: string; exit: string; pnl_per_unit: string }[];
};

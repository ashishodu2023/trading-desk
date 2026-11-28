import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC = path.join(__dirname, "public");
const PORT = Number(process.env.PORT || 4173);
const HOST = process.env.HOST || "127.0.0.1";

function synthesizeBars(symbol = "SPY") {
  // Deterministic offline RTH 5m series with a 10:00 ET breakout
  const day = "2024-06-03T";
  const mk = (hhmm, o, h, l, c, v) => ({
    ts: `${day}${hhmm}:00-04:00`,
    open: o,
    high: h,
    low: l,
    close: c,
    volume: v,
  });
  const bars = [
    mk("09:30", 100.0, 100.3, 99.85, 100.1, 100000),
    mk("09:35", 100.1, 100.45, 99.9, 100.35, 110000),
    mk("09:40", 100.35, 100.5, 99.8, 100.2, 120000),
  ];
  let price = 100.15;
  for (let m = 9 * 60 + 45; m < 16 * 60; m += 5) {
    const hh = String(Math.floor(m / 60)).padStart(2, "0");
    const mm = String(m % 60).padStart(2, "0");
    if (m === 10 * 60) {
      bars.push(mk(`${hh}:${mm}`, price, 100.85, 100.2, 100.7, 500000));
      price = 100.7;
      continue;
    }
    const step = m < 11 * 60 ? 0.12 : 0.03;
    const o = price;
    const c = +(price + step * 0.8).toFixed(2);
    const h = +(Math.max(o, c) + 0.05).toFixed(2);
    const l = +(Math.min(o, c) - 0.05).toFixed(2);
    bars.push(mk(`${hh}:${mm}`, o, h, l, c, 90000));
    price = c;
  }
  return { symbol, source: "offline_demo", bars };
}

async function yahooBars(symbol) {
  const url =
    `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}` +
    `?interval=5m&range=1d&includePrePost=false`;
  const res = await fetch(url, {
    headers: { "User-Agent": "stampfill-chart-desk/0.1" },
  });
  if (!res.ok) throw new Error(`yahoo HTTP ${res.status}`);
  const json = await res.json();
  const result = json?.chart?.result?.[0];
  if (!result) throw new Error("yahoo empty");
  const quotes = result.indicators?.quote?.[0];
  const timestamps = result.timestamp || [];
  const bars = [];
  for (let i = 0; i < timestamps.length; i++) {
    const ts = new Date(timestamps[i] * 1000);
    // Filter rough RTH in ET via locale
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(ts);
    const hour = Number(parts.find((p) => p.type === "hour")?.value);
    const minute = Number(parts.find((p) => p.type === "minute")?.value);
    const mins = hour * 60 + minute;
    if (mins < 9 * 60 + 30 || mins >= 16 * 60) continue;
    const o = quotes.open?.[i];
    const h = quotes.high?.[i];
    const l = quotes.low?.[i];
    const c = quotes.close?.[i];
    const v = quotes.volume?.[i];
    if ([o, h, l, c].some((x) => x == null || Number.isNaN(x))) continue;
    bars.push({
      ts: ts.toISOString(),
      open: +o,
      high: +h,
      low: +l,
      close: +c,
      volume: Number(v || 0),
    });
  }
  if (!bars.length) throw new Error("no RTH bars");
  return { symbol, source: "yahoo", bars };
}

function sendJson(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(body);
}

function contentType(filePath) {
  if (filePath.endsWith(".html")) return "text/html; charset=utf-8";
  if (filePath.endsWith(".css")) return "text/css; charset=utf-8";
  if (filePath.endsWith(".js")) return "text/javascript; charset=utf-8";
  return "application/octet-stream";
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", `http://${HOST}:${PORT}`);
  if (url.pathname === "/api/bars") {
    const symbol = (url.searchParams.get("symbol") || "SPY").toUpperCase();
    try {
      const data = await yahooBars(symbol);
      return sendJson(res, 200, data);
    } catch (err) {
      const data = synthesizeBars(symbol);
      data.fallback_reason = String(err?.message || err);
      return sendJson(res, 200, data);
    }
  }

  let rel = url.pathname === "/" ? "/index.html" : url.pathname;
  const filePath = path.normalize(path.join(PUBLIC, rel));
  if (!filePath.startsWith(PUBLIC)) {
    res.writeHead(403).end("Forbidden");
    return;
  }
  fs.readFile(filePath, (err, buf) => {
    if (err) {
      res.writeHead(404).end("Not found");
      return;
    }
    res.writeHead(200, { "Content-Type": contentType(filePath) });
    res.end(buf);
  });
});

server.listen(PORT, HOST, () => {
  console.log(`Stampfill chart desk at http://${HOST}:${PORT}`);
});

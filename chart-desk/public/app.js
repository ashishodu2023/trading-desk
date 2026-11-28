const canvas = document.getElementById("chart");
const ctx = canvas.getContext("2d");
const meta = document.getElementById("meta");
const symbolInput = document.getElementById("symbol");
const reloadBtn = document.getElementById("reload");

function parseBars(payload) {
  return payload.bars.map((b) => ({
    ts: new Date(b.ts),
    open: +b.open,
    high: +b.high,
    low: +b.low,
    close: +b.close,
    volume: +b.volume,
  }));
}

function openingRange(bars) {
  const or = bars.filter((b) => {
    const t = b.ts;
    const m = t.getHours() * 60 + t.getMinutes();
    return m >= 9 * 60 + 30 && m < 9 * 60 + 45;
  });
  if (!or.length) return null;
  return {
    high: Math.max(...or.map((b) => b.high)),
    low: Math.min(...or.map((b) => b.low)),
    volume: or.reduce((s, b) => s + b.volume, 0),
    endIndex: bars.findIndex((b) => b.ts >= or[or.length - 1].ts) + 1,
  };
}

function sessionVwap(bars) {
  let pv = 0;
  let v = 0;
  return bars.map((b) => {
    const typical = (b.high + b.low + b.close) / 3;
    pv += typical * b.volume;
    v += b.volume;
    return v ? pv / v : null;
  });
}

function findBreakout(bars, or, vwaps) {
  if (!or) return null;
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const m = b.ts.getHours() * 60 + b.ts.getMinutes();
    if (m < 9 * 60 + 45 || m >= 15 * 60) continue;
    const vwap = vwaps[i];
    if (b.close > or.high && vwap != null && b.close > vwap && b.volume >= 1.3 * or.volume) {
      return { index: i, bar: b, vwap };
    }
  }
  return null;
}

function draw(bars, source, symbol) {
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.clientWidth || 1100;
  const cssH = 560;
  canvas.width = Math.floor(cssW * dpr);
  canvas.height = Math.floor(cssH * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const pad = { l: 56, r: 20, t: 24, b: 36 };
  const w = cssW - pad.l - pad.r;
  const h = cssH - pad.t - pad.b;

  ctx.clearRect(0, 0, cssW, cssH);
  ctx.fillStyle = "rgba(255,255,255,0.35)";
  ctx.fillRect(0, 0, cssW, cssH);

  if (!bars.length) {
    ctx.fillStyle = "#4a5a72";
    ctx.font = "500 16px IBM Plex Sans";
    ctx.fillText("No bars to draw", pad.l, pad.t + 24);
    return;
  }

  const or = openingRange(bars);
  const vwaps = sessionVwap(bars);
  const brk = findBreakout(bars, or, vwaps);

  const highs = bars.map((b) => b.high);
  const lows = bars.map((b) => b.low);
  let min = Math.min(...lows);
  let max = Math.max(...highs);
  if (or) {
    min = Math.min(min, or.low);
    max = Math.max(max, or.high);
  }
  const span = max - min || 1;
  min -= span * 0.04;
  max += span * 0.04;

  const xAt = (i) => pad.l + (i + 0.5) * (w / bars.length);
  const yAt = (p) => pad.t + ((max - p) / (max - min)) * h;
  const candleW = Math.max(2, (w / bars.length) * 0.62);

  // OR band
  if (or) {
    const yHigh = yAt(or.high);
    const yLow = yAt(or.low);
    ctx.fillStyle = "rgba(31, 111, 139, 0.12)";
    ctx.fillRect(pad.l, yHigh, w, yLow - yHigh);
    ctx.strokeStyle = "#1f6f8b";
    ctx.setLineDash([6, 4]);
    ctx.beginPath();
    ctx.moveTo(pad.l, yHigh);
    ctx.lineTo(pad.l + w, yHigh);
    ctx.moveTo(pad.l, yLow);
    ctx.lineTo(pad.l + w, yLow);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // VWAP
  ctx.strokeStyle = "#b45309";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  let started = false;
  vwaps.forEach((v, i) => {
    if (v == null) return;
    const x = xAt(i);
    const y = yAt(v);
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else ctx.lineTo(x, y);
  });
  ctx.stroke();

  // Candles
  bars.forEach((b, i) => {
    const x = xAt(i);
    const up = b.close >= b.open;
    ctx.strokeStyle = up ? "#0f7a4c" : "#9b2c2c";
    ctx.fillStyle = up ? "#0f7a4c" : "#9b2c2c";
    ctx.beginPath();
    ctx.moveTo(x, yAt(b.high));
    ctx.lineTo(x, yAt(b.low));
    ctx.stroke();
    const top = yAt(Math.max(b.open, b.close));
    const bot = yAt(Math.min(b.open, b.close));
    ctx.fillRect(x - candleW / 2, top, candleW, Math.max(1, bot - top));
  });

  if (brk) {
    const x = xAt(brk.index);
    const y = yAt(brk.bar.close);
    ctx.fillStyle = "#1d4ed8";
    ctx.beginPath();
    ctx.arc(x, y, 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.font = "600 12px IBM Plex Sans";
    ctx.fillText("ORB entry", x + 8, y - 8);
  }

  // Axes
  ctx.fillStyle = "#4a5a72";
  ctx.font = "500 11px IBM Plex Sans";
  ctx.fillText(max.toFixed(2), 8, pad.t + 4);
  ctx.fillText(min.toFixed(2), 8, pad.t + h);
  ctx.fillText(symbol, pad.l, 16);

  const sourceLabel =
    source === "offline_demo" || source === "demo" || source === "demo_delayed" ? "paper sample" : source;
  const parts = [`${bars.length} RTH 5m bars`, `source: ${sourceLabel}`];
  if (or) parts.push(`OR ${or.low.toFixed(2)}–${or.high.toFixed(2)}`);
  if (brk) parts.push(`breakout @ ${brk.bar.close.toFixed(2)}`);
  else parts.push("no qualifying breakout yet");
  meta.textContent = parts.join(" · ");
}

async function load() {
  const symbol = (symbolInput.value || "SPY").trim().toUpperCase();
  symbolInput.value = symbol;
  meta.textContent = `Loading ${symbol}…`;
  try {
    const res = await fetch(`/api/bars?symbol=${encodeURIComponent(symbol)}`);
    const data = await res.json();
    const bars = parseBars(data);
    draw(bars, data.source || "unknown", symbol);
  } catch (err) {
    meta.textContent = `Failed to load bars: ${err}`;
  }
}

function applyQuerySymbol() {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = (params.get("symbol") || "").trim().toUpperCase();
  if (fromQuery) symbolInput.value = fromQuery;
}

reloadBtn.addEventListener("click", load);
symbolInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") load();
});
window.addEventListener("resize", () => {
  // redraw last payload via reload is fine for desk scale
});
applyQuerySymbol();
load();

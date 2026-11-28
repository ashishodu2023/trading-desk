import { useEffect, useRef, useState } from "react";
import { createChart, type IChartApi, type ISeriesApi, type CandlestickData, type LineData, type UTCTimestamp } from "lightweight-charts";
import { api, type BarsPayload } from "../api";
import { normalizeSymbol, SUGGESTED_SYMBOLS } from "../symbols";
import { SymbolPicker } from "./SymbolPicker";

type Bar = {
  ts: Date;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

function parseBars(payload: BarsPayload): Bar[] {
  const rows = Array.isArray(payload?.bars) ? payload.bars : [];
  return rows
    .map((b) => ({
      ts: new Date(b.ts),
      open: +b.open,
      high: +b.high,
      low: +b.low,
      close: +b.close,
      volume: +b.volume,
    }))
    .filter((b) => Number.isFinite(b.open) && Number.isFinite(b.close) && !Number.isNaN(b.ts.getTime()));
}

function etMinutes(ts: Date): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(ts);
  const hour = Number(parts.find((p) => p.type === "hour")?.value);
  const minute = Number(parts.find((p) => p.type === "minute")?.value);
  return hour * 60 + minute;
}

function openingRange(bars: Bar[]) {
  const or = bars.filter((b) => {
    const m = etMinutes(b.ts);
    return m >= 9 * 60 + 30 && m < 9 * 60 + 45;
  });
  if (!or.length) return null;
  return {
    high: Math.max(...or.map((b) => b.high)),
    low: Math.min(...or.map((b) => b.low)),
    volume: or.reduce((s, b) => s + b.volume, 0),
  };
}

function sessionVwap(bars: Bar[]): (number | null)[] {
  let pv = 0;
  let v = 0;
  return bars.map((b) => {
    const typical = (b.high + b.low + b.close) / 3;
    pv += typical * b.volume;
    v += b.volume;
    return v ? pv / v : null;
  });
}

function findBreakout(bars: Bar[], or: { high: number; volume: number } | null, vwaps: (number | null)[]) {
  if (!or) return null;
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const m = etMinutes(b.ts);
    if (m < 9 * 60 + 45 || m >= 15 * 60) continue;
    const vwap = vwaps[i];
    if (b.close > or.high && vwap != null && b.close > vwap && b.volume >= 1.3 * or.volume) {
      return { index: i, bar: b };
    }
  }
  return null;
}

function isPublicSource(source: string | undefined): boolean {
  const raw = (source || "").toLowerCase();
  return raw === "yahoo" || raw === "alpaca" || raw === "stooq";
}

function sourceLabel(source: string | undefined): string {
  const raw = (source || "").toLowerCase();
  if (raw === "yahoo" || raw === "alpaca" || raw === "stooq") return raw;
  if (!raw) return "unknown";
  return "unavailable";
}

function toUnix(ts: Date): UTCTimestamp {
  return Math.floor(ts.getTime() / 1000) as UTCTimestamp;
}

export function OrbChart({
  symbol = "",
  height = 360,
  compact = false,
  onSymbolChange,
  options,
}: {
  symbol?: string;
  height?: number;
  compact?: boolean;
  onSymbolChange?: (symbol: string) => void;
  options?: string[];
}) {
  const host = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const vwapRef = useRef<ISeriesApi<"Line"> | null>(null);
  const [meta, setMeta] = useState("Enter a ticker");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sym, setSym] = useState(normalizeSymbol(symbol, ""));

  useEffect(() => {
    setSym(normalizeSymbol(symbol, ""));
  }, [symbol]);

  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, {
      height,
      layout: {
        background: { color: "#101014" },
        textColor: "#a1a1aa",
      },
      grid: {
        vertLines: { color: "#1c1c22" },
        horzLines: { color: "#1c1c22" },
      },
      rightPriceScale: { borderColor: "#2a2a32" },
      timeScale: { borderColor: "#2a2a32", timeVisible: true, secondsVisible: false },
      crosshair: { mode: 1 },
    });
    const candles = chart.addCandlestickSeries({
      upColor: "#3dd68c",
      downColor: "#ff5c5c",
      borderUpColor: "#3dd68c",
      borderDownColor: "#ff5c5c",
      wickUpColor: "#3dd68c",
      wickDownColor: "#ff5c5c",
    });
    const vwap = chart.addLineSeries({
      color: "#ff8a3d",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    chartRef.current = chart;
    candleRef.current = candles;
    vwapRef.current = vwap;

    const ro = new ResizeObserver(() => {
      if (!host.current || !chartRef.current) return;
      chartRef.current.applyOptions({ width: host.current.clientWidth, height });
    });
    ro.observe(host.current);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      candleRef.current = null;
      vwapRef.current = null;
    };
  }, [height]);

  async function load(nextSymbol = sym) {
    const target = normalizeSymbol(nextSymbol, "");
    if (!target) {
      candleRef.current?.setData([]);
      vwapRef.current?.setData([]);
      candleRef.current?.setMarkers([]);
      setError("");
      setMeta("Enter a ticker to load public 5m bars");
      return;
    }
    setBusy(true);
    setError("");
    setMeta(`Loading ${target}…`);
    try {
      const payload = await api.bars(target);
      const bars = parseBars(payload);
      const publicOk = isPublicSource(payload.source) && bars.length > 0;
      if (!publicOk) {
        candleRef.current?.setData([]);
        vwapRef.current?.setData([]);
        candleRef.current?.setMarkers([]);
        const reason = payload.fallback_reason || `No public bars for ${target}`;
        setMeta(reason);
        setError(reason);
        return;
      }
      const or = openingRange(bars);
      const vwaps = sessionVwap(bars);
      const brk = findBreakout(bars, or, vwaps);

      const candleData: CandlestickData[] = bars.map((b) => ({
        time: toUnix(b.ts),
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }));
      const vwapData: LineData[] = [];
      bars.forEach((b, i) => {
        const value = vwaps[i];
        if (value == null) return;
        vwapData.push({ time: toUnix(b.ts), value });
      });

      candleRef.current?.setData(candleData);
      vwapRef.current?.setData(vwapData);
      if (brk) {
        candleRef.current?.setMarkers([
          {
            time: toUnix(brk.bar.ts),
            position: "belowBar",
            color: "#ff6b00",
            shape: "arrowUp",
            text: "ORB",
          },
        ]);
      } else {
        candleRef.current?.setMarkers([]);
      }
      chartRef.current?.timeScale().fitContent();

      const parts = [`${bars.length} RTH 5m bars`, `source: ${sourceLabel(payload.source)}`];
      if (or) parts.push(`OR ${or.low.toFixed(2)}–${or.high.toFixed(2)}`);
      if (brk) parts.push(`breakout @ ${brk.bar.close.toFixed(2)}`);
      else parts.push("no qualifying breakout yet");
      setMeta(parts.join(" · "));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chart failed");
      setMeta("Could not load bars");
    } finally {
      setBusy(false);
    }
  }

  function selectSymbol(next: string) {
    const normalized = normalizeSymbol(next, "");
    setSym(normalized);
    onSymbolChange?.(normalized);
  }

  useEffect(() => {
    void load(sym);
  }, [sym]);

  const pickerOptions = options?.length ? options : [...SUGGESTED_SYMBOLS];

  return (
    <section className={`panel orb-chart${compact ? " compact" : ""}`}>
      {!compact && (
        <div className="split">
          <div>
            <p className="kicker">ORB · public bars</p>
            <h2>{sym} chart</h2>
          </div>
          <div className="symbol-picker-row">
            <SymbolPicker value={sym} onChange={selectSymbol} options={pickerOptions} id="orb-chart-symbol" />
            <button className="btn primary" type="button" disabled={busy} onClick={() => void load(sym)}>
              {busy ? "Loading…" : "Load 5m bars"}
            </button>
          </div>
        </div>
      )}
      {compact && (
        <div className="split" style={{ marginBottom: 10 }}>
          <SymbolPicker value={sym} onChange={selectSymbol} options={pickerOptions} id={`orb-compact-${sym}`} />
          <button className="btn" type="button" disabled={busy} onClick={() => void load(sym)}>
            {busy ? "…" : "Refresh"}
          </button>
        </div>
      )}
      {error && <p className="note" style={{ color: "var(--down)", marginBottom: 8 }}>{error}</p>}
      <div ref={host} className="orb-chart-host" />
      <p className="note chart-meta">{meta}</p>
      <p className="note">Opening-range band uses 9:30–9:45 ET. Orange line is session VWAP. Not a live entitled feed.</p>
    </section>
  );
}

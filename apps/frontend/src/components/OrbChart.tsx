import { useEffect, useRef, useState } from "react";
import { createChart, type IChartApi, type ISeriesApi, type CandlestickData, type LineData, type UTCTimestamp } from "lightweight-charts";
import { api, type BarsPayload } from "../api";

type Bar = {
  ts: Date;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

function parseBars(payload: BarsPayload): Bar[] {
  return payload.bars.map((b) => ({
    ts: new Date(b.ts),
    open: +b.open,
    high: +b.high,
    low: +b.low,
    close: +b.close,
    volume: +b.volume,
  }));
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

function sourceLabel(source: string): string {
  if (source === "offline_demo" || source === "demo" || source === "demo_delayed" || source === "paper_sample") {
    return "paper sample";
  }
  if (source === "alpaca" || source === "yahoo") return source;
  return source;
}

function toUnix(ts: Date): UTCTimestamp {
  return Math.floor(ts.getTime() / 1000) as UTCTimestamp;
}

export function OrbChart({
  symbol = "SPY",
  height = 360,
  compact = false,
}: {
  symbol?: string;
  height?: number;
  compact?: boolean;
}) {
  const host = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const vwapRef = useRef<ISeriesApi<"Line"> | null>(null);
  const [meta, setMeta] = useState("Loading…");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sym, setSym] = useState(symbol.toUpperCase());
  const [draft, setDraft] = useState(symbol.toUpperCase());

  useEffect(() => {
    const next = symbol.toUpperCase();
    setSym(next);
    setDraft(next);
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
    setBusy(true);
    setError("");
    setMeta(`Loading ${nextSymbol}…`);
    try {
      const payload = await api.bars(nextSymbol);
      const bars = parseBars(payload);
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

      const parts = [
        `${bars.length} RTH 5m bars`,
        `source: ${sourceLabel(payload.source)}`,
      ];
      if (or) parts.push(`OR ${or.low.toFixed(2)}–${or.high.toFixed(2)}`);
      if (brk) parts.push(`breakout @ ${brk.bar.close.toFixed(2)}`);
      else parts.push("no qualifying breakout yet");
      if (payload.fallback_reason) parts.push("offline sample fallback");
      setMeta(parts.join(" · "));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chart failed");
      setMeta("Could not load bars");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void load(sym);
  }, [sym]);

  return (
    <section className={`panel orb-chart${compact ? " compact" : ""}`}>
      {!compact && (
        <div className="split">
          <div>
            <p className="kicker">ORB · any symbol</p>
            <h2>{sym} chart</h2>
          </div>
          <form
            className="row"
            style={{ marginTop: 0 }}
            onSubmit={(event) => {
              event.preventDefault();
              const next = draft.trim().toUpperCase() || "SPY";
              setDraft(next);
              setSym(next);
            }}
          >
            <label className="chart-symbol">
              Symbol
              <input
                value={draft}
                maxLength={12}
                onChange={(event) => setDraft(event.target.value.toUpperCase())}
                aria-label="Chart symbol"
              />
            </label>
            <button className="btn primary" type="submit" disabled={busy}>
              {busy ? "Loading…" : "Load 5m bars"}
            </button>
          </form>
        </div>
      )}
      {compact && (
        <div className="split" style={{ marginBottom: 10 }}>
          <span className="label">{sym} ORB</span>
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

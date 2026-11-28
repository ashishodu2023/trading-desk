import { useEffect, useRef, useState } from "react";

const TICK_MS = 240;

function tone(previous: string, value: string): "up" | "down" | "" {
  const read = (raw: string) => Number(raw.replace(/[^0-9.-]/g, ""));
  const before = read(previous);
  const after = read(value);
  if (!Number.isFinite(before) || !Number.isFinite(after) || before === after) return "";
  return after > before ? "up" : "down";
}

/** Soft opacity/transform flash when a displayed number changes. Motion is CSS-only. */
export function Tick({ value }: { value: string }) {
  const previous = useRef(value);
  const [motion, setMotion] = useState("");
  const frame = useRef(0);

  useEffect(() => {
    if (previous.current === value) return;
    const next = tone(previous.current, value);
    previous.current = value;
    window.cancelAnimationFrame(frame.current);
    setMotion("");
    frame.current = window.requestAnimationFrame(() => {
      setMotion(next ? `is-updating ${next}` : "is-updating");
    });
    const timer = window.setTimeout(() => setMotion(""), TICK_MS);
    return () => {
      window.cancelAnimationFrame(frame.current);
      window.clearTimeout(timer);
    };
  }, [value]);

  return <span className={motion ? `tick ${motion}` : "tick"}>{value}</span>;
}

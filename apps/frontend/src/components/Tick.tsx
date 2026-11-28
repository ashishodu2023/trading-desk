import { useEffect, useRef, useState } from "react";

function tone(previous: string, value: string): "up" | "down" | "" {
  const read = (raw: string) => Number(raw.replace(/[^0-9.-]/g, ""));
  const before = read(previous);
  const after = read(value);
  if (!Number.isFinite(before) || !Number.isFinite(after) || before === after) return "";
  return after > before ? "up" : "down";
}

/** Brief highlight when a displayed number changes. Motion is CSS-only. */
export function Tick({ value }: { value: string }) {
  const previous = useRef(value);
  const [motion, setMotion] = useState("");

  useEffect(() => {
    if (previous.current === value) return;
    const next = tone(previous.current, value);
    previous.current = value;
    setMotion(next ? `is-updating ${next}` : "is-updating");
    const timer = window.setTimeout(() => setMotion(""), 260);
    return () => window.clearTimeout(timer);
  }, [value]);

  return <span className={motion ? `tick ${motion}` : "tick"}>{value}</span>;
}

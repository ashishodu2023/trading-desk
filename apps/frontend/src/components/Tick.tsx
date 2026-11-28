import { useEffect, useRef, useState } from "react";

/** Brief highlight when a displayed number changes. Motion is CSS-only. */
export function Tick({ value }: { value: string }) {
  const previous = useRef(value);
  const [updating, setUpdating] = useState(false);

  useEffect(() => {
    if (previous.current === value) return;
    previous.current = value;
    setUpdating(true);
    const timer = window.setTimeout(() => setUpdating(false), 180);
    return () => window.clearTimeout(timer);
  }, [value]);

  return <span className={updating ? "tick is-updating" : "tick"}>{value}</span>;
}

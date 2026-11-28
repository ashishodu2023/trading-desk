import { useEffect, useRef, useState } from "react";
import { clock } from "../format";

const TICK_MS = 220;

/** Countdown that soft-ticks on second change without remounting the node. */
export function Countdown({ seconds, late }: { seconds: number; late?: boolean }) {
  const previous = useRef(seconds);
  const [ticking, setTicking] = useState(false);
  const frame = useRef(0);

  useEffect(() => {
    if (previous.current === seconds) return;
    previous.current = seconds;
    window.cancelAnimationFrame(frame.current);
    setTicking(false);
    frame.current = window.requestAnimationFrame(() => setTicking(true));
    const timer = window.setTimeout(() => setTicking(false), TICK_MS);
    return () => {
      window.cancelAnimationFrame(frame.current);
      window.clearTimeout(timer);
    };
  }, [seconds]);

  const classes = ["countdown", late ? "late" : "", ticking ? "is-ticking" : ""].filter(Boolean).join(" ");
  return <div className={classes}>{clock(seconds)}</div>;
}

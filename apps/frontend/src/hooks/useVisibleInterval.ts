import { useEffect } from "react";

/** Run `tick` immediately, then on an interval only while the tab is visible. */
export function useVisibleInterval(tick: () => void, ms: number) {
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const run = () => {
      if (!cancelled) tick();
    };

    const clear = () => {
      if (timer !== undefined) {
        window.clearInterval(timer);
        timer = undefined;
      }
    };

    const arm = () => {
      clear();
      if (document.hidden) return;
      timer = window.setInterval(run, ms);
    };

    const onVisibility = () => {
      if (document.hidden) {
        clear();
        return;
      }
      run();
      arm();
    };

    run();
    arm();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelled = true;
      clear();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [tick, ms]);
}

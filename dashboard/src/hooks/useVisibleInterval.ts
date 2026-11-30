import { useEffect, useRef } from "react";

interface VisibleIntervalOptions {
  /** False stops the clock; turning it on again starts it as a mount does. */
  enabled?: boolean;
  /** False waits one interval for the first read after the clock starts, for
   *  a screen that loads on its own and refreshes only while something moves:
   *  the answer that turned the clock on, or the screen's own load at mount,
   *  has just arrived, and asking again at once would ask the same question
   *  twice. */
  leading?: boolean;
}

/* Run `poll` now and every `ms` while the page is visible. A hidden tab or a
   window behind others polls nothing: the reads behind these polls are the
   app's heaviest, and a second window would double them for a screen no one
   sees. Coming back reads once at once, then on the cadence again.

   A new cadence or a new `poll` keeps the clock: the next read comes `ms` after
   the last one, not at once. The status poll switches to its fast cadence
   because of the answer it just read, and reading again at once would ask the
   same question twice. A remount reads at once: the reader may have dropped
   the answer of a read it started before it unmounted (SyncState retires
   them), and StrictMode's practice unmount keeps this hook's refs. */
export function useVisibleInterval(
  poll: () => void,
  ms: number,
  { enabled = true, leading = true }: VisibleIntervalOptions = {},
): void {
  // When the clock last read: undefined until it starts, then -Infinity (the
  // first read is due at once) or, with `leading: false`, the start itself.
  const last = useRef<number | undefined>(undefined);
  useEffect(() => () => {
    last.current = undefined;
  }, []);
  useEffect(() => {
    if (!enabled) {
      last.current = undefined;
      return;
    }
    last.current ??= leading ? -Infinity : Date.now();
    let timer: number | null = null;
    const read = () => {
      last.current = Date.now();
      poll();
    };
    const schedule = (wait: number) => {
      timer = window.setTimeout(() => {
        read();
        schedule(ms);
      }, wait);
    };
    const start = (atOnce: boolean) => {
      if (timer !== null) return;
      const since = Date.now() - (last.current ?? -Infinity);
      if (atOnce || since >= ms) {
        read();
        schedule(ms);
      } else {
        schedule(ms - since);
      }
    };
    const stop = () => {
      if (timer === null) return;
      window.clearTimeout(timer);
      timer = null;
    };
    const follow = () => (document.visibilityState === "hidden" ? stop() : start(true));
    if (document.visibilityState !== "hidden") start(false);
    document.addEventListener("visibilitychange", follow);
    return () => {
      document.removeEventListener("visibilitychange", follow);
      stop();
    };
  }, [poll, ms, enabled, leading]);
}

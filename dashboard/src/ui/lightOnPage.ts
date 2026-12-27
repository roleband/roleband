import { useSyncExternalStore } from "react";

/* Whether a page shows the light in one of its scenes. There is one of him, so the one that plays
 * in the top bar keeps to his corner while he is on the page. */

let shown = 0;
const listeners = new Set<() => void>();
const change = (by: number) => {
  shown += by;
  listeners.forEach((listener) => listener());
};

/** Says he is on the page until the answer is called. */
export function lightOnPage(): () => void {
  change(1);
  return () => change(-1);
}

const listen = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export const useLightOnPage = (): boolean => useSyncExternalStore(listen, () => shown > 0);

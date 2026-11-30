import { useSyncExternalStore } from "react";

/* Whether the side bar is being arranged. The Features page opens and closes
 * the mode ("Arrange menu", "Done"); the side bar is where the entries move.
 * Held for the page, not saved: a reload opens the side bar as it is. */

let arranging = false;
const listeners = new Set<() => void>();

export function setArranging(next: boolean): void {
  if (next === arranging) return;
  arranging = next;
  listeners.forEach((listener) => listener());
}

function onArranging(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useArranging(): boolean {
  return useSyncExternalStore(onArranging, () => arranging);
}

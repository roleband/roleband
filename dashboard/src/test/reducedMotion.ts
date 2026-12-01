import { vi } from "vitest";

/** Sets the person's reduced-motion setting for a test: `matchMedia` answers
 *  the reduced-motion query with `reduce` and every other query with false.
 *  Undo with `vi.unstubAllGlobals()`. */
export function setReducedMotion(reduce: boolean): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: reduce && query.includes("prefers-reduced-motion"),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
}

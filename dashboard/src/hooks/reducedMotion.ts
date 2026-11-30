import { useMediaQuery } from "./useMediaQuery";

const QUERY = "(prefers-reduced-motion: reduce)";

/** Whether the person asked for reduced motion, read at the moment of the
 *  call: for a handler or an effect that decides once, as it runs. False where
 *  `matchMedia` is unavailable. */
export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(QUERY).matches;
}

/** The same answer for a render, kept current when the setting changes. */
export function usePrefersReducedMotion(): boolean {
  return useMediaQuery(QUERY);
}

import { type RefObject, useLayoutEffect } from "react";
import { placeLeft, placeTop } from "./place";

/** Space between the trigger and the tip. Abbr.css bridges it. */
export const GAP = 7;
const MARGIN = 8;
/** The tip stylesheets' width cap, repeated where a hung tip narrows it to its host. */
const MAX_WIDTH = "320px, calc(100vw / var(--page-zoom, 1) - 40px)";

/** Whether this engine can open a popover. One that only knows the attribute
 *  hides the element and can never show it, so the attribute is set only where
 *  the call that shows it exists; elsewhere the tip is a fixed element. */
export const POPOVER = typeof HTMLElement !== "undefined" && "showPopover" in HTMLElement.prototype;

/** While `open`, shows `tip` in the top layer (`popover="manual"`) and places it
 *  in window coordinates beside `trigger`: below it, above when below would run
 *  off the window, and held inside the window's side margins (ui/place).
 *  Placed inside the page instead, a tip is cut off by the first scrolling or
 *  clipping box around it, and while hidden it still widens that box.
 *
 *  `align="end"` lines the tip up with the trigger's right edge. `hangFrom`
 *  names an ancestor (a CSS selector) the tip hangs below instead, no wider
 *  than that box. ui/InfoTip and ui/Abbr both place through here. */
export function useTipPlacement(
  open: boolean,
  trigger: RefObject<HTMLElement | null>,
  tip: RefObject<HTMLElement | null>,
  { align = "start", hangFrom }: { align?: "start" | "end"; hangFrom?: string } = {},
) {
  useLayoutEffect(() => {
    const panel = tip.current;
    const anchor = trigger.current;
    if (!open || !panel || !anchor) return;
    if (POPOVER && !panel.matches(":popover-open")) panel.showPopover();
    const place = () => {
      const host = hangFrom ? anchor.closest(hangFrom) : null;
      const from = (host ?? anchor).getBoundingClientRect();
      // Capped to the host's width before it is measured, so the measure is the
      // size it is placed at.
      if (host) panel.style.maxWidth = `min(${from.width}px, ${MAX_WIDTH})`;
      else panel.style.removeProperty("max-width");
      const options = { gap: GAP, margin: MARGIN, align };
      const top = placeTop(from, panel.offsetHeight, window.innerHeight, options);
      panel.style.top = `${top}px`;
      panel.style.left = `${placeLeft(from, panel.offsetWidth, window.innerWidth, options)}px`;
      // Which side of the trigger it landed on, for a tip that bridges the gap.
      panel.dataset.side = top >= from.bottom ? "below" : "above";
    };
    place();
    // A scroll anywhere (a dialog's own included) moves the trigger under it.
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
      if (POPOVER && panel.matches(":popover-open")) panel.hidePopover();
    };
  }, [open, align, hangFrom, trigger, tip]);
}

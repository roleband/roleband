import { CSSProperties, ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useInRouterContext, useScreenKey } from "../routing/screen";
import { Overlay } from "./Overlay";
import { placeLeft, placeTop, type Side } from "./place";
import "./Popover.css";

// Anchor-positioned, non-modal overlay shell: glass panel below (or above) its
// anchor, clear click-catcher behind it, Escape/outside-click to close, focus
// restored to the anchor on close. Filter popovers, hover cards, and menus
// build on this instead of hand-rolling scrims + placement math.

const GAP = 6;
const MARGIN = 8;

const unzoomed = (box: DOMRect, zoom: number): Side => ({
  top: box.top / zoom, bottom: box.bottom / zoom, left: box.left / zoom, right: box.right / zoom,
});

/* A popover belongs to the SCREEN it was opened on — the toast's rule,
 * for the same reason. Leaving closes it, and a cover counts as
 * leaving (`routing/screen`); a query change does not. The page under a cover
 * stays MOUNTED, so a popover opened on the list would outlive it: the compare
 * roster, whose own primary is what opens the comparison, would stay open, and
 * since a cover ranks below a popover (ui/Overlay.css) it would float over the
 * comparison.
 * A child for the reason Toast's is: no Router, no screen — inert. */
function LeaveCloses({ onLeave }: { onLeave: () => void }) {
  const screen = useScreenKey();
  const openedOn = useRef(screen);
  useEffect(() => {
    if (screen === openedOn.current) return;
    openedOn.current = screen;
    onLeave();
  }, [screen, onLeave]);
  return null;
}

export interface PopoverProps {
  isOpen: boolean;
  onClose: () => void;
  /** Element the popover attaches to (usually the trigger button). */
  anchor: HTMLElement | null;
  children: ReactNode;
  label: string;
  /** Horizontal alignment against the anchor. Default "start". */
  align?: "start" | "end";
  /** A column the panel spans instead: it takes this element's left and right
      edges, so it lines up with the content around its anchor. `align` is
      then unused. */
  within?: HTMLElement | null;
  className?: string;
  /** See Overlay. A hover-opened popover passes false for both: no focus
      theft, and no click-catcher over the page — the opener owns closing. */
  takeFocus?: boolean;
  closeOnScrim?: boolean;
}

/** Fired on the window when the root element's zoom changes without a
    resize (first setup's magnification, settled by a late font): an open
    panel is placed again. */
export const ZOOM_CHANGE = "setupzoomchange";

export function Popover({
  isOpen,
  onClose,
  anchor,
  children,
  label,
  align = "start",
  within,
  className,
  takeFocus = true,
  closeOnScrim = true,
}: PopoverProps) {
  const [inner, setInner] = useState<HTMLDivElement | null>(null);
  const [pos, setPos] = useState<CSSProperties>({});
  const inRouter = useInRouterContext();

  // Place below the anchor, clamped to the viewport; flip above when the
  // measured panel would fall off the bottom (CompanyHoverCard convention).
  // Content that arrives after opening changes the panel's height, and with it
  // the side that fits, so a size change places the panel again.
  useLayoutEffect(() => {
    if (!isOpen || !anchor) return;
    const compute = () => {
      // Under first setup's magnification (CSS `zoom` on the root element) a
      // measured box and the window come in screen pixels, while the panel is
      // placed and sized in the page's own: every measure is divided back.
      const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
      const rect = unzoomed(anchor.getBoundingClientRect(), zoom);
      const options = { gap: GAP, margin: MARGIN, align };
      const top = placeTop(rect, inner?.offsetHeight ?? 0, window.innerHeight / zoom, options);
      if (within) {
        const column = unzoomed(within.getBoundingClientRect(), zoom);
        setPos({ top, left: column.left, width: column.right - column.left });
        return;
      }
      setPos({ top, left: placeLeft(rect, inner?.offsetWidth ?? 0, window.innerWidth / zoom, options) });
    };
    compute();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(compute);
    if (inner) ro?.observe(inner);
    // The page, or a window's body, scrolled under the panel: it follows its
    // anchor. A scroll inside the panel moves nothing it is placed by.
    const scrolled = (event: Event) => {
      if (!(event.target instanceof Node && inner?.contains(event.target))) compute();
    };
    window.addEventListener("resize", compute);
    window.addEventListener(ZOOM_CHANGE, compute);
    window.addEventListener("scroll", scrolled, true);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", compute);
      window.removeEventListener(ZOOM_CHANGE, compute);
      window.removeEventListener("scroll", scrolled, true);
    };
  }, [isOpen, anchor, align, within, inner]);

  return (
    <>
      {isOpen && inRouter && <LeaveCloses onLeave={onClose} />}
      <Overlay
        isOpen={isOpen}
        onClose={onClose}
        label={label}
        modal={false}
        scrim={false}
        takeFocus={takeFocus}
        quietReturn
        closeOnScrim={closeOnScrim}
        className={`ui-popover${within ? " ui-popover-spans" : ""}${className ? ` ${className}` : ""}`}
        style={{ position: "fixed", ...pos }}
      >
        <div ref={setInner} className="ui-popover-inner">
          {children}
        </div>
      </Overlay>
    </>
  );
}

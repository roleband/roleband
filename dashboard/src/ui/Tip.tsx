import "./Tip.css";
import { useMemo, useRef, type ReactNode } from "react";
import { useEscapeLayer } from "./escapeLayer";
import { POPOVER, useTipPlacement } from "./useTipPlacement";

/** A tip beside an element that cannot carry one itself, open for as long as
 *  it is drawn: the caller decides when (a Board card opens one while the
 *  pointer is over a mark that its title link covers). ui/InfoTip and ui/Abbr
 *  are the marks that open their own.
 *
 *  It opens in the top layer and is placed as theirs are (ui/useTipPlacement):
 *  below the anchor, above it near the window's foot. The pointer passes
 *  through it, so what it covers still answers. It is hidden from assistive
 *  technology: whatever it says, the caller says in its own words too.
 *
 *  One taller than the window is cut at the window, and its foot fades to say
 *  so (`data-cut`).
 *
 *  `roomy` gives a list the inset of a small panel; a few words need none. */
export function Tip({ anchor, onDismiss, roomy = false, children }: {
  anchor: HTMLElement;
  /** Escape was pressed: the caller stops drawing the tip. */
  onDismiss: () => void;
  roomy?: boolean;
  children: ReactNode;
}) {
  const trigger = useMemo(() => ({ current: anchor }), [anchor]);
  const tip = useRef<HTMLDivElement | null>(null);
  useEscapeLayer(true, onDismiss);
  useTipPlacement(true, trigger, tip, { marksCut: true });
  return (
    <div ref={tip} className="ui-tip" data-roomy={roomy || undefined} aria-hidden="true" popover={POPOVER ? "manual" : undefined}>
      {children}
    </div>
  );
}

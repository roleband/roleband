import "./Abbr.css";
import { useEffect, useRef, useState } from "react";
import { useEscapeLayer } from "./escapeLayer";
import { POPOVER, useTipPlacement } from "./useTipPlacement";

/** A short form in a column, row or chip too narrow for the full words
 *  (Est. TC). The eye reads the short form and gets the full words in a tip on
 *  hover, or on keyboard focus of the control it sits in; a screen reader hears
 *  only the full words, since an abbreviation spoken letter by letter means
 *  nothing.
 *
 *  The tip is the app's own, not `title`: a browser's title tooltip waits, and
 *  some hosts never show it at all. It opens in the top layer like ui/InfoTip's
 *  (ui/useTipPlacement), so no box around the label cuts it off or is widened
 *  by it. It reaches back across the gap to the short form (Abbr.css), so the
 *  pointer can move onto it at any speed without leaving, and Escape hides it
 *  without moving the pointer or the focus; it shows again on the next entry
 *  or focus. */
export function Abbr({ short, full }: { short: string; full: string }) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const open = (hovered || focused) && !dismissed;
  useEscapeLayer(open, () => setDismissed(true));
  const trigger = useRef<HTMLElement | null>(null);
  const tip = useRef<HTMLSpanElement | null>(null);
  useTipPlacement(open, trigger, tip);

  // Inside a control (a sort button) the control holds the focus, so its
  // keyboard focus opens the tip.
  useEffect(() => {
    const control = trigger.current?.closest("button");
    if (!control) return;
    const onFocus = () => {
      if (!control.matches(":focus-visible")) return;
      setDismissed(false);
      setFocused(true);
    };
    const onBlur = () => setFocused(false);
    control.addEventListener("focus", onFocus);
    control.addEventListener("blur", onBlur);
    return () => {
      control.removeEventListener("focus", onFocus);
      control.removeEventListener("blur", onBlur);
    };
  }, []);

  return (
    <abbr
      ref={trigger}
      className="ui-abbr"
      // The tip is inside the abbr, so moving onto it is no leave.
      onPointerEnter={() => {
        setDismissed(false);
        setHovered(true);
      }}
      onPointerLeave={() => setHovered(false)}
    >
      <span className="ui-abbr-short" aria-hidden="true">
        {short}
      </span>
      <span className="sr-only">{full}</span>
      <span
        ref={tip}
        className="ui-abbr-tip"
        aria-hidden="true"
        popover={POPOVER ? "manual" : undefined}
        data-open={open ? "" : undefined}
      >
        {full}
      </span>
    </abbr>
  );
}

import "./Abbr.css";
import { useEffect, useRef, useState } from "react";
import { useEscapeLayer } from "./escapeLayer";
import { POPOVER, useTipPlacement } from "./useTipPlacement";

/** How long the tip stays after the pointer leaves the short form, so the
 *  pointer can cross the gap onto the tip and keep it open. */
export const LEAVE_GRACE_MS = 150;

/** A short form in a column, row or chip too narrow for the full words
 *  (Est. TC). The eye reads the short form and gets the full words in a tip on
 *  hover, or on keyboard focus of the control it sits in; a screen reader hears
 *  only the full words, since an abbreviation spoken letter by letter means
 *  nothing.
 *
 *  The tip is the app's own, not `title`: a browser's title tooltip waits, and
 *  some hosts never show it at all. It opens in the top layer like ui/InfoTip's
 *  (ui/useTipPlacement), so no box around the label cuts it off or is widened
 *  by it. The pointer can move onto it, and Escape hides it without moving the
 *  pointer or the focus; it shows again on the next entry or focus. */
export function Abbr({ short, full }: { short: string; full: string }) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const open = (hovered || focused) && !dismissed;
  useEscapeLayer(open, () => setDismissed(true));
  const trigger = useRef<HTMLElement | null>(null);
  const tip = useRef<HTMLSpanElement | null>(null);
  const leaving = useRef<number | undefined>(undefined);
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
  useEffect(() => () => window.clearTimeout(leaving.current), []);

  return (
    <abbr
      ref={trigger}
      className="ui-abbr"
      onPointerEnter={() => {
        // Crossing onto the tip within the grace keeps it open, and keeps it
        // hidden if Escape hid it; only a new entry shows it again.
        const crossing = leaving.current !== undefined;
        window.clearTimeout(leaving.current);
        leaving.current = undefined;
        if (!crossing) setDismissed(false);
        setHovered(true);
      }}
      onPointerLeave={() => {
        leaving.current = window.setTimeout(() => {
          leaving.current = undefined;
          setHovered(false);
        }, LEAVE_GRACE_MS);
      }}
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

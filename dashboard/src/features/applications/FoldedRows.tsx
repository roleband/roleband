import { useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Button, Icon } from "../../ui";
import { playCount, type RowMotion } from "./rowMotion";

/** Rows folded under one line that says how many, closed at first: the arrow
 *  stands in the ticks' column and the words where the rows' words are.
 *  Pressed, the rows open in place under the line and fold away again with
 *  the list's motion (`RowMotion.fold`); the count rises or drops into its
 *  place when it changes. With no row there is no line. */
export function FoldedRows({ count, words, motion, box, children }: {
  count: number;
  /** The line's words, which say the count. */
  words: string;
  motion: RowMotion;
  /** The fold's own box, for a caller that looks into its rows. */
  box?: RefObject<HTMLDivElement | null>;
  /** The rows, drawn only while open: a list that carries `id`. */
  children: (id: string) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const own = useRef<HTMLDivElement>(null);
  const fold = box ?? own;
  // Opening or folding draws only this list, not the rows around it, so the
  // fold plays from here.
  useLayoutEffect(() => {
    motion.settle();
  }, [motion, open]);
  const shown = useRef<HTMLSpanElement>(null);
  const counted = useRef(count);
  useLayoutEffect(() => {
    const was = counted.current;
    counted.current = count;
    if (was !== count && shown.current) playCount(shown.current, count > was);
  }, [count]);
  if (count === 0) return null;
  return (
    <div className="app-ws-done" ref={fold}>
      <Button
        variant="link"
        className="ui-btn-quiet app-ws-done-toggle"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        onClick={() => {
          // The rows open as the mirror of a row folding into them.
          motion.fold(
            !open,
            document.getElementById(listId),
            () => fold.current?.querySelector(":scope > .app-ws-done-toggle > svg") ?? null,
          );
          setOpen((was) => !was);
        }}
      >
        <Icon name={open ? "chevronDown" : "chevronRight"} size={12} />
        <span ref={shown} className="app-ws-done-count">{words}</span>
      </Button>
      {open && children(listId)}
    </div>
  );
}

import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import "./PickList.css";

/* One record chosen from many, the command palette's way: unframed rows, one
 * of them highlighted, the arrows move the highlight and Enter or a click
 * chooses (docs/ui.md, "Windows"). Never a stack of buttons in a form.
 *
 * The keyboard stays in the field that filters the list, a combobox naming
 * the highlighted row in `aria-activedescendant` (`pickListField`). Rows are
 * not tab stops: Tab leaves the list for the window's next control. */

export interface PickListProps<T> {
  /** The listbox's id, which its field names in `aria-controls`. */
  id: string;
  /** The listbox's accessible name. */
  label: string;
  items: readonly T[];
  /** A key unique among the items, also used in each row's id. */
  keyOf: (item: T) => string | number;
  /** The highlighted row's index. */
  active: number;
  onActive: (index: number) => void;
  onPick: (item: T) => void;
  /** A row's content. */
  children: (item: T) => ReactNode;
}

/** The id of the row an item is drawn in. */
export const pickOptionId = (list: string, key: string | number) =>
  `${list}-opt-${String(key).replace(/[^\w-]/g, "_")}`;

export function PickList<T>({ id, label, items, keyOf, active, onActive, onPick, children }: PickListProps<T>) {
  const list = useRef<HTMLDivElement>(null);
  /* A row takes the highlight only when the pointer has MOVED over it:
     arrowing scrolls rows under a resting pointer, which the browser reports
     as the pointer entering them, and Enter would then choose a row the
     keyboard never reached. */
  const pointerAt = useRef<{ x: number; y: number } | null>(null);
  const moved = (event: { clientX: number; clientY: number }) => {
    const last = pointerAt.current;
    pointerAt.current = { x: event.clientX, y: event.clientY };
    return last !== null && (last.x !== event.clientX || last.y !== event.clientY);
  };

  const activeKey = items[active] != null ? keyOf(items[active]) : null;
  // The rows shown, as one value: new results that keep the same highlighted
  // row still bring it back into view, where a scroll may have left it.
  const shown = items.map((item) => String(keyOf(item))).join("\n");
  useEffect(() => {
    if (activeKey == null) return;
    list.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest" });
  }, [activeKey, shown]);

  // No rows, no list: a listbox needs an option, and the field then names none.
  if (items.length === 0) return null;
  return (
    <div ref={list} id={id} className="ui-picklist" role="listbox" aria-label={label}>
      {items.map((item, index) => {
        const key = keyOf(item);
        return (
          <button
            key={key}
            id={pickOptionId(id, key)}
            type="button"
            role="option"
            tabIndex={-1}
            aria-selected={index === active}
            className={`ui-picklist-option${index === active ? " is-cursor" : ""}`}
            onMouseMove={(event) => {
              if (moved(event) && index !== active) onActive(index);
            }}
            onClick={() => onPick(item)}
          >
            {children(item)}
          </button>
        );
      })}
    </div>
  );
}

/** The field's side of the list: the combobox attributes it carries and the
 *  keys it answers. The arrows move the highlight and stop at either end;
 *  Enter chooses the highlighted row, and with no row does nothing, so the
 *  field alone never submits the form around it. */
export function pickListField<T>({ id, items, keyOf, active, onActive, onPick }: Omit<PickListProps<T>, "label" | "children">) {
  const at = items[active];
  return {
    role: "combobox" as const,
    // With no option the list is not drawn, so the field names none.
    "aria-expanded": items.length > 0,
    "aria-controls": items.length > 0 ? id : undefined,
    "aria-autocomplete": "list" as const,
    "aria-activedescendant": at != null ? pickOptionId(id, keyOf(at)) : undefined,
    onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => {
      if (event.nativeEvent.isComposing) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const next = active + (event.key === "ArrowDown" ? 1 : -1);
        if (next >= 0 && next < items.length) onActive(next);
      } else if (event.key === "Enter") {
        event.preventDefault();
        if (at != null) onPick(at);
      }
    },
  };
}

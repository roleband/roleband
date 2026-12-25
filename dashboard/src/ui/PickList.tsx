import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { Popover } from "./Popover";
import "./PickList.css";
import { composing } from "./composing";

/* One record chosen from many, the command palette's way: unframed rows, one
 * of them highlighted, the arrows move the highlight and Enter or a click
 * chooses (docs/ui.md, "Windows"). Never a stack of buttons in a form.
 *
 * The keyboard stays in the field that filters the list, a combobox naming
 * the highlighted row in `aria-activedescendant` (`pickListField`). Rows are
 * not tab stops: Tab leaves the list for the window's next control, and a
 * press on a row never takes the focus from the field.
 *
 * Two forms. In the step, the list stands under its field where the window
 * or the step gives it room (quick capture). In a layer, `PickLayer` opens it
 * under its field over what is below, so the page never moves. */

export interface PickListProps<T> {
  /** The listbox's id, which its field names in `aria-controls`. */
  id: string;
  /** The listbox's accessible name. */
  label: string;
  items: readonly T[];
  /** A key unique among the items and the pinned row, also used in each row's id. */
  keyOf: (item: T) => string | number;
  /** The highlighted row's index, the pinned row counted last. A row that
   *  cannot be chosen passes the highlight on to the next one that can. */
  active: number;
  onActive: (index: number) => void;
  onPick: (item: T) => void;
  /** A row's content. */
  children: (item: T) => ReactNode;
  /** Why a row cannot be chosen, said on its right; null for a row that can. */
  reasonOf?: (item: T) => ReactNode;
  /** The heading over a row's group. Rows of one group stand together; a
   *  heading is not a row, and the arrows never stop on it. */
  groupOf?: (item: T) => string | null;
  /** A row kept under the list, in sight however far it scrolls, and the
   *  arrows' last stop. It is drawn even when no item matches. */
  pinned?: T;
  /** The line drawn in place of the rows when no item matches, above a
   *  pinned row. Without a pinned row there is no list to draw it in. */
  empty?: ReactNode;
}

/** The items whose name holds what was typed, each kept in its own order:
 *  names that begin with it first, then names that hold it further in.
 *  Nothing typed matches nothing. */
export function pickMatches<T>(items: readonly T[], typed: string, nameOf: (item: T) => string): T[] {
  const needle = typed.trim().toLocaleLowerCase();
  if (!needle) return [];
  const begins: T[] = [];
  const holds: T[] = [];
  for (const item of items) {
    const name = nameOf(item).toLocaleLowerCase();
    if (name.startsWith(needle)) begins.push(item);
    else if (name.includes(needle)) holds.push(item);
  }
  return [...begins, ...holds];
}

/** The id of the row an item is drawn in. */
export const pickOptionId = (list: string, key: string | number) =>
  `${list}-opt-${String(key).replace(/[^\w-]/g, "_")}`;

const keepFocus = (event: MouseEvent) => event.preventDefault();

type Rows<T> = Pick<PickListProps<T>, "items" | "pinned" | "reasonOf">;

/** Every row the arrows can reach, the pinned row last. */
function rowsOf<T>({ items, pinned }: Rows<T>): readonly T[] {
  return pinned === undefined ? items : [...items, pinned];
}

const canChoose = <T,>(reasonOf: Rows<T>["reasonOf"], row: T | undefined): row is T =>
  row !== undefined && (reasonOf?.(row) ?? null) == null;

/** The row the highlight is on: `active` when that row can be chosen, else
 *  the next one after it that can, else the last one before it; -1 when no
 *  row can be chosen. */
function settled<T>(list: Rows<T>, active: number): number {
  const rows = rowsOf(list);
  if (canChoose(list.reasonOf, rows[active])) return active;
  for (let at = Math.max(0, active + 1); at < rows.length; at += 1) {
    if (canChoose(list.reasonOf, rows[at])) return at;
  }
  for (let at = Math.min(active - 1, rows.length - 1); at >= 0; at -= 1) {
    if (canChoose(list.reasonOf, rows[at])) return at;
  }
  return -1;
}

export function PickList<T>({
  id, label, items, keyOf, active, onActive, onPick, children, reasonOf, groupOf, pinned, empty,
}: PickListProps<T>) {
  const list = useRef<HTMLDivElement>(null);
  const headings = useId();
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

  const rows = rowsOf({ items, pinned });
  const at = settled({ items, pinned, reasonOf }, active);
  const activeKey = rows[at] != null ? keyOf(rows[at]) : null;
  // The rows shown, as one value: new results that keep the same highlighted
  // row still bring it back into view, where a scroll may have left it.
  const shown = items.map((item) => String(keyOf(item))).join("\n");
  useEffect(() => {
    const option = activeKey == null ? null : list.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!option) return;
    // `scrollIntoView` scrolls the page as well as the list, which is right
    // only while the keyboard is in the field. A list drawn open further down
    // a page scrolls its own rows and leaves the page where the person is. In
    // a window the box that scrolls can be the window's body, and the page
    // under it stays put.
    if (document.activeElement?.getAttribute("aria-controls") === id || option.closest(".ui-overlay-content")) {
      option.scrollIntoView?.({ block: "nearest" });
      return;
    }
    const box = option.closest<HTMLElement>(".ui-picklist-rows");
    if (!box) return;
    const seen = box.getBoundingClientRect();
    const row = option.getBoundingClientRect();
    if (row.top < seen.top) box.scrollTop -= seen.top - row.top;
    else if (row.bottom > seen.bottom) box.scrollTop += row.bottom - seen.bottom;
  }, [activeKey, shown, id]);

  // No rows, no list: a listbox needs an option, and the field then names none.
  if (rows.length === 0) return null;

  const row = (item: T, index: number, pin = false) => {
    const key = keyOf(item);
    const reason = reasonOf?.(item) ?? null;
    const usable = reason == null;
    return (
      <button
        key={key}
        id={pickOptionId(id, key)}
        type="button"
        role="option"
        tabIndex={-1}
        aria-selected={index === at}
        aria-disabled={usable ? undefined : true}
        className={`ui-picklist-option${index === at ? " is-cursor" : ""}${usable ? "" : " is-unavailable"}${pin ? " is-pinned" : ""}`}
        onMouseMove={(event) => {
          if (moved(event) && usable && index !== at) onActive(index);
        }}
        onClick={() => {
          if (usable) onPick(item);
        }}
      >
        {children(item)}
        {/* The space keeps the reason a word of its own in the row's name;
            between flex items it draws nothing. */}
        {!usable && <>{" "}<span className="ui-picklist-reason">{reason}</span></>}
      </button>
    );
  };

  // Rows of one group stand together under its heading, in the order the
  // groups first appear.
  const runs: { group: string | null; from: number; to: number }[] = [];
  items.forEach((item, index) => {
    const group = groupOf?.(item) ?? null;
    const last = runs[runs.length - 1];
    if (last && last.group === group) last.to = index + 1;
    else runs.push({ group, from: index, to: index + 1 });
  });

  return (
    <div
      ref={list}
      id={id}
      className={`ui-picklist${pinned === undefined ? "" : " has-pinned"}`}
      role="listbox"
      aria-label={label}
    >
      {/* A press on a row or the rows' scrollbar leaves the focus in the field. */}
      <div className="ui-picklist-rows" role="none" onMouseDown={keepFocus}>
        {items.length === 0 && empty != null && <p className="ui-picklist-none" role="none">{empty}</p>}
        {runs.map(({ group, from, to }, run) => {
          const drawn = items.slice(from, to).map((item, offset) => row(item, from + offset));
          if (group == null) return <Fragment key={`run-${run}`}>{drawn}</Fragment>;
          const head = `${headings}-${run}`;
          return (
            <div key={`run-${run}`} className="ui-picklist-group" role="group" aria-labelledby={head}>
              <div id={head} className="ui-picklist-head" role="presentation">{group}</div>
              {drawn}
            </div>
          );
        })}
      </div>
      {pinned !== undefined && (
        <div className="ui-picklist-pin" role="none" onMouseDown={keepFocus}>{row(pinned, items.length, true)}</div>
      )}
    </div>
  );
}

type FieldProps<T> = Omit<PickListProps<T>, "label" | "children" | "groupOf" | "empty"> & {
  /** Whether the list is open; a layer passes false while it is closed. */
  open?: boolean;
  /** Opens a closed layer: the arrows ask for it. */
  onOpen?: () => void;
};

/** The field's side of the list: the combobox attributes it carries and the
 *  keys it answers. The arrows move the highlight over the rows that can be
 *  chosen and stop at either end; Enter chooses the highlighted row, and with
 *  no row does nothing, so the field alone never submits the form around it.
 *  With a layer closed, the arrows open it and Enter chooses nothing. */
export function pickListField<T>({ id, items, keyOf, active, onActive, onPick, reasonOf, pinned, open = true, onOpen }: FieldProps<T>) {
  const list = { items, pinned, reasonOf };
  const rows = rowsOf(list);
  const at = settled(list, active);
  const shown = open && rows.length > 0;
  const step = (from: number, by: 1 | -1) => {
    for (let next = from + by; next >= 0 && next < rows.length; next += by) {
      if (canChoose(reasonOf, rows[next])) return next;
    }
    return from;
  };
  return {
    role: "combobox" as const,
    // With no option the list is not drawn, so the field names none.
    "aria-expanded": shown,
    "aria-controls": shown ? id : undefined,
    "aria-autocomplete": "list" as const,
    "aria-activedescendant": shown && rows[at] != null ? pickOptionId(id, keyOf(rows[at])) : undefined,
    onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => {
      if (composing(event.nativeEvent)) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!open) {
          onOpen?.();
          return;
        }
        if (at < 0) return;
        const next = step(at, event.key === "ArrowDown" ? 1 : -1);
        if (next !== at) onActive(next);
      } else if (event.key === "Enter") {
        event.preventDefault();
        if (open && at >= 0) onPick(rows[at]);
      }
    },
  };
}

export interface PickLayerProps {
  open: boolean;
  /** Closes the layer: Escape, a press outside it and its field, or the
   *  focus leaving the field. */
  onClose: () => void;
  /** The field the layer opens under, and whose width it takes. */
  field: HTMLElement | null;
  /** The layer's accessible name. */
  label: string;
  /** The `PickList`, or the one line that says nothing matches. */
  children: ReactNode;
}

/** The list in a layer under its field, over what is below it: the page, or
 *  the window it stands in, keeps its size while the person types. It shows
 *  six whole rows, then scrolls. The first Escape closes the layer and leaves
 *  a window around it open; the field keeps the focus throughout. */
export function PickLayer({ open, onClose, field, label, children }: PickLayerProps) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const close = useRef(onClose);
  useLayoutEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    if (!open || !field) return;
    const inside = (node: EventTarget | null) =>
      node instanceof Node && (field.contains(node) || (box?.contains(node) ?? false));
    /* A press outside closes the layer. Outside the window the field stands
       in, it does only that: the click it becomes would reach the window's
       scrim and close the window too, where Escape closes the layer alone. A
       press on another control in the window still acts. */
    const press = (event: PointerEvent) => {
      if (inside(event.target)) return;
      close.current();
      const frame = field.closest(".ui-overlay-content");
      if (!frame || (event.target instanceof Node && frame.contains(event.target))) return;
      const swallow = (click: Event) => {
        click.preventDefault();
        click.stopPropagation();
        drop();
      };
      const drop = () => {
        document.removeEventListener("click", swallow, true);
        document.removeEventListener("pointerdown", drop, true);
      };
      document.addEventListener("click", swallow, true);
      // A press that never becomes a click leaves nothing for the next one.
      setTimeout(() => document.addEventListener("pointerdown", drop, true));
    };
    const leave = (event: FocusEvent) => {
      if (!inside(event.relatedTarget)) close.current();
    };
    document.addEventListener("pointerdown", press, true);
    field.addEventListener("focusout", leave);
    return () => {
      document.removeEventListener("pointerdown", press, true);
      field.removeEventListener("focusout", leave);
    };
  }, [open, field, box]);

  return (
    <Popover
      isOpen={open && field != null}
      onClose={onClose}
      anchor={field}
      within={field}
      label={label}
      takeFocus={false}
      closeOnScrim={false}
      className="ui-picklist-layer"
    >
      <div ref={setBox} className="ui-picklist-layer-box" role="presentation" onMouseDown={keepFocus}>
        {children}
      </div>
    </Popover>
  );
}

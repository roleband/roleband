import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode, type RefObject } from "react";
import { shellArrangeHint, shellArrangeMoved } from "../copy/gen/shell";
import { entryIcon, entryLabel, type MenuEntry, type MenuGroup } from "../navigation";
import { moveEntry, saveArrangement, type Arrangement } from "../hooks/sideBar";
import { arrangeSaveFailed, useArranging } from "../hooks/menuArrange";
import { viewChoicesRead } from "../hooks/viewChoices";
import { usePrefersReducedMotion } from "../hooks/reducedMotion";
import { Icon } from "../ui/Icon";

/* Arranging the side bar. While the mode is open, every entry but Features
 * can move: dragged with the pointer, or focused and moved with the up and
 * down arrows, which is the way that needs no dragging. A drag lifts the
 * entry under the pointer, keeps its old place open until the drop, and
 * draws a line where it will land; an entry crosses between the two groups,
 * and in the top group it lands above Features. The Pipeline moves with its
 * views, since they hang under its star. */

/** How far the pointer travels before a press becomes a drag: a press that
 *  barely moves is a press. */
const LIFT_PX = 4;
/** One short shake as the mode opens, then the entries rest. */
const CUE_MS = 600;

type Target = { group: MenuGroup; before: string | null };

interface Gap extends Target {
  x: number;
  y: number;
  left: number;
  width: number;
}

interface Drag {
  id: string;
  /** The pointer, from the side bar's top left corner. */
  x: number;
  y: number;
  /** Where the pointer took hold of the entry. */
  grabX: number;
  grabY: number;
  target: Target | null;
  line: { top: number; left: number; width: number } | null;
}

/** What a movable entry's control takes while the side bar is arranged. */
export interface HandleProps {
  "data-handle": string;
  draggable?: false;
  "aria-describedby"?: string;
  onPointerDown?: (event: PointerEvent<HTMLElement>) => void;
  onKeyDown?: (event: KeyboardEvent<HTMLElement>) => void;
  onClickCapture?: (event: MouseEvent<HTMLElement>) => void;
  onAuxClickCapture?: (event: MouseEvent<HTMLElement>) => void;
}

const HINT_ID = "rail-arrange-hint";

/** The same place it already stands in: no move to make. */
function stays(menu: Record<MenuGroup, MenuEntry[]>, id: string, target: Target): boolean {
  const ids = menu[target.group].map((entry) => entry.id);
  const at = ids.indexOf(id);
  if (at < 0) return false;
  return target.before === id || target.before === (ids[at + 1] ?? null);
}

export function useRailArrange(
  nav: RefObject<HTMLElement | null>,
  menu: Record<MenuGroup, MenuEntry[]>,
  order: Arrangement,
) {
  const arranging = useArranging();
  const reduced = usePrefersReducedMotion();
  const [cueing, setCueing] = useState(false);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const refocus = useRef<string | null>(null);
  const latest = useRef({ menu, order });
  latest.current = { menu, order };

  useEffect(() => {
    if (!arranging) {
      setDrag(null);
      setAnnouncement("");
      return;
    }
    if (reduced) return;
    setCueing(true);
    const settle = window.setTimeout(() => setCueing(false), CUE_MS);
    return () => {
      window.clearTimeout(settle);
      setCueing(false);
    };
  }, [arranging, reduced]);

  // An entry moved by keyboard may have changed groups, and so its element:
  // the focus follows it.
  useLayoutEffect(() => {
    const id = refocus.current;
    if (!id) return;
    refocus.current = null;
    nav.current?.querySelector<HTMLElement>(`[data-handle="${CSS.escape(id)}"]`)?.focus();
  });

  const move = (id: string, target: Target, by: "pointer" | "keyboard") => {
    const { menu: shown, order: saved } = latest.current;
    if (stays(shown, id, target)) return;
    // The order is saved whole, so a move starts from the saved one: made
    // before the choices are read, it would save the default order over the
    // person's. Such a move is not made, and is said as one not saved.
    if (!viewChoicesRead()) return arrangeSaveFailed();
    const next = moveEntry(saved, id, target.group, target.before);
    void saveArrangement(next).then((kept) => {
      if (!kept) arrangeSaveFailed();
    });
    if (by === "keyboard") refocus.current = id;
    const listed = [...shown.top, ...shown.foot];
    const entry = listed.find((one) => one.id === id);
    if (!entry) return;
    const ids = new Set(listed.map((one) => one.id));
    const sequence = [...next.top, ...next.foot].filter((one) => ids.has(one));
    setAnnouncement(shellArrangeMoved({ name: entryLabel(entry), index: sequence.indexOf(id) + 1, count: sequence.length }));
  };

  /* Every place an entry can land, measured once as the drag begins: before
     each listed entry of each group, and at each group's end. */
  const measure = (): Gap[] => {
    const root = nav.current;
    if (!root) return [];
    const origin = root.getBoundingClientRect();
    const gaps: Gap[] = [];
    for (const group of ["top", "foot"] as const) {
      const container = root.querySelector<HTMLElement>(`[data-group="${group}"]`);
      if (!container) continue;
      const area = container.getBoundingClientRect();
      const boxes = Array.from(container.querySelectorAll<HTMLElement>(":scope > [data-entry]"));
      const left = area.left - origin.left + 4;
      const width = Math.max(0, area.width - 8);
      const rects = boxes.map((box) => box.getBoundingClientRect());
      boxes.forEach((box, at) => {
        const rect = rects[at];
        const above = at > 0 ? rects[at - 1].bottom : rect.top - 4;
        gaps.push({ group, before: box.dataset.entry!, x: rect.left + rect.width / 2 - origin.left, y: (above + rect.top) / 2 - origin.top, left, width });
      });
      const last = rects[rects.length - 1];
      // The end of the top group is above the rule and Features; an empty
      // group's end is where its first entry would stand.
      const end = last ? last.bottom + 2 : area.top + (group === "foot" ? area.height / 2 : 0);
      gaps.push({ group, before: null, x: area.left + area.width / 2 - origin.left, y: end - origin.top, left, width });
    }
    return gaps;
  };

  const handle = (entry: MenuEntry): HandleProps => {
    if (!arranging) return { "data-handle": entry.id };
    return {
      "data-handle": entry.id,
      draggable: false,
      "aria-describedby": HINT_ID,
      // In the mode a press takes hold of the entry rather than opening it. Cancelled on its way down,
      // so a press with a key held or the middle button opens no tab either (`openNewTabsSignedIn`).
      onClickCapture: (event) => event.preventDefault(),
      onAuxClickCapture: (event) => event.preventDefault(),
      onKeyDown: (event) => {
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
        event.preventDefault();
        const { menu: shown } = latest.current;
        const top = shown.top.map((one) => one.id);
        const foot = shown.foot.map((one) => one.id);
        const inTop = top.indexOf(entry.id);
        const inFoot = foot.indexOf(entry.id);
        if (event.key === "ArrowUp") {
          if (inTop > 0) move(entry.id, { group: "top", before: top[inTop - 1] }, "keyboard");
          else if (inFoot > 0) move(entry.id, { group: "foot", before: foot[inFoot - 1] }, "keyboard");
          else if (inFoot === 0) move(entry.id, { group: "top", before: null }, "keyboard");
        } else {
          if (inTop >= 0 && inTop < top.length - 1) move(entry.id, { group: "top", before: top[inTop + 2] ?? null }, "keyboard");
          else if (inTop === top.length - 1 && inTop >= 0) move(entry.id, { group: "foot", before: foot[0] ?? null }, "keyboard");
          else if (inFoot >= 0 && inFoot < foot.length - 1) move(entry.id, { group: "foot", before: foot[inFoot + 2] ?? null }, "keyboard");
        }
      },
      onPointerDown: (event) => {
        if (event.button !== 0 || !nav.current) return;
        event.preventDefault();
        const root = nav.current;
        const box = (event.currentTarget.closest("[data-entry]") as HTMLElement | null) ?? event.currentTarget;
        const origin = root.getBoundingClientRect();
        const rect = box.getBoundingClientRect();
        const startX = event.clientX;
        const startY = event.clientY;
        let gaps: Gap[] | null = null;
        let held: Drag | null = null;

        const onMove = (e: globalThis.PointerEvent) => {
          if (!gaps) {
            if (Math.hypot(e.clientX - startX, e.clientY - startY) < LIFT_PX) return;
            gaps = measure();
          }
          const x = e.clientX - origin.left;
          const y = e.clientY - origin.top;
          let nearest: Gap | null = null;
          let distance = Infinity;
          for (const gap of gaps) {
            const d = Math.hypot(gap.x - x, gap.y - y);
            if (d < distance) [nearest, distance] = [gap, d];
          }
          const target = nearest && !stays(latest.current.menu, entry.id, nearest) ? { group: nearest.group, before: nearest.before } : null;
          held = {
            id: entry.id,
            x,
            y,
            grabX: startX - rect.left,
            grabY: startY - rect.top,
            target,
            line: target && nearest ? { top: nearest.y - 1, left: nearest.left, width: nearest.width } : null,
          };
          setDrag(held);
        };
        const finish = (drop: boolean) => {
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
          window.removeEventListener("pointercancel", onCancel);
          if (drop && held?.target) move(entry.id, held.target, "pointer");
          setDrag(null);
        };
        const onUp = () => finish(true);
        const onCancel = () => finish(false);
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
        window.addEventListener("pointercancel", onCancel);
      },
    };
  };

  /** What a movable entry's outer element takes: its id, and whether it is
   *  the place a dragged entry left. */
  const box = (entry: MenuEntry) => ({
    "data-entry": entry.id,
    "data-arrange": drag?.id === entry.id ? "origin" : undefined,
  });

  const lifted = drag && [...menu.top, ...menu.foot].find((entry) => entry.id === drag.id);
  const overlay: ReactNode = (
    <>
      {arranging && <span id={HINT_ID} className="sr-only">{shellArrangeHint()}</span>}
      <span className="sr-only" role="status">{announcement}</span>
      {drag?.line && <span className="rail-drop" aria-hidden="true" style={drag.line} />}
      {lifted && drag && (
        <span
          className="rail-item rail-lifted"
          aria-hidden="true"
          style={{ top: drag.y - drag.grabY, left: drag.x - drag.grabX }}
        >
          <Icon name={entryIcon(lifted)} size={18} />
          <span className="rail-label">{entryLabel(lifted)}</span>
        </span>
      )}
    </>
  );

  return { arranging, cueing, dragging: drag != null, handle, box, overlay };
}

import { useLayoutEffect, useRef, type RefObject } from "react";
import { motionOff, motionTokens, overlaps, play, translationOf, visibleFrame, zoomOf, type Box } from "../../ui/motionPlay";

/* A list of job rows that changes its answer (a filter switched, a sort, a
 * page) glides into the new one instead of being swapped. Read as the rows
 * go stale, which is the last time they are drawn as the old answer: rows
 * that stay slide from where they stood to where they rest, rows that leave
 * fade out as copies where they stood, and rows that arrive rise a few pixels
 * into place, the first few a beat apart.
 *
 * Places are read against the host, not the window, so a scroll between the
 * two reads (the page clamping to a shorter list) moves nothing. A row still
 * gliding from the answer before starts from where it is drawn, not where it
 * rested. Under reduced motion, or with no Web Animations, it is a cut. Only
 * rows that are on screen before or after move; the rest are cut, unseen. */

const ROW = ".job-row[data-job-id]";
/** How far an arriving row rises, in its own pixels. */
const RISE = 6;
/** The beat between arriving rows, and how many of them wait their turn. */
const STAGGER = 24;
const STAGGERED = 6;

interface Drawn {
  /** Where the row is drawn inside the host, in the host's own pixels. */
  top: number;
  left: number;
  width: number;
  /** How far a running glide draws it from where it rests. */
  moving: number;
  /** A copy to fade where it stood, taken only for a row on screen. */
  copy: HTMLElement | null;
  /** The list that held it, where its copy fades: the list's own container
   *  queries and line metrics shape the cells. */
  list: HTMLElement | null;
}

export interface GlideRead {
  rows: Map<string, Drawn>;
}

function boxOf(element: Element): Box {
  const { left, top, width, height } = element.getBoundingClientRect();
  return { left, top, width, height };
}

/** How far a running animation draws `row` from where it rests, vertically. */
function movingBy(row: HTMLElement): number {
  return translationOf(getComputedStyle(row).transform).y;
}

/** The window's part a scrollport shows: its box cut to the window's. */
function frameOf(scroller: HTMLElement | null): Box {
  return visibleFrame(scroller ?? document.documentElement);
}

/** Reads where every row stands in `host`, and copies the ones on screen. */
export function readRows(host: HTMLElement, scroller: HTMLElement | null): GlideRead {
  const home = boxOf(host);
  const zoom = zoomOf(host);
  const frame = frameOf(scroller);
  const rows = new Map<string, Drawn>();
  for (const row of host.querySelectorAll<HTMLElement>(ROW)) {
    const id = row.dataset.jobId!;
    const box = boxOf(row);
    let copy: HTMLElement | null = null;
    if (overlaps(box, frame)) {
      copy = row.cloneNode(true) as HTMLElement;
      for (const named of [copy, ...copy.querySelectorAll("[id]")]) named.removeAttribute("id");
    }
    rows.set(id, {
      top: (box.top - home.top) / zoom,
      left: (box.left - home.left) / zoom,
      width: row.offsetWidth,
      moving: movingBy(row),
      copy,
      list: row.closest<HTMLElement>(".job-list"),
    });
  }
  return { rows };
}

/** Plays `host`'s rows from `before` to where they are drawn now. */
export function glideRows(host: HTMLElement, before: GlideRead, scroller: HTMLElement | null) {
  if (motionOff()) return;
  const tokens = motionTokens();
  const home = boxOf(host);
  const zoom = zoomOf(host);
  const frame = frameOf(scroller);
  const here = new Set<string>();
  let arriving = 0;
  for (const row of host.querySelectorAll<HTMLElement>(ROW)) {
    const id = row.dataset.jobId!;
    here.add(id);
    const drawn = boxOf(row);
    // A glide from the answer before may still be drawing the row away from
    // its place: where it rests is under that.
    const moving = movingBy(row);
    const box = { ...drawn, top: drawn.top - moving * zoom };
    const was = before.rows.get(id);
    if (was) {
      // Drawn now where it rested at the read, moved by its glide since:
      // the new glide starts there, so its first frame is where the row is.
      const shift = was.top - was.moving + moving - (box.top - home.top) / zoom;
      const seen = overlaps(box, frame) || overlaps({ ...box, top: box.top + shift * zoom }, frame);
      if (Math.abs(shift) > 0.5 && seen) {
        void play(row, { transform: [`translateY(${shift}px)`, "none"] }, { duration: tokens.slow, ease: tokens.travel });
      }
    } else if (overlaps(box, frame)) {
      const turn = Math.min(arriving++, STAGGERED);
      // Hidden from the first frame: a delayed animation draws nothing until
      // it starts, and the row would show in place for that beat.
      row.style.opacity = "0";
      void play(row, { opacity: ["0", "1"], transform: [`translateY(${RISE}px)`, "none"] }, {
        duration: tokens.slow,
        delay: tokens.fast / 2 + turn * STAGGER,
        ease: tokens.travel,
      }).then(() => {
        if (row.style.opacity === "0") row.style.opacity = "";
      });
    }
  }
  for (const [id, was] of before.rows) {
    if (here.has(id) || !was.copy) continue;
    const copy = was.copy;
    copy.setAttribute("aria-hidden", "true");
    copy.inert = true;
    copy.dataset.ghost = "leave";
    delete copy.dataset.jobId;
    // Inside the list that held it, which is also what places it (a query
    // container contains its layout); the host only if that list is gone.
    const layer = was.list?.isConnected && host.contains(was.list) ? was.list : host;
    const origin = layer === host ? { top: 0, left: 0 } : {
      top: (boxOf(layer).top - home.top) / zoom,
      left: (boxOf(layer).left - home.left) / zoom,
    };
    Object.assign(copy.style, {
      position: "absolute",
      left: `${was.left - origin.left}px`,
      top: `${was.top - origin.top}px`,
      width: `${was.width}px`,
      margin: "0",
      pointerEvents: "none",
    });
    layer.append(copy);
    void play(copy, { opacity: ["1", "0"] }, { duration: tokens.fast, ease: tokens.ease }).then(() => copy.remove());
    // In any case soon after, should the fade never end.
    window.setTimeout(() => copy.remove(), tokens.slow * 3);
  }
}

/** Glides the rows in `host` from the answer they showed when `stale` turned
 *  on to the one `list` holds once it turns off. `list` is the answer drawn. */
export function useListGlide(
  host: RefObject<HTMLElement | null>,
  scroller: RefObject<HTMLElement | null>,
  list: unknown,
  stale: boolean,
) {
  const before = useRef<GlideRead | null>(null);
  // The stale rows are not acted on, so what is read here holds until the
  // answer: they are drawn just as they are now when it comes.
  useLayoutEffect(() => {
    if (!stale || before.current || !host.current || motionOff()) return;
    before.current = readRows(host.current, scroller.current);
  }, [stale, host, scroller]);
  useLayoutEffect(() => {
    if (stale) return;
    const read = before.current;
    before.current = null;
    // A failed read draws its failure, not a list to glide into.
    if (!read || list == null || !host.current) return;
    glideRows(host.current, read, scroller.current);
  }, [stale, list, host, scroller]);
}

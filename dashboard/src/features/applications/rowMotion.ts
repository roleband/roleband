import { useLayoutEffect, useState } from "react";
import "../../ui/ButtonTick.css";
import {
  motionOff,
  motionTokens,
  moved,
  offsetBetween,
  play,
  stopPlaying,
  translationOf,
  zoomOf,
  type Box,
  type MotionTokens,
} from "./motionPlay";

/* A ticked step finishes where it stood, and the list closes up under it.
 *
 * The row itself leaves the list at once, as the write paints it; what plays
 * is a copy of it, drawn over its old place in a layer of its own, inert and
 * hidden from assistive technology: its ring fills, its tick comes in, its
 * words quieten, then it fades. The rows under it close up by transform, from
 * where they were drawn to where they now rest, so a second tick pressed
 * while they move takes them on from where they are. A step opened again
 * comes back the same way in reverse: the list opens for it, it fades in, and
 * its ring empties.
 *
 * A folded list that opens (the done steps, a run of changes) is the same
 * moment seen the other way: what is under it moves down to make room, its
 * rows fade in as that ends, and its arrow turns. Folded again, the list
 * plays out as a copy that fades while what was under it rises.
 *
 * The page names the change before it happens (`finish`, `reopen`, `fold`);
 * after the next render `settle` plays it. Nothing waits for the motion, and
 * under reduced motion nothing plays. */

/** A list that can close up, and the layer its leaving rows are drawn in. */
export interface RowScope {
  scope: () => HTMLElement | null;
  layer: () => HTMLElement | null;
  /** Everything that can change place when a row leaves or comes in, or a
   *  list folds (`phase`), in the order drawn. */
  movable: (scope: HTMLElement, phase: RowPhase) => HTMLElement[];
}

/** `unfold` and `fold`: a folded list opens, or closes again. */
export type RowPhase = "finish" | "reopen" | "unfold" | "fold";

/** When each part plays, in milliseconds, from the motion tokens: the rows
 *  that move (`closeDelay`, `close`) and the rows that come in (`fadeDelay`,
 *  `fade`). A finish fills its tick (fast), then its copy fades (fast again);
 *  the rows under it start up once the copy is nearly gone, half way through
 *  its fade, so a row is never read through the one rising into its place. A
 *  reopen's copy in the done list fades at once, and its rows start up the
 *  same half fade later; a list folded away goes the same way. A list that
 *  opens plays that backwards: what is under it moves down at once, and its
 *  rows fade in over the time the copy would take, ending where the fold
 *  would. */
export function rowTiming(phase: RowPhase, tokens: { fast: number; medium: number; slow: number }) {
  const move = Math.max(0, tokens.slow - tokens.fast);
  const leave = Math.max(0, tokens.medium - tokens.fast);
  switch (phase) {
    case "finish":
      return { closeDelay: tokens.medium, close: move, fadeDelay: tokens.medium, fade: move };
    case "unfold":
      return { closeDelay: 0, close: move, fadeDelay: Math.max(0, leave + move - tokens.fast), fade: tokens.fast };
    default:
      return { closeDelay: leave, close: move, fadeDelay: leave, fade: move };
  }
}

/** Each element's offset, in its own pixels, from where it was drawn to
 *  where it rests now. Elements that did not move, or that are new, have
 *  none; `fresh` lists the new ones. */
export function planRows(
  before: ReadonlyMap<HTMLElement, Box>,
  after: ReadonlyMap<HTMLElement, Box>,
  zoom: number,
): { shifts: { element: HTMLElement; x: number; y: number }[]; fresh: HTMLElement[] } {
  const shifts: { element: HTMLElement; x: number; y: number }[] = [];
  const fresh: HTMLElement[] = [];
  for (const [element, end] of after) {
    const start = before.get(element);
    if (!start) {
      fresh.push(element);
      continue;
    }
    if (!moved(start, end)) continue;
    shifts.push({ element, ...offsetBetween(start, end, zoom) });
  }
  return { shifts, fresh };
}

/** Everything after `from` up to the nearest `stop` around it: its later
 *  siblings, its parent's later siblings, and so on. What a change inside
 *  `from` pushes up or down. None when no `stop` holds it. */
export function followers(from: HTMLElement, stop: string): HTMLElement[] {
  const end = from.closest(stop);
  if (!end) return [];
  const found: HTMLElement[] = [];
  for (let at: Element | null = from; at && at !== end; at = at.parentElement) {
    for (let next = at.nextElementSibling; next; next = next.nextElementSibling) {
      if (next instanceof HTMLElement) found.push(next);
    }
  }
  return found;
}

/** Everything around `from` in the role page's column, before it and after
 *  it: what a list folding inside `from` can move. The side column holds
 *  blocks of its own under the Workspace's (Pipeline, CV), and is held in
 *  the window, so a list that grows there pushes what is under it down, or,
 *  with the column held at its foot, what is above it up. Outside the role
 *  page, its Workspace column. */
export function columnAround(from: HTMLElement): HTMLElement[] {
  const end = from.closest(".jd-grid > *") ?? from.closest(".app-ws");
  if (!end) return [];
  const found: HTMLElement[] = [];
  for (let at: Element = from; at !== end && at.parentElement; at = at.parentElement) {
    for (const beside of at.parentElement.children) {
      if (beside !== at && beside instanceof HTMLElement) found.push(beside);
    }
  }
  return found;
}

const boxOf = (element: Element): Box => {
  const rect = element.getBoundingClientRect();
  return { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
};

/** Whether a box lies anywhere in the window. */
const onScreen = (box: Box) => box.top + box.height > 0 && box.top < window.innerHeight;

interface Pending {
  phase: RowPhase;
  before: Map<HTMLElement, Box>;
  arriving: (() => HTMLElement | null) | null;
  /** A fold's arrow, once drawn again. */
  arrow?: () => Element | null;
}

/** A fold under way: what it plays on, its copy, and whether anything of it
 *  still plays. */
interface Folding {
  played: Element[];
  copy: HTMLElement | null;
  /** Where the copy's layer was drawn when the copy was made. */
  layerAt: Box | null;
  playing: boolean;
}

export class RowMotion {
  private pending: Pending | null = null;
  private finishing: { copy: HTMLElement; back: () => HTMLElement | null; gone: boolean }[] = [];
  private folding: Folding | null = null;
  private readonly where: RowScope;

  constructor(where: RowScope) {
    this.where = where;
  }

  /** A folded list opens (`opening`) or closes. `list` is the list drawn
   *  now, which a close takes away; `arrow` finds the toggle's arrow once
   *  drawn again, which turns from where the other one pointed. A press while
   *  the last fold still plays lands at once: what it plays stops where its
   *  styles put it, and nothing new starts. Call before the change. */
  fold(opening: boolean, list: HTMLElement | null, arrow: () => Element | null) {
    const last = this.folding;
    if (last && (last.playing || last.copy?.isConnected)) {
      this.folding = null;
      this.pending = null;
      for (const element of last.played) stopPlaying(element);
      last.copy?.remove();
      return;
    }
    this.folding = null;
    if (!this.read(opening ? "unfold" : "fold", null)) return;
    this.pending!.arrow = arrow;
    const layer = this.where.layer();
    this.folding = {
      played: [],
      copy: !opening && list ? this.ghost(list, "leave") : null,
      layerAt: layer ? boxOf(layer) : null,
      playing: false,
    };
  }

  /** A row is ticked: a copy of `leaving` (the row, or the day it alone
   *  fills) finishes in its place. `back` finds the row listed again, as a
   *  refused write brings it back. Call before the change that takes the row
   *  away. */
  finish(leaving: HTMLElement, back: () => HTMLElement | null) {
    if (!this.read("finish", null)) return;
    const copy = this.ghost(leaving, "finish");
    if (copy) this.finishing.push({ copy, back, gone: false });
  }

  /** A done step opens again: `row`, where it was listed, fades out, and the
   *  row `arriving` finds once drawn comes in. */
  reopen(row: HTMLElement | null, arriving: () => HTMLElement | null) {
    if (!this.read("reopen", arriving)) return;
    if (row) this.ghost(row, "leave");
  }

  /** What can move, less the copies drawn in the layer. */
  private movable(scope: HTMLElement, phase: RowPhase): HTMLElement[] {
    const layer = this.where.layer();
    return this.where.movable(scope, phase).filter((element) => !layer?.contains(element));
  }

  private read(phase: RowPhase, arriving: (() => HTMLElement | null) | null): boolean {
    const scope = this.where.scope();
    if (!scope || motionOff()) return false;
    const before = new Map<HTMLElement, Box>();
    for (const element of this.movable(scope, phase)) before.set(element, boxOf(element));
    this.pending = { phase, before, arriving };
    return true;
  }

  private ghost(source: HTMLElement, kind: "finish" | "leave"): HTMLElement | null {
    const layer = this.where.layer();
    if (!layer) return null;
    const zoom = zoomOf(source);
    const box = boxOf(source);
    const home = boxOf(layer);
    const copy = source.cloneNode(true) as HTMLElement;
    for (const named of [copy, ...copy.querySelectorAll("[id]")]) named.removeAttribute("id");
    copy.setAttribute("aria-hidden", "true");
    copy.inert = true;
    copy.dataset.ghost = kind;
    if (kind === "finish") {
      for (const tick of copy.querySelectorAll<HTMLElement>(".ui-btn-tick")) tick.dataset.tick = "fill";
    }
    // Drawn where the row is drawn now, as wide as it is laid out.
    Object.assign(copy.style, {
      position: "absolute",
      left: `${(box.left - home.left) / zoom}px`,
      top: `${(box.top - home.top) / zoom}px`,
      width: `${source.offsetWidth}px`,
      margin: "0",
      listStyle: "none",
      transform: "none",
      opacity: "",
    });
    layer.append(copy);
    // The copy goes when its own fade ends, and in any case soon after.
    const gone = () => copy.remove();
    copy.addEventListener("animationend", (event) => {
      if (event.target === copy) gone();
    });
    window.setTimeout(gone, motionTokens().slow * 3);
    return copy;
  }

  /** A finished row listed again, its write refused, takes its copy away at
   *  once: the copy would show it ticked over the row itself. The rows under
   *  it are back where they rest, so their closing-up stops too. A row is
   *  only back once it has been seen gone. */
  private dropReturned(scope: HTMLElement) {
    let returned = false;
    this.finishing = this.finishing.filter((one) => {
      if (!one.copy.isConnected) return false;
      if (!one.back()) {
        one.gone = true;
        return true;
      }
      if (!one.gone) return true;
      one.copy.remove();
      returned = true;
      return false;
    });
    if (returned) for (const element of this.movable(scope, "finish")) stopPlaying(element, ["transform"]);
  }

  /** After the render that took the row away or brought it back. */
  settle() {
    const pending = this.pending;
    this.pending = null;
    const scope = this.where.scope();
    if (scope) this.dropReturned(scope);
    if (!pending || !scope || motionOff()) return;
    const tokens = motionTokens();
    const timing = rowTiming(pending.phase, tokens);
    const plays: { element: Element; end: Promise<void> }[] = [];
    this.playRows(pending, scope, timing, tokens, plays);
    // The toggle's arrow is drawn anew pointing the new way, and turns there
    // from the way the old one pointed, with the press.
    const arrow = pending.arrow?.();
    if (arrow instanceof HTMLElement || arrow instanceof SVGElement) {
      const from = pending.phase === "unfold" ? "rotate(-90deg)" : "rotate(90deg)";
      plays.push({ element: arrow, end: play(arrow, { transform: [from, "none"] }, { duration: timing.close, ease: tokens.ease }) });
    }
    const folding = this.folding;
    if (folding && (pending.phase === "unfold" || pending.phase === "fold")) {
      // A column held in the window at its foot moves the layer when the list
      // goes: the copy stays where the list was drawn.
      const layer = this.where.layer();
      if (folding.copy && folding.layerAt && layer) {
        const { x, y } = offsetBetween(folding.layerAt, boxOf(layer), zoomOf(layer));
        folding.copy.style.transform = x || y ? `translate(${x}px, ${y}px)` : "none";
      }
      folding.played = plays.map(({ element }) => element);
      folding.playing = plays.length > 0;
      void Promise.all(plays.map(({ end }) => end)).then(() => {
        folding.playing = false;
      });
    }
  }

  private playRows(
    pending: Pending,
    scope: HTMLElement,
    timing: ReturnType<typeof rowTiming>,
    tokens: MotionTokens,
    plays: { element: Element; end: Promise<void> }[],
  ) {
    const elements = this.movable(scope, pending.phase);
    if (elements.length === 0) return;
    const zoom = zoomOf(scope);
    // Where each rests: where it is drawn, less any closing-up still on its
    // way, so a row met mid-move starts from where the eye has it.
    const after = new Map<HTMLElement, Box>();
    for (const element of elements) {
      const box = boxOf(element);
      const shift = translationOf(getComputedStyle(element).transform);
      after.set(element, { ...box, left: box.left - shift.x * zoom, top: box.top - shift.y * zoom });
    }
    const { shifts, fresh } = planRows(pending.before, after, zoom);
    // A row drawn where it now rests has nothing left to travel: a move
    // still on its way from an earlier change stops, or it would draw the
    // row off its place.
    const travelling = new Set(shifts.filter(({ element }) => onScreen(pending.before.get(element)!) || onScreen(after.get(element)!))
      .map(({ element }) => element));
    for (const element of elements) if (!travelling.has(element)) stopPlaying(element, ["transform"]);
    for (const { element, x, y } of shifts) {
      if (!travelling.has(element)) continue;
      plays.push({ element, end: play(element, { transform: [`translate(${x}px, ${y}px)`, "none"] }, {
        duration: timing.close,
        // Every row waits for the newest copy to all but go, one already on
        // its way too: it holds where it is drawn rather than slide under a
        // copy still readable.
        delay: timing.closeDelay,
        ease: tokens.travel,
      }) });
    }
    const arriving = pending.arriving?.() ?? null;
    for (const element of fresh) {
      if (!onScreen(after.get(element)!)) continue;
      plays.push({ element, end: play(element, { opacity: ["0", "1"] }, { duration: timing.fade, delay: timing.fadeDelay, ease: tokens.ease }) });
    }
    if (arriving) {
      // Once it is in, its words come back and its ring empties.
      const tick = arriving.querySelector<HTMLElement>(".ui-btn-tick");
      arriving.dataset.arriving = "";
      if (tick) {
        tick.dataset.tick = "empty";
        tick.style.setProperty("--ui-tick-delay", `${timing.close}ms`);
      }
      window.setTimeout(() => {
        delete arriving.dataset.arriving;
        if (!tick) return;
        delete tick.dataset.tick;
        tick.style.removeProperty("--ui-tick-delay");
      }, tokens.slow + tokens.fast);
    }
  }
}

/** A count that went up rises into its place, after the tick that raised
 *  it; one that went down drops into it. */
export function playCount(element: HTMLElement, rising: boolean) {
  if (motionOff()) return;
  const tokens = motionTokens();
  const rise = rising ? 0.6 : -0.6;
  void play(element, { transform: [`translate(0px, ${rise}em)`, "none"], opacity: ["0", "1"] }, {
    duration: Math.max(0, tokens.slow - tokens.fast),
    delay: rising ? tokens.fast : 0,
    ease: tokens.travel,
  });
}

/** One RowMotion for a list, settled after every render. */
export function useRowMotion(where: RowScope): RowMotion {
  const [motion] = useState(() => new RowMotion(where));
  useLayoutEffect(() => {
    motion.settle();
  });
  return motion;
}

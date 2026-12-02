import { animate } from "motion/mini";
import { prefersReducedMotion } from "../../hooks/reducedMotion";

/* The Pipeline's motion: things measured by hand, played by motion's
 * `animate`, which runs each one as a Web Animation.
 *
 * The measuring is ours because the page can be magnified with CSS `zoom`:
 * `getBoundingClientRect` answers in screen pixels while a `translate` is
 * drawn in the element's own, zoomed, pixels, and motion's layout animation
 * does not convert between them. So every offset is divided by the element's
 * zoom, read as its drawn width over its layout width, which holds in every
 * engine whatever it reports.
 *
 * Only transform, opacity and box-shadow are animated. motion writes an
 * animation's last frame into the element's inline style when it finishes;
 * that is taken off again at once, so a stylesheet rule (a dimmed card, a
 * dragged card's transform) is never held under an inline copy. Under reduced
 * motion nothing plays: every change is a cut. */

export type Bezier = readonly [number, number, number, number];

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface MotionTokens {
  /** Durations in milliseconds: `--app-duration-fast`, `-medium`, `-slow`. */
  fast: number;
  medium: number;
  slow: number;
  /** `--app-ease`, the curve of things that answer the pointer. */
  ease: Bezier;
  /** `--app-ease-travel`, the curve of things that go somewhere. */
  travel: Bezier;
}

const FALLBACK: MotionTokens = {
  fast: 120,
  medium: 180,
  slow: 260,
  ease: [0.22, 0.8, 0.24, 1],
  travel: [0.22, 1, 0.36, 1],
};

/** A CSS time ("120ms", "0.12s") in milliseconds; `fallback` for anything else. */
export function parseDuration(value: string, fallback: number): number {
  const match = /^\s*(-?[\d.]+)(ms|s)\s*$/.exec(value);
  if (!match) return fallback;
  const amount = Number(match[1]) * (match[2] === "s" ? 1000 : 1);
  return Number.isFinite(amount) && amount >= 0 ? amount : fallback;
}

/** A `cubic-bezier(...)` as its four numbers; `fallback` for anything else,
 *  an empty place or an x outside 0 to 1 among it, as CSS refuses those. */
export function parseBezier(value: string, fallback: Bezier): Bezier {
  const match = /^\s*cubic-bezier\(([^)]*)\)\s*$/.exec(value);
  const words = match?.[1].split(",").map((word) => word.trim());
  if (words?.length !== 4 || words.some((word) => word === "")) return fallback;
  const [x1, y1, x2, y2] = words.map(Number);
  const fine = [x1, y1, x2, y2].every(Number.isFinite) && [x1, x2].every((x) => x >= 0 && x <= 1);
  return fine ? [x1, y1, x2, y2] : fallback;
}

/** How far along its way a `cubic-bezier` ease has taken a thing at
 *  `progress`, the share of its time gone, both from 0 to 1. */
export function easeAt([x1, y1, x2, y2]: Bezier, progress: number): number {
  if (progress <= 0) return 0;
  if (progress >= 1) return 1;
  const along = (first: number, second: number, t: number) => 3 * first * (1 - t) ** 2 * t + 3 * second * (1 - t) * t ** 2 + t ** 3;
  // The curve's x only grows with t, so halving finds the t at this time.
  let low = 0;
  let high = 1;
  for (let step = 0; step < 32; step++) {
    const t = (low + high) / 2;
    if (along(x1, x2, t) < progress) low = t;
    else high = t;
  }
  return along(y1, y2, (low + high) / 2);
}

/** The motion tokens as the stylesheet defines them, so a script's timing
 *  is the stylesheet's. */
export function motionTokens(): MotionTokens {
  if (typeof document === "undefined") return FALLBACK;
  const style = getComputedStyle(document.documentElement);
  const read = (name: string) => style.getPropertyValue(name);
  return {
    fast: parseDuration(read("--app-duration-fast"), FALLBACK.fast),
    medium: parseDuration(read("--app-duration-medium"), FALLBACK.medium),
    slow: parseDuration(read("--app-duration-slow"), FALLBACK.slow),
    ease: parseBezier(read("--app-ease"), FALLBACK.ease),
    travel: parseBezier(read("--app-ease-travel"), FALLBACK.travel),
  };
}

/** Screen pixels per CSS pixel of `element`: its drawn width over its layout
 *  width. 1 without CSS zoom, and wherever the element has no width. */
export function zoomOf(element: HTMLElement): number {
  const width = element.offsetWidth;
  if (!width) return 1;
  const ratio = element.getBoundingClientRect().width / width;
  return Number.isFinite(ratio) && ratio > 0 ? ratio : 1;
}

/** The translate, in the element's own pixels, that draws a box now at
 *  `last` where it stood at `first` (both screen boxes). */
export function offsetBetween(first: Box, last: Box, zoom: number): { x: number; y: number } {
  return { x: (first.left - last.left) / zoom, y: (first.top - last.top) / zoom };
}

/** The translation a computed `transform` applies, in the element's pixels.
 *  What moves here is only ever translated, never scaled. */
export function translationOf(transform: string): { x: number; y: number } {
  if (!transform || transform === "none") return { x: 0, y: 0 };
  const values = /matrix(3d)?\(([^)]*)\)/.exec(transform)?.[2].split(",").map(Number);
  if (!values) return { x: 0, y: 0 };
  return values.length === 16 ? { x: values[12], y: values[13] } : { x: values[4] ?? 0, y: values[5] ?? 0 };
}

/** Whether two screen boxes stand apart by more than half a pixel. */
export function moved(first: Box, last: Box): boolean {
  return Math.abs(first.left - last.left) > 0.5 || Math.abs(first.top - last.top) > 0.5;
}

/** Whether `box` lies wholly inside `frame`. */
export function within(box: Box, frame: Box): boolean {
  return box.left >= frame.left - 0.5
    && box.top >= frame.top - 0.5
    && box.left + box.width <= frame.left + frame.width + 0.5
    && box.top + box.height <= frame.top + frame.height + 0.5;
}

/** Whether any part of `box` lies inside `frame`. */
export function overlaps(box: Box, frame: Box): boolean {
  return box.left < frame.left + frame.width - 0.5
    && box.left + box.width > frame.left + 0.5
    && box.top < frame.top + frame.height - 0.5
    && box.top + box.height > frame.top + 0.5;
}

/** The part of the window `element` shows: its box cut to the window's. */
export function visibleFrame(element: Element): Box {
  const box = element.getBoundingClientRect();
  const left = Math.max(box.left, 0);
  const top = Math.max(box.top, 0);
  const right = Math.min(box.right, window.innerWidth);
  const bottom = Math.min(box.bottom, window.innerHeight);
  return { left, top, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
}

/** Whether the person asked for every change to be a cut, or the browser
 *  cannot animate (jsdom). */
export function motionOff(): boolean {
  return prefersReducedMotion() || typeof Element === "undefined" || typeof Element.prototype.animate !== "function";
}

type Property = "transform" | "opacity" | "boxShadow";
export type Frames = Partial<Record<Property, string[]>>;

interface Playing {
  cancel: () => void;
}

const playing = new WeakMap<Element, Map<Property, Playing>>();

/** Stops what plays on `element`, leaving it where its styles put it. */
export function stopPlaying(element: Element, only?: Property[]) {
  const running = playing.get(element);
  if (!running) return;
  for (const [property, one] of running) {
    if (only && !only.includes(property)) continue;
    one.cancel();
    running.delete(property);
  }
}

/** Plays `frames` on `element`; resolves when it ends or is stopped. Times
 *  in milliseconds. Each property plays as its own animation and replaces
 *  what already plays it, so stopping one (a card's shift) leaves another
 *  (its lift's shadow) running. */
export function play(
  element: HTMLElement | SVGElement,
  frames: Frames,
  { duration, delay = 0, ease }: { duration: number; delay?: number; ease: Bezier },
): Promise<void> {
  if (motionOff()) return Promise.resolve();
  const properties = Object.keys(frames) as Property[];
  stopPlaying(element, properties);
  const running = playing.get(element) ?? new Map<Property, Playing>();
  playing.set(element, running);
  const ends = properties.map((property) => {
    const controls = animate(element, { [property]: frames[property]! }, {
      duration: duration / 1000,
      delay: delay / 1000,
      ease: [...ease],
    });
    let ended!: () => void;
    const end = new Promise<void>((resolve) => {
      ended = resolve;
    });
    const handle: Playing = {
      cancel: () => {
        controls.cancel();
        ended();
      },
    };
    running.set(property, handle);
    void controls.then(() => {
      // The last frame motion wrote inline comes off, unless something newer
      // plays the property now.
      if (running.get(property) === handle) {
        running.delete(property);
        element.style[property] = "";
      }
      ended();
    });
    return end;
  });
  return Promise.all(ends).then(() => undefined);
}

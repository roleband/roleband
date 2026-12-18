import { useLayoutEffect, useState, type RefObject } from "react";
import {
  easeAt,
  motionOff,
  motionTokens,
  moved,
  offsetBetween,
  overlaps,
  play,
  stopPlaying,
  translationOf,
  visibleFrame,
  within,
  zoomOf,
  type Bezier,
  type Box,
} from "../../ui/motionPlay";

/* A card that changes place on the Board is seen going there: a dropped card
 * glides from where it was let go into the place its column gives it, a card
 * moved by its menu rises and crosses, and the cards around both places make
 * room or close up. A card let go where nothing changes glides home.
 *
 * The Board names the card before the change that moves it (`hold`), while
 * the cards still stand where the person sees them. After every render that
 * follows, the cards whose resting place changed are drawn back where they
 * were and travel to it. A place out of view is not flown to: the card fades
 * in there instead, so the board never streaks a card across the screen.
 *
 * Places are compared as places on the board, not on the screen, so a board
 * scrolled meanwhile moves nothing. */

const TILE = ".app-tile[data-job-id]";

/** How long after a move settles the board still watches its cards: the read
 *  that follows a landed write can put a card in a different place. */
const SETTLE_MS = 1200;

export type TravelKind = "travel" | "appear" | "shift";

export interface TravelPlan {
  key: string;
  kind: TravelKind;
  /** From where it is drawn now to its resting place, both screen boxes. */
  from: Box;
  to: Box;
}

/** What moves, and how, between two readings of the board's cards. `from`
 *  holds where each card is drawn before, `to` where each rests after;
 *  `moving` is the card the person moved. A card that leaves the board, or
 *  comes onto it, has no journey: it is not planned. The moved card travels
 *  when both ends lie inside `frame`, the part of the board the person sees,
 *  or, `carried` in the person's hand, when both ends show at least in part;
 *  else it fades in at its place. */
export function planTravel({ from, to, moving, frame, carried = false }: {
  from: ReadonlyMap<string, Box>;
  to: ReadonlyMap<string, Box>;
  moving: string | null;
  frame: Box | null;
  carried?: boolean;
}): TravelPlan[] {
  const plans: TravelPlan[] = [];
  for (const [key, end] of to) {
    const start = from.get(key);
    if (!start || !moved(start, end)) continue;
    if (key !== moving) {
      plans.push({ key, kind: "shift", from: start, to: end });
      continue;
    }
    // A card the person holds goes on from their hand to any place they can
    // see part of; the board's frame cuts what lies past its edge. A card
    // moved from its menu flies only between places wholly in view.
    const shown = carried ? overlaps : within;
    const seen = frame != null && shown(start, frame) && shown(end, frame);
    plans.push({ key, kind: seen ? "travel" : "appear", from: start, to: end });
  }
  return plans;
}

/** Which journey a card is on, so one that ends never clears a newer one. */
const journeys = new WeakMap<HTMLElement, number>();
let journey = 0;

const toBox = (rect: DOMRect): Box => ({ left: rect.left, top: rect.top, width: rect.width, height: rect.height });

interface Reading {
  /** Where each card is drawn, transforms and all. */
  drawn: Map<string, Box>;
  /** Where each card rests: drawn, less its transform. */
  rest: Map<string, Box>;
  elements: Map<string, HTMLElement>;
  scroll: { left: number; top: number };
  zoom: number;
}

function read(scroller: HTMLElement): Reading {
  const drawn = new Map<string, Box>();
  const rest = new Map<string, Box>();
  const elements = new Map<string, HTMLElement>();
  let zoom = 1;
  scroller.querySelectorAll<HTMLElement>(TILE).forEach((tile, at) => {
    const key = tile.dataset.jobId!;
    if (at === 0) zoom = zoomOf(tile);
    const box = toBox(tile.getBoundingClientRect());
    const shift = translationOf(getComputedStyle(tile).transform);
    drawn.set(key, box);
    rest.set(key, { ...box, left: box.left - shift.x * zoom, top: box.top - shift.y * zoom });
    elements.set(key, tile);
  });
  return { drawn, rest, elements, scroll: { left: scroller.scrollLeft, top: scroller.scrollTop }, zoom };
}

/** Moves every box as the board's scroll moved, from `then` to `now`, so
 *  boxes read at different scrolls compare as places on the board. */
function scrolled(boxes: ReadonlyMap<string, Box>, then: Reading["scroll"], now: Reading["scroll"], zoom: number) {
  const dx = (then.left - now.left) * zoom;
  const dy = (then.top - now.top) * zoom;
  if (!dx && !dy) return boxes;
  return new Map([...boxes].map(([key, box]) => [key, { ...box, left: box.left + dx, top: box.top + dy }]));
}

interface Watch {
  moving: string;
  /** The card was carried by the pointer, so it starts lifted. */
  carried: boolean;
  /** Where the cards were drawn when the move was named, until a render
   *  has used them. */
  from: Map<string, Box> | null;
  rest: Map<string, Box>;
  scroll: Reading["scroll"];
  /** Watched until then; Infinity while the move is still on its way. */
  until: number;
  /** The board shows nothing until the move lands: a move asked about in a
   *  form travels once the form has its answer, not under the form. */
  deferred: boolean;
}

function travelFrames(plan: TravelPlan, zoom: number, carried: boolean, lift: string) {
  const { x, y } = offsetBetween(plan.from, plan.to, zoom);
  const start = `translate(${x}px, ${y}px)`;
  if (plan.kind === "shift") return { transform: [start, "none"] };
  // A carried card comes down from the lift it had in the hand; a card sent
  // by its menu rises off the board as it leaves and settles as it lands.
  return {
    transform: [start, "none"],
    boxShadow: carried ? [lift, "none"] : ["none", lift, "none"],
  };
}

/** The Board's travel: `hold` names the card a change is about to move;
 *  `settle` runs after every render. */
export class BoardTravel {
  private watch: Watch | null = null;
  private scroller: RefObject<HTMLElement | null>;
  /** Each card on its way: the tile drawn, and the screen offset it set off
   *  from, so a card drawn anew mid-way (a refused move puts it back in its
   *  old column) starts back from where the eye has it. */
  private flights = new Map<string, { tile: HTMLElement; x: number; y: number; start: number; duration: number; ease: Bezier }>();

  constructor(scroller: RefObject<HTMLElement | null>) {
    this.scroller = scroller;
  }

  /** Reads the board before a change that moves `jobId`. Returns the call
   *  that says the change has settled; with `defer`, nothing is shown before
   *  that call. */
  hold(jobId: number, { carried = false, defer = false }: { carried?: boolean; defer?: boolean } = {}): () => void {
    const scroller = this.scroller.current;
    if (!scroller || motionOff()) return () => {};
    const settled = (watch: Watch) => () => {
      if (this.watch !== watch) return;
      watch.until = performance.now() + SETTLE_MS;
      watch.deferred = false;
    };
    // A drop is let go and then moved, in one event: the card keeps the
    // place and the lift it was let go with.
    const named = this.watch;
    if (named?.from && named.moving === String(jobId)) {
      named.until = Infinity;
      return settled(named);
    }
    const now = read(scroller);
    const watch: Watch = {
      moving: String(jobId),
      carried,
      from: now.drawn,
      rest: now.rest,
      scroll: now.scroll,
      until: Infinity,
      deferred: defer,
    };
    this.watch = watch;
    return settled(watch);
  }

  /** A card taken in hand stops travelling where it is. */
  stop(jobId: number) {
    const tile = this.scroller.current?.querySelector<HTMLElement>(`.app-tile[data-job-id="${jobId}"]`);
    if (!tile) return;
    stopPlaying(tile);
    journeys.delete(tile);
    this.flights.delete(String(jobId));
    delete tile.dataset.travelling;
  }

  /** The offset `key` still has to travel, when it is drawn by a new tile
   *  while its journey runs: the old tile's transform went with it. */
  private stillToGo(key: string, tile: HTMLElement): { x: number; y: number } {
    const flight = this.flights.get(key);
    if (!flight || flight.tile === tile) return { x: 0, y: 0 };
    const left = 1 - easeAt(flight.ease, (performance.now() - flight.start) / flight.duration);
    if (left <= 0) this.flights.delete(key);
    return { x: flight.x * left, y: flight.y * left };
  }

  /** The part of the board the person sees: the board's box in the window,
   *  below the column heads that stand over the cards. */
  private frame(scroller: HTMLElement): Box {
    const frame = visibleFrame(scroller);
    const head = scroller.querySelector(".app-column-head")?.getBoundingClientRect();
    const under = head ? Math.max(0, head.bottom - frame.top) : 0;
    return { ...frame, top: frame.top + under, height: Math.max(0, frame.height - under) };
  }

  settle() {
    const watch = this.watch;
    const scroller = this.scroller.current;
    if (!watch || !scroller || watch.deferred) return;
    if (performance.now() > watch.until || motionOff()) {
      this.watch = null;
      return;
    }
    const now = read(scroller);
    const was = scrolled(watch.rest, watch.scroll, now.scroll, now.zoom);
    // Each card starts where it was drawn before this change: where the
    // person let it go, or, for a card whose place changed since (a refused
    // move's way back, a read that reorders a column), its last place plus
    // however far along a journey it still is.
    const from = new Map<string, Box>();
    for (const [key, end] of now.rest) {
      const named = watch.from?.get(key);
      const before = was.get(key);
      if (named) from.set(key, scrolled(new Map([[key, named]]), watch.scroll, now.scroll, now.zoom).get(key)!);
      else if (before && moved(before, end)) {
        const drawn = now.drawn.get(key)!;
        const ahead = this.stillToGo(key, now.elements.get(key)!);
        from.set(key, {
          ...before,
          left: before.left + drawn.left - end.left + ahead.x,
          top: before.top + drawn.top - end.top + ahead.y,
        });
      }
    }
    watch.from = null;
    watch.rest = now.rest;
    watch.scroll = now.scroll;
    const plans = planTravel({ from, to: now.rest, moving: watch.moving, frame: this.frame(scroller), carried: watch.carried });
    if (plans.length === 0) return;

    const tokens = motionTokens();
    const lift = getComputedStyle(scroller).getPropertyValue("--app-shadow-pop").trim() || "none";
    for (const plan of plans) {
      const tile = now.elements.get(plan.key)!;
      if (plan.kind === "appear") {
        stopPlaying(tile);
        this.flights.delete(plan.key);
        void play(tile, { opacity: ["0", "1"] }, { duration: tokens.medium, ease: tokens.ease });
        continue;
      }
      const mine = ++journey;
      journeys.set(tile, mine);
      this.flights.set(plan.key, {
        tile,
        x: plan.from.left - plan.to.left,
        y: plan.from.top - plan.to.top,
        start: performance.now(),
        duration: tokens.slow,
        ease: tokens.travel,
      });
      tile.dataset.travelling = plan.kind;
      void play(tile, travelFrames(plan, now.zoom, watch.carried, lift), { duration: tokens.slow, ease: tokens.travel })
        .then(() => {
          if (journeys.get(tile) !== mine) return;
          journeys.delete(tile);
          if (this.flights.get(plan.key)?.tile === tile) this.flights.delete(plan.key);
          delete tile.dataset.travelling;
        });
    }
  }
}

/** One BoardTravel for the Board, settled after every render. */
export function useBoardTravel(scroller: RefObject<HTMLElement | null>): BoardTravel {
  const [travel] = useState(() => new BoardTravel(scroller));
  // Every render, on purpose: the render that moves a card is the one to
  // answer, and its order among the others is not known.
  useLayoutEffect(() => {
    travel.settle();
  });
  return travel;
}

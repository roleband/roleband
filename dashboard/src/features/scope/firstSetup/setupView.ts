import type { FirstSetupState } from "../../../api";
import type { StepId, WalkView } from "../walk/walkSteps";

/* Where first setup stands while the person talks to their assistant,
   decided from `GET /api/setup/state` and the clock, so the doors and the
   assistant screen can be tested without drawing them.

   The seven answers move the mark along the line between the screen's two
   steps, one seventh each, the pay floor and the companies included, up to
   `READY_AT`: the line's end is step 2, the first scan, which the Board shows
   once the person says yes in the chat. The five the funnel draws fill its
   levels; every answer thins the field of companies a little. */

/** How long after an assistant's last call it still counts as at work. The
 *  model thinking and the person typing make no calls, hence so long. */
export const LIVE_WINDOW_MS = 10 * 60_000;
/** Where the mark rests with all seven answers saved, short of step 2. */
export const READY_AT = 0.95;
/** The dots in the field: two rows more than Top picks' field, so the field
 *  stands as tall as the radar card beside it. */
export const FIELD_DOTS = 220;
/** The share of the field gone dim once every answer is saved. */
export const THINNED_AT_READY = 0.6;

export type Answer = FirstSetupState["answers"][number];

/** The seven answers in the order the radar narrows. The engine sends the
 *  same list; this one is what the screen counts in. */
export const ANSWERS = ["track", "level", "places", "discipline", "world", "pay_floor", "companies"] as const;

/** The funnel's levels, the walk's own steps, and the answer that fills each. */
export const FUNNEL: readonly { step: StepId; answer: Answer }[] = [
  { step: "accountable", answer: "track" },
  { step: "level", answer: "level" },
  { step: "where", answer: "places" },
  { step: "roles", answer: "discipline" },
  { step: "subjects", answer: "world" },
];

/** The walk's setup steps, and the answers that leave each one answered. The
 *  Summary is answered once the five it sums up are; the companies step by
 *  the companies answer. */
const WALK: readonly { view: WalkView; needs: readonly Answer[] }[] = [
  { view: "accountable", needs: ["track"] },
  { view: "level", needs: ["level"] },
  { view: "where", needs: ["places"] },
  { view: "roles", needs: ["discipline"] },
  { view: "subjects", needs: ["world"] },
  { view: "summary", needs: ["track", "level", "places", "discipline", "world", "pay_floor"] },
  { view: "companies", needs: ["companies"] },
];

export type AssistantView =
  /** Nothing saved and no assistant at setup: the sentence to say. */
  | { state: "first" }
  /** An assistant called first setup and has saved nothing yet. */
  | { state: "starting"; at: number }
  /** The assistant asks and saves. */
  | { state: "knowing"; at: number }
  /** All seven saved: the person says yes in the chat. */
  | { state: "ready"; at: number }
  /** Answers are saved and no assistant has called for a while. */
  | { state: "quiet"; at: number }
  /** The Board has its filters: setup is over, by either way. */
  | { state: "finished" };

function within(at: string | null | undefined, now: number): boolean {
  if (!at) return false;
  const when = Date.parse(at);
  return Number.isFinite(when) && now - when <= LIVE_WINDOW_MS;
}

/** The answers saved, in the screen's order, whatever order the engine sent. */
export function savedAnswers(state: FirstSetupState): Answer[] {
  return ANSWERS.filter((answer) => state.saved.includes(answer));
}

/** The share of the line the saved answers put the mark at. */
export function linePosition(saved: number): number {
  return (READY_AT * Math.min(Math.max(saved, 0), ANSWERS.length)) / ANSWERS.length;
}

/** What the assistant screen shows. `previous` is the mark's share on the
 *  last answer: the mark never moves back while setup stays under way. */
export function assistantView({ state, now, previous = 0 }: {
  state: FirstSetupState;
  now: number;
  previous?: number;
}): AssistantView {
  if (state.state === "finished") return { state: "finished" };
  const saved = savedAnswers(state).length;
  const live = within(state.last_call?.at, now);
  if (saved === 0) return live ? { state: "starting", at: 0 } : { state: "first" };
  const at = Math.max(previous, linePosition(saved));
  if (!live) return { state: "quiet", at };
  if (saved === ANSWERS.length) return { state: "ready", at };
  return { state: "knowing", at };
}

/** Whether the footnote (the time, the plan, where the words go) shows: only
 *  before the conversation is under way, as Top picks hides its own once its
 *  assistant is at work. */
export function showsFootnote(view: AssistantView): boolean {
  return view.state === "first" || view.state === "starting" || view.state === "finished";
}

/** How many of the field's `dots` are dimmed by `saved` answers. */
export function thinnedDots(saved: number, dots: number): number {
  const share = Math.min(Math.max(saved, 0), ANSWERS.length) / ANSWERS.length;
  return Math.round(dots * THINNED_AT_READY * share);
}

/** The order the field's dots go dim in: spread over the whole field, never
 *  a block, and the same on every draw so a dot once dim stays dim. */
export function thinningOrder(dots: number): number[] {
  // A stride coprime with the count visits every dot once, scattered.
  let stride = Math.max(1, Math.round(dots * 0.382));
  while (gcd(stride, dots) !== 1) stride += 1;
  return Array.from({ length: dots }, (_, i) => (i * stride + 7) % dots);
}

function gcd(a: number, b: number): number {
  return b === 0 ? a : gcd(b, a % b);
}

const COLUMNS = 20;
/** The rows the light goes along, one per answer, so his way is no straight line. */
const LIGHT_ROWS = [7, 5, 8, 6, 4, 7, 5, 6] as const;

/** The dot the light on the field holds his lantern at. Each saved answer
 *  takes some dots away, and he goes on to one that is left, nearer the
 *  radar. */
export function lightDot(saved: number): number {
  const answers = Math.min(Math.max(saved, 0), ANSWERS.length);
  const out = new Set(thinningOrder(FIELD_DOTS).slice(0, thinnedDots(answers, FIELD_DOTS)));
  const [column, row] = [3 + 2 * answers, LIGHT_ROWS[answers]];
  const away = (dot: number) => Math.hypot((dot % COLUMNS) - column, Math.floor(dot / COLUMNS) - row);
  return Array.from({ length: FIELD_DOTS }, (_, dot) => dot)
    .filter((dot) => !out.has(dot))
    .reduce((best, dot) => (away(dot) < away(best) ? dot : best));
}

/** The walk step to open by hand: the first the saved answers leave open, or
 *  the first step when nothing is saved. */
export function firstOpenStep(saved: readonly Answer[]): WalkView {
  return WALK.find((step) => !step.needs.every((answer) => saved.includes(answer)))?.view ?? "companies";
}

/** How many walk steps are left from the one it opens on. */
export function stepsLeft(saved: readonly Answer[]): number {
  const open = firstOpenStep(saved);
  return WALK.length - WALK.findIndex((step) => step.view === open);
}

export type DoorsView = {
  assistant:
    /** Its time: nothing saved, an assistant found. */
    | { fact: "time" }
    /** Nothing saved and no assistant found here; it stays open, since the
     *  search can miss one. */
    | { fact: "needs" }
    /** Answers saved: where it stands, and in which assistant when known. */
    | { fact: "saved"; saved: number; host: string | null };
  hand:
    | { fact: "time" }
    /** Carries on from the assistant's answers. */
    | { fact: "left"; saved: number; left: number };
};

/** What the two doors say. */
export function doorsView(state: FirstSetupState | null): DoorsView {
  const saved = state ? savedAnswers(state) : [];
  if (saved.length === 0) {
    const found = state === null || state.assistants_found.length > 0;
    return { assistant: found ? { fact: "time" } : { fact: "needs" }, hand: { fact: "time" } };
  }
  return {
    assistant: { fact: "saved", saved: saved.length, host: state?.last_call?.host ?? null },
    hand: { fact: "left", saved: saved.length, left: stepsLeft(saved) },
  };
}

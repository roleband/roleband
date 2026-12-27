import type { AgentAccessState, PicksState } from "../../api";

/* Where Top picks' onboarding stands while setup goes on in the person's
   assistant, decided from what the engine says and nothing else, so the screen
   can be tested without drawing it.

   The line between the two steps is a share from 0 to 1. The answers the
   conversation saves (every stage before `trial`) fill the first
   `ANSWERS_END`; reading the roles open today fills the rest up to
   `READING_END`. The stages after the trial hold the mark there: the last of
   them turns the checks on, and the list takes the screen's place at that
   moment, so the end of the line is never drawn. */

/** How long after an assistant's last call it still counts as at work. The
 *  model thinking and the person typing make no calls, hence so long. */
const LIVE_WINDOW_MS = 10 * 60_000;
/** The share of the line the saved answers fill. */
export const ANSWERS_END = 0.75;
/** Where the mark rests once the roles are read, short of step 2. */
export const READING_END = 0.95;

type Setup = PicksState["setup"];
type Reading = PicksState["reading"];
type App = AgentAccessState["apps"][number];

export type SetupView =
  /** Nothing is saved and no assistant is at setup: the first screen. */
  | { state: "first" }
  /** An assistant called Top picks and has saved nothing yet. */
  | { state: "starting"; at: number }
  /** The assistant asks and saves. */
  | { state: "knowing"; at: number }
  /** The assistant reads the roles a run was handed. */
  | { state: "reading"; at: number; read: number; total: number; picks: number }
  /** Setup is unfinished and no assistant has called for a while. */
  | { state: "quiet"; at: number };

function within(at: string | null | undefined, now: number): boolean {
  if (!at) return false;
  const when = Date.parse(at);
  return Number.isFinite(when) && now - when <= LIVE_WINDOW_MS;
}

/** The share of the line the engine's stages put the mark at. */
export function linePosition(setup: Setup, reading: Reading): number {
  const stages = setup.steps.filter((step) => step.id !== "connect" && step.id !== "done");
  const trial = stages.findIndex((step) => step.id === "trial");
  const answers = trial < 0 ? stages : stages.slice(0, trial);
  const next = stages.findIndex((step) => step.id === setup.next_step);
  // A stage that waits for roles is behind the mark once setup has gone past it.
  const passed = (index: number) => next < 0 || index < next;
  const behind = answers.filter((step, i) => step.done || (setup.deferred.includes(step.id) && passed(i))).length;
  let at = answers.length ? (ANSWERS_END * behind) / answers.length : ANSWERS_END;
  if (trial >= 0 && (stages[trial].done || passed(trial))) at = READING_END;
  if (reading && reading.total > 0) {
    at = Math.max(at, ANSWERS_END + ((READING_END - ANSWERS_END) * Math.min(reading.read, reading.total)) / reading.total);
  }
  return at;
}

/** What the onboarding shows. `apps` is null until access is first read,
 *  and counts as at work until then. `previous` is the mark's share on the
 *  last answer: the mark never moves back while setup stays begun. */
export function setupView({ setup, apps, reading, now, previous = 0 }: {
  setup: Setup;
  apps: readonly App[] | null;
  reading: Reading;
  now: number;
  previous?: number;
}): SetupView {
  if (!setup.started) {
    // Only a Top picks call starts setup: an assistant at other work does not.
    return within(setup.last_call_at, now) ? { state: "starting", at: 0 } : { state: "first" };
  }
  const at = Math.max(previous, linePosition(setup, reading));
  if (apps && !apps.some((app) => within(app.last_call_at, now))) return { state: "quiet", at };
  if (reading && reading.total > 0) return { state: "reading", at, read: Math.min(reading.read, reading.total), total: reading.total, picks: reading.picks };
  return { state: "knowing", at };
}

/** The app that called most recently: the one holding the conversation. */
export function latestCaller(apps: readonly App[]): App["app"] | null {
  let latest: App | null = null;
  for (const app of apps) {
    if (app.last_call_at && (!latest?.last_call_at || app.last_call_at > latest.last_call_at)) latest = app;
  }
  return latest?.app ?? null;
}

/* Top picks: what the rail and the screen read of the mode, the screen's way
   to resume the checks, and what the Settings card changes. One domain of the
   typed client; the two calls the shell makes live in `startup.ts`. The list
   is `/api/jobs?top_picks=true`, and the picks the person hid
   are that list with `dismissed_only`. */

import type { Schemas } from "./schemas";
import { deleteJSON, getJSON, patchJSON, putJSON } from "./transport";

/** `GET /api/picks/state`: the mode, the last check, and whether a pick
 *  arrived since the person last opened Top picks (`unseen_pick`). */
export type PicksState = Schemas["PicksStateResponse"];

/** `GET /api/picks/passed`: what the assistant read this week and did not
 *  pick, and what the hard rules ruled out before any reading. */
export type PassedOver = Schemas["PassedOverResponse"];
/** Why a role was passed. */
export type PassCode = PassedOver["passes"][number]["code"];
/** `DELETE /api/picks/setup`: how much was deleted. */
export type PicksSetupRemoved = Schemas["PicksRemovedResponse"];

/** `GET /api/picks/scope`: where top picks looks, and the kinds of role and
 *  places a change can name. */
export type PicksScopeRead = Schemas["PicksScopeResponse"];
export type PicksScopeView = Schemas["ScopeView"];
export type PicksScopeFilters = Schemas["ScopeFilters"];
/** `PATCH /api/picks/scope`: a change as values added and removed. */
export type PicksScopeInput = Schemas["ScopeChangeInput"];
/** The values a change adds and removes, without its revision and dry run. */
export type PicksScopeChange = Omit<PicksScopeInput, "if_revision" | "dry_run">;
/** What a change answers: the scope after it, the counts before it, and the
 *  change that undoes a save. */
export type PicksScopeResult = Schemas["ScopeChange"];

export const picksApi = {
  /** Pause or resume the checks. */
  setPicksMode: (state: "on" | "off") => putJSON<PicksState>("/api/picks/mode", { state }),
  picksPassed: (signal?: AbortSignal) => getJSON<PassedOver>("/api/picks/passed", signal),
  /** The most roles read in a day, from 1 to the state's `daily_limit_max`. */
  setPicksDailyLimit: (daily_limit: number) => putJSON<PicksState>("/api/picks/mode", { daily_limit }),
  /** Delete the CV, what was read from it, the brief and the reasons on past
   *  picks; the mode goes back to never set up. What the person told their
   *  assistant goes too only when `withTold` asks for it. */
  removePicksSetup: (withTold: boolean) =>
    deleteJSON<PicksSetupRemoved>(withTold ? "/api/picks/setup?with_told=true" : "/api/picks/setup"),
  picksScope: (signal?: AbortSignal) => getJSON<PicksScopeRead>("/api/picks/scope", signal),
  /** A dry run answers the counts and saves nothing. */
  changePicksScope: (change: PicksScopeInput) => patchJSON<PicksScopeResult>("/api/picks/scope", change),
};

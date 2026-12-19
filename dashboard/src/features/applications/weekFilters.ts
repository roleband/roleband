/* This week's filters: the stages the week's moves went into, and the kinds
 * of work due. Each kind names rows of one section only, so the kinds that
 * are on add up: a row shows when it is of any kind that is on (and the
 * search finds it), as a notification does under the categories ticked.
 * With no kind on, every row is of the week. A role that did not move is of
 * no kind, so any kind on leaves it out. */

import type { ApplicationWeek, WeekDue } from "../../api";
import { STAGES, type StageSlug } from "../../copy/vocabulary";
import { dueState } from "./board";
import { matchesSearch, type ViewFilter } from "./filters";

export const WEEK_DUE_KINDS = ["overdue", "step", "interview"] as const;
export type WeekDueKind = (typeof WEEK_DUE_KINDS)[number];
export type WeekFilterKind = StageSlug | WeekDueKind;
export type WeekFilter = ViewFilter<WeekFilterKind>;

/** Every kind the week offers, in the order the menu and the address keep. */
export const WEEK_FILTERS: readonly WeekFilterKind[] = [...STAGES, ...WEEK_DUE_KINDS];

type WeekMove = ApplicationWeek["moved"][number];
type WeekRole = { company: string; title: string };

/** A due row's kind: a step whose day has passed is overdue, never a next
 *  step. The day is the reader's calendar day, by the rule the board's Overdue
 *  filter reads (`dueState`), so both call the same steps overdue; the row's
 *  `overdue` flag compares instants and would call a step due earlier today
 *  overdue. */
export function dueKind(item: WeekDue, now: Date): WeekDueKind {
  if (item.kind === "interview") return "interview";
  const at = new Date(item.at);
  return dueState({ kind: "step", at, on: at }, now) === "overdue" ? "overdue" : "step";
}

const keeps = (filter: WeekFilter, kind: WeekFilterKind | null, role: WeekRole) =>
  (filter.quick.length === 0 || (kind != null && filter.quick.includes(kind))) && matchesSearch(role, filter.query);

export const matchesMove = (move: WeekMove, filter: WeekFilter) =>
  keeps(filter, move.to_stage as StageSlug, move);
export const matchesDue = (item: WeekDue, filter: WeekFilter, now: Date) => keeps(filter, dueKind(item, now), item);
export const matchesStill = (role: WeekRole, filter: WeekFilter) => keeps(filter, null, role);

export interface WeekCounts {
  /** Moves into each stage, in the stages' order, for the stages any move went into. */
  moved: { id: StageSlug; count: number }[];
  /** Rows of each kind due, for the kinds the week has. */
  due: { id: WeekDueKind; count: number }[];
}

/** How many rows each kind holds: the moves into a stage, not the roles, so a
 *  count is the rows its filter shows. A kind that is on stays listed with
 *  none, so the menu can take it off again. */
export function weekCounts(week: ApplicationWeek | null, now: Date, on: readonly WeekFilterKind[] = []): WeekCounts {
  const count = <K extends string>(kinds: readonly K[], of: readonly K[]) =>
    kinds
      .map((id) => ({ id, count: of.filter((kind) => kind === id).length }))
      .filter(({ id, count }) => count > 0 || (on as readonly string[]).includes(id));
  return {
    moved: count(STAGES, (week?.moved ?? []).map((move) => move.to_stage as StageSlug)),
    due: count(WEEK_DUE_KINDS, (week?.due ?? []).map((item) => dueKind(item, now))),
  };
}

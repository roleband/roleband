/* A pipeline view's filters, apart from how they look: which cards a quick
 * filter or a search matches, and how the choice is kept in the address.
 * Filters decide which cards show; they never add or remove a column.
 *
 * A filter lives in the query of its view's own path (`useTabRoute`'s rule:
 * a tab is a place, a filter is not), so each view has its own, it survives
 * opening an application and coming back, and leaving the pipeline from the
 * rail starts it afresh. */

import type { ApplicationCard } from "../../api";
import { companyName } from "../../format";
import { dayOffset, dueOf, dueState, isStale, needsNextStep, owesNothing, stepDue } from "./board";
import { priorityOf } from "./priority";

export const QUICK_FILTERS = [
  "overdue",
  "due_week",
  "needs_next",
  "quiet",
  "high_priority",
  "posting_closed",
] as const;
export type QuickFilter = (typeof QUICK_FILTERS)[number];

/** The pipeline's views, each with its own filter. */
export type PipelineView = "board" | "list" | "up_next";

/** The quick filters a view offers: only those that can match one of its
 *  cards. The List holds roles still in Considering, which have no stage
 *  clock to go quiet on and are not yet owed a next step. Every row in Up
 *  next has a date, so none of them is waiting for a next step. */
export const VIEW_FILTERS: Record<PipelineView, readonly QuickFilter[]> = {
  board: QUICK_FILTERS,
  list: ["overdue", "due_week", "high_priority", "posting_closed"],
  up_next: ["overdue", "due_week", "quiet", "high_priority", "posting_closed"],
};

/** What a card that does not match does: leaves the board, or stays faded. */
export type FilterMode = "only" | "highlight";

/** A view's filter: the kinds that are on, the search, and the way it shows
 *  what does not match. Most views filter by the quick filters; This week by
 *  the stages moved into and the kinds of work due. */
export interface ViewFilter<K extends string = QuickFilter> {
  quick: readonly K[];
  query: string;
  mode: FilterMode;
}

export type BoardFilter = ViewFilter<QuickFilter>;

/** Calendar days ahead that still count as this week. */
const WEEK_DAYS = 7;

/** A quick filter is about work that is owed: an application that has ended
 *  with nothing owed matches none of them. */
export function matchesQuick(card: ApplicationCard, filter: QuickFilter, now: Date): boolean {
  if (owesNothing(card)) return false;
  const due = dueOf(card);
  switch (filter) {
    case "overdue": {
      // A round is never overdue, so one that comes first must not hide a step that is.
      const step = stepDue(card);
      return step != null && dueState(step, now) === "overdue";
    }
    case "due_week":
      return due != null && dueState(due, now) !== "overdue" && dayOffset(due.on, now) <= WEEK_DAYS;
    case "needs_next":
      return needsNextStep(card);
    case "quiet":
      return isStale(card, now);
    case "high_priority":
      return ["urgent", "high"].includes(priorityOf(card));
    case "posting_closed":
      return card.posting_status === "closed";
  }
}

const fold = (text: string) => text.toLocaleLowerCase().normalize("NFKD").replace(/\p{M}/gu, "");

/** The search reads the company's name and the role's title, whatever the
 *  case or accents. */
export function matchesSearch(role: Pick<ApplicationCard, "company" | "title">, query: string): boolean {
  const wanted = fold(query.trim());
  return !wanted || fold(`${companyName(role.company)} ${role.title}`).includes(wanted);
}

export function isFiltering(filter: ViewFilter<string>): boolean {
  return filter.quick.length > 0 || filter.query.trim() !== "";
}

/** A card matches when it passes every quick filter that is on, and the search. */
export function matches(card: ApplicationCard, filter: BoardFilter, now: Date): boolean {
  return filter.quick.every((quick) => matchesQuick(card, quick, now)) && matchesSearch(card, filter.query);
}

export interface QuickCount {
  quick: QuickFilter;
  /** How many of the view's cards it would match on its own. */
  count: number;
}

/** The quick filters a view offers, in order, with how many of its cards each
 *  would match on its own. */
export function quickCounts(cards: readonly ApplicationCard[], now: Date, offered: readonly QuickFilter[]): QuickCount[] {
  return offered.map((quick) => ({ quick, count: cards.filter((card) => matchesQuick(card, quick, now)).length }));
}

/** The filter an address holds: `?q=` the search, `?only=` the kinds that
 *  are on, `?show=highlight` the mode. Anything it does not know is ignored,
 *  and so is a kind the view does not offer. The kinds keep the offered order. */
export function readFilter<K extends string = QuickFilter>(
  params: URLSearchParams,
  offered: readonly K[] = QUICK_FILTERS as readonly string[] as readonly K[],
): ViewFilter<K> {
  const named = (params.get("only") ?? "").split(",");
  return {
    quick: offered.filter((quick) => named.includes(quick)),
    query: params.get("q") ?? "",
    mode: params.get("show") === "highlight" ? "highlight" : "only",
  };
}

/** The address for a filter, keeping every other parameter. The kinds are
 *  written in the offered order, so one choice has one address. */
export function writeFilter<K extends string = QuickFilter>(
  params: URLSearchParams,
  filter: ViewFilter<K>,
  offered: readonly K[] = QUICK_FILTERS as readonly string[] as readonly K[],
): URLSearchParams {
  const next = new URLSearchParams(params);
  const set = (key: string, value: string) => (value ? next.set(key, value) : next.delete(key));
  set("q", filter.query);
  set("only", offered.filter((quick) => filter.quick.includes(quick)).join(","));
  set("show", filter.mode === "highlight" ? "highlight" : "");
  return next;
}

/* Where the posting's own history crosses the application's: the posting was
 * reposted or changed its pay after the person applied. The posting and the
 * application are two separate records; the facts worth a line are where they
 * meet.
 *
 * A closing is not one of them. It is a fact about the posting alone, true
 * whether or not the person ever applied and whatever they do with the card,
 * so it is read from the posting's state (`postingNotice`) and cannot be put
 * away. */

import type { ApplicationDetail, JobDetail } from "../../api";
import { changeViewChoice, viewChoice } from "../../hooks/viewChoices";
import { daysSince } from "./board";

export type CrossingKind = "reopened" | "pay";

export interface Crossing {
  kind: CrossingKind;
  /** When the posting changed. */
  at: string;
  /** Calendar days from the day of applying to the day of the change. */
  days: number;
}

/** The latest crossing, or null. Only a change after the person applied
 *  counts: before it, the posting they applied to already said so. */
export function latestCrossing(
  lifecycle: JobDetail["lifecycle"],
  reached: ApplicationDetail["stages_reached"],
): Crossing | null {
  const applied = reached.find((step) => step.stage === "applied");
  if (!applied) return null;
  const from = new Date(applied.at).getTime();
  let latest: Crossing | null = null;
  for (const entry of lifecycle) {
    const at = new Date(entry.at).getTime();
    if (at <= from) continue;
    const kind: CrossingKind | null = entry.event_type === "reopened"
      ? "reopened"
      : entry.event_type === "changed" && "disclosed_base" in entry.detail ? "pay" : null;
    if (!kind) continue;
    if (!latest || at >= new Date(latest.at).getTime()) {
      latest = { kind, at: entry.at, days: daysSince(applied.at, new Date(entry.at)) };
    }
  }
  return latest;
}

const CHOICE = "pipeline.crossings-dismissed";
/** The most recent dismissals kept: an older one is of a posting long since
 *  changed again. */
const KEPT = 500;

/** A crossing the reader dismissed, by role and instant: a later change to
 *  the same posting is a new line. One of the person's view choices
 *  (hooks/viewChoices), so it holds in any browser. */
export const crossingKey = (jobId: number, crossing: Crossing): string => `${jobId}:${crossing.kind}:${crossing.at}`;

export const readDismissed = (): Set<string> => dismissedIn(viewChoice(CHOICE));

const dismissedIn = (stored: unknown): Set<string> =>
  new Set(Array.isArray(stored) ? stored.filter((key): key is string => typeof key === "string") : []);

export function dismissCrossing(key: string): void {
  void changeViewChoice(CHOICE, (saved) => [...dismissedIn(saved).add(key)].slice(-KEPT));
}

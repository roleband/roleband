/* An application's feed, apart from how it looks: comments stand on their
 * own, the recorded changes between two comments fold into one quiet line
 * that counts them,
 * and the whole history is parted by month, with the points a person can
 * jump to. Pure, so the tests hold the folding and the jumps without a
 * screen. */

import type { ActivityItem, ApplicationDetail } from "../../api";
import { STAGE_LABEL } from "../../copy/vocabulary";
import { isDated } from "./interviewWords";
import { stepWords } from "./stepWords";
import {
  applicationsFeedAdded,
  applicationsFeedAddedAt,
  applicationsFeedCvAdded,
  applicationsFeedCvChosen,
  applicationsFeedCvDrafted,
  applicationsFeedCvUnchosen,
  applicationsFeedCvDiscarded,
  applicationsFeedCvReplaced,
  applicationsFeedCvSent,
  applicationsFeedCvUnsent,
  applicationsFeedLetterAdded,
  applicationsFeedLetterDiscarded,
  applicationsFeedLetterReplaced,
  applicationsFeedLetterSent,
  applicationsFeedLetterUnsent,
  applicationsFeedMoved,
  applicationsFeedRemoved,
  applicationsFeedRestored,
  applicationsFeedReturned,
  applicationsFeedNextStep,
  applicationsFeedNotes,
  applicationsFeedPriority,
  applicationsFeedRoundAdded,
  applicationsFeedRoundCancelled,
  applicationsFeedRoundDated,
  applicationsFeedStepAdded,
  applicationsFeedUndone,
  applicationsFeedStepDone,
  applicationsFeedStepEdited,
  applicationsFeedStepRemoved,
  applicationsFeedStepReopened,
  applicationsFeedUpdated,
} from "../../copy/gen/applications";

export type ActivityComment = Extract<ActivityItem, { kind: "comment" }>;
export type ActivityEvent = Extract<ActivityItem, { kind: "event" }>;

export type FeedEntry =
  | { kind: "comment"; comment: ActivityComment }
  /** Recorded changes in a row. Folded, they read as one line that names what
   *  changed; unfolded, one line each. */
  | { kind: "events"; key: string; events: ActivityEvent[] };

/** The feed as the reader sees it, newest first as the server sends it: each
 *  comment, and each run of changes between two comments as one entry. */
export function feedEntries(items: readonly ActivityItem[]): FeedEntry[] {
  const entries: FeedEntry[] = [];
  for (const item of items) {
    if (item.kind === "comment") {
      entries.push({ kind: "comment", comment: item });
      continue;
    }
    const last = entries[entries.length - 1];
    if (last?.kind === "events") last.events.push(item);
    else entries.push({ kind: "events", key: `event-${item.id}`, events: [item] });
  }
  return entries;
}

/** Whether the reader opened this run. A run is known by every change in it,
 *  not by one: the person's next write joins the newest run at its top, and
 *  deleting a comment joins the runs on either side, yet both stay the run
 *  that was opened. */
export function runOpened(events: readonly ActivityEvent[], opened: ReadonlySet<number>): boolean {
  return events.some((event) => opened.has(event.id));
}

const STEP_PHRASE: Record<NonNullable<ActivityEvent["step"]>["action"], (args: { step: string }) => string> = {
  added: applicationsFeedStepAdded,
  edited: applicationsFeedStepEdited,
  done: applicationsFeedStepDone,
  reopened: applicationsFeedStepReopened,
  removed: applicationsFeedStepRemoved,
};

type DocumentChange = NonNullable<ActivityEvent["documents"]>[number];

/** What happens to a CV the person's assistant made. No letter comes this way. */
const DRAFT_PHRASE = {
  drafted: applicationsFeedCvDrafted,
  chosen: applicationsFeedCvChosen,
  unchosen: applicationsFeedCvUnchosen,
};

const isDraftAction = (action: DocumentChange["action"]): action is keyof typeof DRAFT_PHRASE => action in DRAFT_PHRASE;

const DOCUMENT_PHRASE: Record<DocumentChange["kind"], Record<Exclude<DocumentChange["action"], keyof typeof DRAFT_PHRASE>, (args: { file: string }) => string>> = {
  cv: {
    added: applicationsFeedCvAdded,
    replaced: applicationsFeedCvReplaced,
    sent: applicationsFeedCvSent,
    unsent: applicationsFeedCvUnsent,
    discarded: applicationsFeedCvDiscarded,
  },
  letter: {
    added: applicationsFeedLetterAdded,
    replaced: applicationsFeedLetterReplaced,
    sent: applicationsFeedLetterSent,
    unsent: applicationsFeedLetterUnsent,
    discarded: applicationsFeedLetterDiscarded,
  },
};

/** A round a proposal or the person's calendar added, moved or cancelled. */
const ROUND_PHRASE: Record<NonNullable<ActivityEvent["interview"]>["action"], (args: { label: string }) => string> = {
  added: applicationsFeedRoundAdded,
  dated: applicationsFeedRoundDated,
  cancelled: applicationsFeedRoundCancelled,
};

/** What one recorded change did, one phrase per field it touched. A move
 *  names the stage; leaving the pipeline names the stage it left, and an Undo
 *  of that names the stage it put the role back at; a next step is named by
 *  its words and what was done to it; the CV and the letter each by its file
 *  and what was done to it, after
 *  the move that sent them and before the step a CV's arrival ticked. A change written before steps were listed names no step, only
 *  that the one next step changed. */
export function eventChanges(event: ActivityEvent): string[] {
  // An Undo took back the move and all it did: the move's own entry says what.
  if (event.event_type === "undone") return [applicationsFeedUndone({ stage: STAGE_LABEL[event.from_stage ?? event.to_stage] })];
  const changes: string[] = [];
  if (event.event_type === "created") {
    changes.push(event.to_stage === "saved" ? applicationsFeedAdded() : applicationsFeedAddedAt({ stage: STAGE_LABEL[event.to_stage] }));
  } else if (event.event_type === "removed") {
    // The stage it left: the removal itself always lands at Considering.
    changes.push(applicationsFeedRemoved({ stage: STAGE_LABEL[event.from_stage ?? event.to_stage] }));
  } else if (event.event_type === "returned") {
    changes.push(applicationsFeedReturned());
  } else if (event.event_type === "restored") {
    changes.push(applicationsFeedRestored({ stage: STAGE_LABEL[event.to_stage] }));
  } else if (event.from_stage !== event.to_stage) {
    changes.push(applicationsFeedMoved({ stage: STAGE_LABEL[event.to_stage] }));
  }
  if (event.changed.includes("priority")) changes.push(applicationsFeedPriority());
  if (event.changed.includes("notes")) changes.push(applicationsFeedNotes());
  for (const doc of event.documents ?? []) {
    const phrase = isDraftAction(doc.action) ? DRAFT_PHRASE[doc.action] : DOCUMENT_PHRASE[doc.kind][doc.action];
    changes.push(phrase({ file: doc.filename }));
  }
  if (event.interview) changes.push(ROUND_PHRASE[event.interview.action]({ label: event.interview.label }));
  if (event.step) {
    changes.push(STEP_PHRASE[event.step.action]({ step: stepWords(event.step) }));
  } else if (event.changed.includes("next_action") || event.changed.includes("next_action_due")) {
    changes.push(applicationsFeedNextStep());
  }
  return changes.length ? changes : [applicationsFeedUpdated()];
}

export interface FeedMonth {
  /** The month in the reader's zone, as "YYYY-MM". */
  key: string;
  /** Its first day, at the reader's midnight. */
  start: Date;
  entries: FeedEntry[];
  /** Every entry of the month in the feed's order, folded or not. */
  items: ActivityItem[];
  comments: number;
}

/** The month an instant falls in, in the reader's zone, as "YYYY-MM". */
export function monthKey(at: string | Date): string {
  const day = new Date(at);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}`;
}

/** The feed parted by month, newest first. A folded run of changes never
 *  crosses a month: each month folds its own. */
export function feedMonths(items: readonly ActivityItem[]): FeedMonth[] {
  const groups: ActivityItem[][] = [];
  let open: string | null = null;
  for (const item of items) {
    const key = monthKey(item.created_at);
    if (key !== open) {
      groups.push([]);
      open = key;
    }
    groups[groups.length - 1].push(item);
  }
  return groups.map((group) => {
    const first = new Date(group[0].created_at);
    return {
      key: monthKey(first),
      start: new Date(first.getFullYear(), first.getMonth(), 1),
      entries: feedEntries(group),
      items: group,
      comments: group.filter((item) => item.kind === "comment").length,
    };
  });
}

/** The key one entry is found by on the page: a comment's, or a change's. */
export const itemKey = (item: ActivityItem): string => `${item.kind}-${item.id}`;

export type JumpKind = "recent" | "applied" | "interview" | "offer" | "beginning";

export interface JumpPoint {
  kind: JumpKind;
  at: Date;
  /** The entry the jump lands on. */
  item: ActivityItem;
}

/** The entry nearest an instant; of two as near, the newer. */
export function nearestItem(items: readonly ActivityItem[], at: Date): ActivityItem | undefined {
  let best: ActivityItem | undefined;
  let gap = Infinity;
  for (const item of items) {
    const distance = Math.abs(new Date(item.created_at).getTime() - at.getTime());
    if (distance < gap) {
      best = item;
      gap = distance;
    }
  }
  return best;
}

/** The moments of this application a person remembers it by, newest first
 *  except the beginning, which closes the list. A moment the application has
 *  not reached is left out, and so is an interview still to come: the feed
 *  holds only what happened. Each lands on the entry nearest its moment. */
export function jumpPoints(
  items: readonly ActivityItem[],
  detail: Pick<ApplicationDetail, "stages_reached" | "interviews">,
  now: Date,
): JumpPoint[] {
  if (items.length === 0) return [];
  const reached = (stage: string) => detail.stages_reached.find((step) => step.stage === stage)?.at;
  const held = detail.interviews
    .filter(isDated)
    .filter((interview) => interview.outcome !== "cancelled" && new Date(interview.scheduled_at) <= now)
    .map((interview) => new Date(interview.scheduled_at).getTime());
  const moments: { kind: JumpKind; at: Date | null }[] = [
    { kind: "offer", at: reached("offer") ? new Date(reached("offer")!) : null },
    { kind: "interview", at: held.length ? new Date(Math.min(...held)) : null },
    { kind: "applied", at: reached("applied") ? new Date(reached("applied")!) : null },
  ];
  const points: JumpPoint[] = [{ kind: "recent", at: new Date(items[0].created_at), item: items[0] }];
  for (const { kind, at } of moments.filter((moment) => moment.at != null).sort((a, b) => b.at!.getTime() - a.at!.getTime())) {
    const item = nearestItem(items, at!);
    if (item) points.push({ kind, at: at!, item });
  }
  const last = items[items.length - 1];
  if (items.length > 1) points.push({ kind: "beginning", at: new Date(last.created_at), item: last });
  return points;
}

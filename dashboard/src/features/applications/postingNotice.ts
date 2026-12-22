/* What the posting itself says about being worth working on, read from the
 * posting's own state rather than from the person's application. The pipeline
 * moves a role between stages; none of those moves changes whether the
 * employer is still listing it, so this line does not move with them. */

import type { ApplicationCard, Job, JobDetail } from "../../api";
import { daysAgo } from "../../copy/format";
import {
  applicationsPostingClosed,
  applicationsPostingClosedUndated,
  applicationsPostingMoved,
  applicationsPostingMovedUnsure,
} from "../../copy/gen/applications";
import { unfollowedSentence } from "../../patterns/jobs/unfollowed";
import { dayOffset } from "./board";

/** `closed`: the employer stopped listing the posting. `moved`: the company
 *  changed careers pages and lists the role on the new one; `maybe_moved`: a
 *  role of the same title is there, which may be this one. `unscanned`:
 *  nobody checks the posting any more, so its state is as old as its last
 *  sighting. */
export type NoticeKind = "closed" | "moved" | "maybe_moved" | "unscanned";

type MovedTo = ApplicationCard["moved_to"];

const movedKind = (to: NonNullable<MovedTo>): NoticeKind => (to.certain ? "moved" : "maybe_moved");

export interface PostingNotice {
  kind: NoticeKind;
  text: string;
}

type Posting = Pick<Job | JobDetail, "company" | "status" | "last_seen"> &
  Partial<Pick<JobDetail, "closed_at" | "company_unfollowed">>;

/**
 * The one line the posting's state earns, or null while it is listed and
 * checked.
 *
 * A move leads: the old posting closes because the company left that page,
 * which says nothing about the role. Then a closing: it is the fact that decides whether the role is still
 * there. A posting at a company the person no longer follows reads as open
 * only because nothing has looked since they stopped, so it says that
 * instead of letting the stale state stand unqualified.
 */
export function postingNotice(posting: Posting, now: Date, movedTo: MovedTo = null): PostingNotice | null {
  if (movedTo) {
    return {
      kind: movedKind(movedTo),
      text: movedTo.certain ? applicationsPostingMoved() : applicationsPostingMovedUnsure(),
    };
  }
  if (posting.status === "closed") {
    const at = posting.closed_at ? new Date(posting.closed_at) : null;
    return {
      kind: "closed",
      // Calendar days, as the day headings count them: a closing late one
      // evening read early the next morning is yesterday's, not today's. A
      // closing stamped ahead of the reader's clock still reads as today.
      text: at && !Number.isNaN(at.getTime())
        ? applicationsPostingClosed({ ago: daysAgo(Math.max(0, -dayOffset(at, now))) })
        : applicationsPostingClosedUndated(),
    };
  }
  if (posting.company_unfollowed) {
    return { kind: "unscanned", text: unfollowedSentence(posting) };
  }
  return null;
}

/**
 * The posting state a card shows in place of the posting's age, or null while
 * the posting is listed and checked. The board's cards, the List's rows and
 * the List's posting sort read it from here, so a row that shows a state
 * never also carries an age, nor orders by one it hides.
 */
export function cardNoticeKind(
  card: Pick<ApplicationCard, "posting_status" | "company_unfollowed" | "moved_to">,
): NoticeKind | null {
  if (card.moved_to) return movedKind(card.moved_to);
  if (card.posting_status === "closed") return "closed";
  return card.company_unfollowed ? "unscanned" : null;
}

/* What the posting itself says about being worth working on, read from the
 * posting's own state rather than from the person's application. The pipeline
 * moves a role between stages; none of those moves changes whether the
 * employer is still listing it, so this line does not move with them. */

import type { Job, JobDetail } from "../../api";
import { daysAgo } from "../../copy/format";
import {
  applicationsPostingClosed,
  applicationsPostingClosedUndated,
} from "../../copy/gen/applications";
import { unfollowedSentence } from "../../patterns/jobs/unfollowed";
import { DAY } from "./board";

/** `closed`: the employer stopped listing the posting. `unscanned`: nobody
 *  checks it any more, so its state is as old as its last sighting. */
export type NoticeKind = "closed" | "unscanned";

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
 * A closing leads: it is the fact that decides whether the role is still
 * there. A posting at a company the person no longer follows reads as open
 * only because nothing has looked since they stopped, so it says that
 * instead of letting the stale state stand unqualified.
 */
export function postingNotice(posting: Posting, now: Date): PostingNotice | null {
  if (posting.status === "closed") {
    const at = posting.closed_at ? new Date(posting.closed_at) : null;
    return {
      kind: "closed",
      text: at && !Number.isNaN(at.getTime())
        ? applicationsPostingClosed({ ago: daysAgo(Math.max(0, Math.floor((now.getTime() - at.getTime()) / DAY))) })
        : applicationsPostingClosedUndated(),
    };
  }
  if (posting.company_unfollowed) {
    return { kind: "unscanned", text: unfollowedSentence(posting) };
  }
  return null;
}

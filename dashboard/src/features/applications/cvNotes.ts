import type { ApplicationCvNotes, ApplicationDetail, ApplicationDocument } from "../../api";
import { currentCv, sentCv } from "./cvStep";

/** The points in the order the page groups them. */
export const STANDINGS = ["strong", "thin", "missing"] as const;

/** What the score over the CV's pages says: the draft's own, the person's
 *  usual CV's while there is no draft, or that this draft has none yet. */
export type ShownScore =
  | { of: "draft"; score: number; usual: number | null }
  | { of: "usual"; score: number }
  | { of: "none" };

/** The score belongs to one file: notes about another draft give this one
 *  none. With no draft and no score there is nothing to say. */
export function shownScore(notes: ApplicationCvNotes | null, doc: ApplicationDocument | null): ShownScore | null {
  if (!doc) return notes?.usual_score == null ? null : { of: "usual", score: notes.usual_score };
  if (notes?.score == null || notes.document_id !== doc.id) return { of: "none" };
  return { of: "draft", score: notes.score, usual: notes.usual_score };
}

/** The notes speak of a CV before the one on the tab: its file is gone, or it
 *  is still on the role, chosen or sent, beside a newer one. */
export const ofEarlierCv = (notes: ApplicationCvNotes, doc: ApplicationDocument | null): boolean =>
  notes.of_earlier_draft || (doc != null && notes.document_id != null && notes.document_id !== doc.id);

/** What names each point while the notes are saved again: what it asks, and
 *  which of the points that ask the same it is. */
export function pointNames(points: ApplicationCvNotes["points"]): string[] {
  const met = new Map<string, number>();
  return points.map(({ asks }) => {
    const nth = (met.get(asks) ?? 0) + 1;
    met.set(asks, nth);
    return `${nth} ${asks}`;
  });
}

/** The CV the tab is about: the one that waits or is ready to send, else the
 *  one that went with the latest application. */
export function tabCv(detail: ApplicationDetail): { doc: ApplicationDocument; state: "waiting" | "ready" | "sent"; at: string } | null {
  const current = currentCv(detail.documents);
  if (current) return { doc: current.doc, state: current.waiting ? "waiting" : "ready", at: current.doc.attached_at };
  const went = sentCv(detail.documents);
  return went && { ...went, state: "sent" };
}

/** A role has a CV tab once its assistant put a CV or notes on it. A file of
 *  the person's own needs none: the Workspace holds it. */
export const hasCvTab = (detail: ApplicationDetail): boolean =>
  Boolean(detail.cv_notes) || detail.documents.for_review.some((doc) => doc.kind === "cv");

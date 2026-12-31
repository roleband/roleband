import type { ApplicationDetail, ApplicationDocument, ApplicationDocuments, ApplicationStep } from "../../api";
import { withoutStep, withStep } from "./board";

/* A role's one CV step follows its CVs. The engine moves it in the write that
   changes them; these paint the same move with that write, so the step and the
   CV never disagree on the page while the role is read again. Which of the
   role's CVs each part of the page is about is asked here too. */

/** The step is done: from the open steps to the done ones, the latest first. */
export function stepDone(detail: ApplicationDetail, step: ApplicationStep, at: string): ApplicationDetail {
  return {
    ...detail,
    application: { ...detail.application, ...withoutStep(detail.application, step.id) },
    done_steps: [{ ...step, done_at: at }, ...detail.done_steps.filter((one) => one.id !== step.id)],
  };
}

/** The open step to review the role's CV. */
const reviewStep = (steps: readonly ApplicationStep[]) => steps.find((one) => one.kind === "review_cv");

/** The CV that waited is chosen, and the step the engine says that finished is
 *  done. It may say none: another window chose this CV before, and the step
 *  open here is about a draft that came since. */
export function cvChosen(detail: ApplicationDetail, documents: ApplicationDocuments, step: ApplicationStep | null): ApplicationDetail {
  return step?.done_at ? stepDone({ ...detail, documents }, step, step.done_at) : { ...detail, documents };
}

/** The choice is taken back: the step it finished (`finished`, null where it
 *  finished none) is open again. An open step for the role's CV is the one to
 *  review it instead, and what is done stays done. */
export function cvUnchosen(detail: ApplicationDetail, documents: ApplicationDocuments, finished: number | null): ApplicationDetail {
  const already = detail.application.steps.find((one) => one.kind != null);
  if (already) {
    return {
      ...detail,
      documents,
      application: { ...detail.application, ...withStep(detail.application, { ...already, kind: "review_cv" }) },
    };
  }
  const step = detail.done_steps.find((one) => one.id === finished);
  if (!step) return { ...detail, documents };
  return {
    ...detail,
    documents,
    application: { ...detail.application, ...withStep(detail.application, { ...step, done_at: null }) },
    done_steps: detail.done_steps.filter((one) => one.id !== step.id),
  };
}

/** A document is discarded. Once no CV waits, the step to review one is the
 *  step to make one again; the page words a step of either kind by its kind. */
export function documentDiscarded(detail: ApplicationDetail, documents: ApplicationDocuments): ApplicationDetail {
  const step = reviewStep(detail.application.steps);
  if (!step || documents.for_review.some((doc) => doc.kind === "cv")) return { ...detail, documents };
  return {
    ...detail,
    documents,
    application: { ...detail.application, ...withStep(detail.application, { ...step, kind: "tailor_cv" }) },
  };
}

/** A done step is open again, with the role's documents, as the engine answered
 *  them: the CV its tick chose may wait again. */
export function stepReopened(detail: ApplicationDetail, step: ApplicationStep, documents: ApplicationDocuments): ApplicationDetail {
  return {
    ...detail,
    documents,
    application: { ...detail.application, ...withStep(detail.application, { ...step, done_at: null }) },
    done_steps: detail.done_steps.filter((one) => one.id !== step.id),
  };
}

/** The CV that ticking `step` chooses: the one that waits, where no other
 *  stands in its place. Only the reader puts one CV in place of another. */
export function chosenByTick(documents: ApplicationDocuments, step: ApplicationStep): ApplicationDocument | null {
  if (step.kind !== "review_cv" || documents.drafts.some((doc) => doc.kind === "cv")) return null;
  return documents.for_review.find((doc) => doc.kind === "cv") ?? null;
}

/** The chosen CV or letter that choosing `doc` would put aside. */
export const putAside = (documents: ApplicationDocuments, doc: ApplicationDocument) =>
  documents.drafts.find((d) => d.kind === doc.kind && d.id !== doc.id) ?? null;

/** The CV the role's step and its posting speak of: the one that waits for the
 *  person, or else the one they chose and have not sent. */
export function currentCv(documents: ApplicationDocuments): { doc: ApplicationDocument; waiting: boolean } | null {
  const waiting = documents.for_review.find((d) => d.kind === "cv");
  if (waiting) return { doc: waiting, waiting: true };
  const chosen = documents.drafts.find((d) => d.kind === "cv");
  return chosen ? { doc: chosen, waiting: false } : null;
}

/** The CV of the latest application that carried one, with the day it went. */
export function sentCv(documents: ApplicationDocuments): { doc: ApplicationDocument; at: string } | null {
  for (const sent of documents.submissions) {
    const doc = sent.documents.find((one) => one.kind === "cv");
    if (doc) return { doc, at: sent.sent_at };
  }
  return null;
}

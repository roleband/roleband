import type { ApplicationDetail, ApplicationDocument, ApplicationDocuments, ApplicationStep } from "../../api";
import { withoutStep, withStep } from "./board";

/* A role's one CV step follows its CVs. The engine moves it in the write that
   changes them; these paint the same move with that write, so the step and the
   CV never disagree on the page while the role is read again. */

/** The step is done: from the open steps to the done ones, the latest first. */
function stepDone(detail: ApplicationDetail, step: ApplicationStep, at: string): ApplicationDetail {
  return {
    ...detail,
    application: { ...detail.application, ...withoutStep(detail.application, step.id) },
    done_steps: [{ ...step, done_at: at }, ...detail.done_steps.filter((one) => one.id !== step.id)],
  };
}

/** The open step to review the role's CV. */
export const reviewStep = (steps: readonly ApplicationStep[]) => steps.find((one) => one.kind === "review_cv");

/** The CV that waited is chosen: the step to review it is done. */
export function cvChosen(detail: ApplicationDetail, documents: ApplicationDocuments, at: string): ApplicationDetail {
  const step = reviewStep(detail.application.steps);
  return step ? stepDone({ ...detail, documents }, step, at) : { ...detail, documents };
}

/** The choice is taken back: the step it finished (`finished`, null where it
 *  finished none) is open again, unless the role has an open step for its CV.
 *  A review step done for an earlier CV stays done. */
export function cvUnchosen(detail: ApplicationDetail, documents: ApplicationDocuments, finished: number | null): ApplicationDetail {
  const step = detail.done_steps.find((one) => one.id === finished);
  if (!step || detail.application.steps.some((one) => one.kind != null)) return { ...detail, documents };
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

/** A done step is open again, as the engine answered it. A step to review says
 *  a CV waits: where the page has none that does, the one CV not sent is the one
 *  its tick chose, and that choice is taken back with it. */
export function stepReopened(detail: ApplicationDetail, step: ApplicationStep): ApplicationDetail {
  const { drafts, for_review } = detail.documents;
  const back = step.kind === "review_cv" && !for_review.some((doc) => doc.kind === "cv")
    ? drafts.find((doc) => doc.kind === "cv") : undefined;
  return {
    ...detail,
    application: { ...detail.application, ...withStep(detail.application, { ...step, done_at: null }) },
    done_steps: detail.done_steps.filter((one) => one.id !== step.id),
    documents: back
      ? { ...detail.documents, drafts: drafts.filter((doc) => doc !== back), for_review: [back, ...for_review] }
      : detail.documents,
  };
}

/** The CV that ticking `step` chooses: the one that waits, where no other
 *  stands in its place. Only the reader puts one CV in place of another. */
export function chosenByTick(documents: ApplicationDocuments, step: ApplicationStep): ApplicationDocument | null {
  if (step.kind !== "review_cv" || documents.drafts.some((doc) => doc.kind === "cv")) return null;
  return documents.for_review.find((doc) => doc.kind === "cv") ?? null;
}

/** The person ticks a step. Review your CV chooses the CV it names. */
export function stepTicked(detail: ApplicationDetail, step: ApplicationStep, at: string): ApplicationDetail {
  const done = stepDone(detail, step, at);
  const { drafts, for_review } = detail.documents;
  const waiting = chosenByTick(detail.documents, step);
  if (!waiting) return done;
  return {
    ...done,
    documents: {
      ...detail.documents,
      drafts: [waiting, ...drafts],
      for_review: for_review.filter((doc) => doc.id !== waiting.id),
    },
  };
}

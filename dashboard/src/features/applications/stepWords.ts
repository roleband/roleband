import type { ApplicationCard, ApplicationStep } from "../../api";
import { applicationsStepReviewCv, applicationsStepTailorCv } from "../../copy/gen/applications";

/** A step as the person reads it: a step the engine added is worded by its
 *  kind, in the person's language; any other is the person's own words. */
export function stepWords(step: Pick<ApplicationStep, "text" | "kind">): string {
  if (step.kind === "tailor_cv") return applicationsStepTailorCv();
  return step.kind === "review_cv" ? applicationsStepReviewCv() : step.text;
}

/** The words of a card's first open step, for a reader that shows one. */
export function firstStepWords(card: Pick<ApplicationCard, "steps" | "next_action">): string | null {
  const first = card.steps[0];
  return first ? stepWords(first) : card.next_action;
}

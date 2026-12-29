import { describe, expect, it } from "vitest";
import type { ApplicationDocument } from "../../api";
import { applicationCardFixture, applicationDetailFixture, stepFixture } from "../../test/fixtures";
import { stepReopened } from "./cvStep";

const cv: ApplicationDocument = {
  id: 6, kind: "cv", filename: "cv.pdf", media_type: "application/pdf", size_bytes: 5, attached_at: "2026-11-21T10:00:00Z",
};

describe("a done step opened again", () => {
  const own: ApplicationDocument = { ...cv, id: 5 };
  /** The page after the engine answered with the step as `answered`. */
  const reopened = (answered: "tailor_cv" | "review_cv" | null, held: { drafts?: ApplicationDocument[]; for_review?: ApplicationDocument[] }) => {
    const step = stepFixture({ id: 31, kind: answered });
    const detail = {
      ...applicationDetailFixture({ application: applicationCardFixture({ steps: [] }) }),
      documents: { drafts: [], for_review: [], submissions: [], ...held }, done_steps: [{ ...step, done_at: "2026-11-21T11:00:00Z" }],
    };
    const { application, done_steps, documents } = stepReopened(detail, step);
    expect(done_steps).toEqual([]);
    expect(application.steps).toEqual([step]);
    return { drafts: documents.drafts.map((doc) => doc.id), for_review: documents.for_review.map((doc) => doc.id) };
  };

  it("puts the CV its tick chose back to waiting, as the engine did", () => {
    expect(reopened("review_cv", { drafts: [cv] })).toEqual({ drafts: [], for_review: [6] });
  });

  it("leaves the person's own CV theirs", () => {
    expect(reopened("tailor_cv", { drafts: [own] })).toEqual({ drafts: [5], for_review: [] });
    expect(reopened("review_cv", { drafts: [own], for_review: [cv] })).toEqual({ drafts: [5], for_review: [6] });
    expect(reopened(null, { drafts: [own] })).toEqual({ drafts: [5], for_review: [] });
  });
});

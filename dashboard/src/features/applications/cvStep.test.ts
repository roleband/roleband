import { describe, expect, it } from "vitest";
import type { ApplicationDocument } from "../../api";
import { applicationCardFixture, applicationDetailFixture, stepFixture } from "../../test/fixtures";
import { stepReopened } from "./cvStep";

const cv: ApplicationDocument = {
  id: 6, kind: "cv", filename: "cv.pdf", media_type: "application/pdf", size_bytes: 5, attached_at: "2026-11-21T10:00:00Z",
};

describe("a done step opened again", () => {
  const reopened = (kind: "tailor_cv" | "review_cv" | null, for_review: ApplicationDocument[]) => {
    const step = { ...stepFixture({ id: 31, kind }), done_at: "2026-11-21T11:00:00Z" };
    const detail = {
      ...applicationDetailFixture({ application: applicationCardFixture({ steps: [] }) }),
      documents: { drafts: [], for_review, submissions: [] }, done_steps: [step],
    };
    const { application, done_steps } = stepReopened(detail, step);
    expect(done_steps).toEqual([]);
    return application.steps.map((one) => [one.kind, one.done_at]);
  };

  it("is the CV to review while one waits, and the CV to make once none does", () => {
    expect(reopened("tailor_cv", [cv])).toEqual([["review_cv", null]]);
    expect(reopened("review_cv", [])).toEqual([["tailor_cv", null]]);
  });

  it("leaves the person's own step their own", () => {
    expect(reopened(null, [cv])).toEqual([[null, null]]);
  });
});

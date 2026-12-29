import { describe, expect, it } from "vitest";
import type { ApplicationDocument } from "../../api";
import { applicationCardFixture, applicationDetailFixture, stepFixture } from "../../test/fixtures";
import { stepReopened } from "./cvStep";

const cv: ApplicationDocument = {
  id: 6, kind: "cv", filename: "cv.pdf", media_type: "application/pdf", size_bytes: 5, attached_at: "2026-11-21T10:00:00Z",
};

describe("a done step opened again", () => {
  it("shows the documents the engine answered, not what the step's kind suggests", () => {
    // A draft landed unseen, so there is one to review, and the chosen CV stays chosen.
    const own: ApplicationDocument = { ...cv, id: 5 };
    const step = stepFixture({ id: 31, kind: "review_cv" });
    const detail = {
      ...applicationDetailFixture({ application: applicationCardFixture({ steps: [] }) }),
      documents: { drafts: [own], for_review: [], submissions: [] }, done_steps: [{ ...step, done_at: "2026-11-21T11:00:00Z" }],
    };
    const { application, done_steps, documents } = stepReopened(detail, step, { drafts: [own], for_review: [cv], submissions: [] });
    expect(done_steps).toEqual([]);
    expect(application.steps).toEqual([step]);
    expect([documents.drafts, documents.for_review]).toEqual([[own], [cv]]);
  });
});

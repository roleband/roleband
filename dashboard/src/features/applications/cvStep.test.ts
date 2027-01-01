import { describe, expect, it } from "vitest";
import type { ApplicationDocument } from "../../api";
import { applicationCardFixture, applicationDetailFixture, stepFixture } from "../../test/fixtures";
import { cvUnchosen, currentCv, putAside, sentCv, stepReopened } from "./cvStep";

const cv: ApplicationDocument = {
  id: 6, kind: "cv", filename: "cv.pdf", media_type: "application/pdf", size_bytes: 5, attached_at: "2026-11-21T10:00:00Z",
};

describe("a choice taken back", () => {
  const waits = { drafts: [], for_review: [cv], submissions: [] };
  const review = stepFixture({ id: 31, kind: "review_cv" });
  const done = { ...review, done_at: "2026-11-21T11:00:00Z" };
  const detail = (steps: ReturnType<typeof stepFixture>[]) => ({
    ...applicationDetailFixture({ application: applicationCardFixture({ steps }) }),
    documents: { drafts: [cv], for_review: [], submissions: [] }, done_steps: [done],
  });

  it("opens the step it finished", () => {
    const { application, done_steps, documents } = cvUnchosen(detail([]), waits, 31);
    expect([application.steps, done_steps, documents]).toEqual([[review], [], waits]);
  });

  it("makes a CV step that is open already the one to review it, and leaves what is done", () => {
    const own = stepFixture({ id: 40, kind: null });
    const { application, done_steps } = cvUnchosen(detail([own, stepFixture({ id: 32, kind: "tailor_cv" })]), waits, 31);
    expect(application.steps.map((step) => [step.id, step.kind])).toEqual(expect.arrayContaining([[40, null], [32, "review_cv"]]));
    expect(application.steps).toHaveLength(2);
    expect(done_steps).toEqual([done]);
  });
});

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

describe("which of a role's files the page is about", () => {
  const one = (id: number, kind: "cv" | "letter" = "cv"): ApplicationDocument => ({ ...cv, id, kind });
  const sent = (id: number, at: string, ...documents: ApplicationDocument[]) => ({ id, sent_at: at, posting: "kept" as const, documents });

  it("is the CV that waits, else the chosen one, and never a letter", () => {
    expect(currentCv({ drafts: [one(5)], for_review: [one(6)], submissions: [] })).toEqual({ doc: one(6), waiting: true });
    expect(currentCv({ drafts: [one(4, "letter"), one(5)], for_review: [], submissions: [] })).toEqual({ doc: one(5), waiting: false });
    expect(currentCv({ drafts: [one(4, "letter")], for_review: [], submissions: [] })).toBeNull();
  });

  it("puts aside only another file of the same kind", () => {
    const documents = { drafts: [one(4, "letter"), one(5)], for_review: [one(6)], submissions: [] };
    expect(putAside(documents, one(6))).toEqual(one(5));
    expect(putAside(documents, one(5)), "itself is no other").toBeNull();
    expect(putAside({ ...documents, drafts: [one(4, "letter")] }, one(6))).toBeNull();
  });

  it("was sent with the latest application that carried a CV", () => {
    const submissions = [sent(3, "2026-11-22T10:00:00Z", one(9, "letter")), sent(2, "2026-11-20T10:00:00Z", one(7)), sent(1, "2026-11-01T10:00:00Z", one(3))];
    expect(sentCv({ drafts: [], for_review: [], submissions })).toEqual({ doc: one(7), at: "2026-11-20T10:00:00Z" });
    expect(sentCv({ drafts: [one(5)], for_review: [], submissions: [] })).toBeNull();
  });
});

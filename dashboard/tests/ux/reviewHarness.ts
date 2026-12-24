import type { Page } from "./fixtures";
import { mockGet } from "./fixtures";
import {
  duplicateProposalFixture,
  facetsFixture,
  jobDetailRowFixture,
  jobListFixture,
  notificationsFixture,
  statsFixture,
  statusFixture,
} from "../../src/test/fixtures";

const longSharedDescription = Array.from(
  { length: 48 },
  (_, index) => `- Shared responsibility ${index + 1}`,
).join("\n");

/** The pair the queue opens on: one pending duplicate whose descriptions share
 *  48 lines and differ in one, so the ledger folds its matching fields and the
 *  description comparison marks a changed passage on each side. */
export const queuedPair = {
  link: duplicateProposalFixture({
    id: 7, job_id: 102, prior_job_id: 101, relation: "duplicate", score: 0.94, gap_days: 0,
    reasons: ["concurrent identical-title postings"],
  }),
  prior: jobDetailRowFixture({
    id: 101, req_id: "REQ-A", title: "Staff Software Engineer", url: "https://example.test/jobs/101",
    description_sections: [{ key: "qualifications", title: "Qualifications", content: `${longSharedDescription}\n- Five years of platform experience`, lines: [] }],
  }),
  job: jobDetailRowFixture({
    id: 102, req_id: "REQ-B", title: "Staff Software Engineer", url: "https://example.test/jobs/102",
    description_sections: [{ key: "qualifications", title: "Qualifications", content: `${longSharedDescription}\n- Experience with platform systems`, lines: [] }],
  }),
  diff: {},
};

/** The one past verdict the Decided list holds. */
export const decidedPair = {
  link: duplicateProposalFixture({ id: 6, job_id: 100, prior_job_id: 99, relation: "duplicate", method: "title+embedding", status: "rejected", score: 0.972, gap_days: 0, decision: "different", reviewed_at: "2026-07-15T15:00:00Z" }),
  prior: jobDetailRowFixture({ id: 99, req_id: "REQ-OLD", title: "Staff Software Engineer, Platform", url: "https://example.test/jobs/99" }),
  job: jobDetailRowFixture({ id: 100, req_id: "REQ-NEW", title: "Staff Software Engineer, Payments", url: "https://example.test/jobs/100" }),
  diff: { title: { from: "Staff Software Engineer, Platform", to: "Staff Software Engineer, Payments" } },
};

/* The Duplicates screen's reads: the shell around it, one pair in the queue,
   one verdict in Decided, and no twins. Shared by `review.spec.ts` and the
   move-proof capture (`scripts/move-proof/`), so a style comparison drives the
   same screen the specs do. Every route answers reads only, so a write
   reaches the API guard. A spec that needs another answer routes its own
   after this: the most recent route answers first. */
export async function installReviewRoutes(page: Page) {
  await mockGet(page, "/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await mockGet(page, "/api/status", (route) => route.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
  await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
  await mockGet(page, "/api/twins/review?**", (route) =>
    route.fulfill({ json: { total: 0, limit: 50, offset: 0, items: [] } }),
  );
  await mockGet(page, "/api/lineage/review?**", (route) => {
    const history = new URL(route.request().url()).searchParams.get("status") === "reviewed";
    return route.fulfill({ json: history
      ? { total: 1, limit: 20, offset: 0, items: [decidedPair] }
      : { total: 1, limit: 50, offset: 0, items: [queuedPair] } });
  });
}

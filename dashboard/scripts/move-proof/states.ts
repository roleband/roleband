import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { duplicateProposalFixture, jobDetailFixture, jobDetailRowFixture, relationshipAssessmentFixture } from "../../src/test/fixtures";
import { mockGet } from "../../tests/ux/fixtures";
import { decidedPair, installReviewRoutes, queuedPair } from "../../tests/ux/reviewHarness";

/** One screen state the capture records: the routes it needs, the address it
 *  opens, and the steps that drive the screen into the state. `ready` waits on
 *  what a person sees (roles and text, never class names, since a move may
 *  change those) and returns once the state is on screen. */
export interface MoveProofState {
  name: string;
  path: string;
  routes: (page: Page) => Promise<void>;
  ready: (page: Page) => Promise<void>;
}

const descriptions = (page: Page) =>
  page.getByRole("region", { name: "Description comparison", exact: true });

const queueOpen = async (page: Page) => {
  await expect(descriptions(page)).toContainText("Five years of platform experience");
};

const emptyList = { total: 0, limit: 50, offset: 0, items: [] };

/* An auto-matched pair for "Paired automatically": a near-certain duplicate,
   so its row differs from the queue's in score and fields. */
const autoPair = {
  link: duplicateProposalFixture({ id: 8, job_id: 104, prior_job_id: 103, relation: "duplicate", score: 0.99, gap_days: 3, confidence: "auto" }),
  prior: jobDetailRowFixture({ id: 103, req_id: "REQ-C", title: "Product Designer", url: "https://example.test/jobs/103" }),
  job: jobDetailRowFixture({ id: 104, req_id: "REQ-D", title: "Product Designer", url: "https://example.test/jobs/104" }),
  diff: {},
};

/* The Duplicates screen (`features/review/`). */
const review: MoveProofState[] = [
  {
    name: "review-queue",
    path: "/review",
    routes: installReviewRoutes,
    ready: queueOpen,
  },
  {
    name: "review-queue-fields-shown",
    path: "/review",
    routes: installReviewRoutes,
    ready: async (page) => {
      await queueOpen(page);
      const ledger = page.getByRole("region", { name: "Side by side" });
      await ledger.getByRole("button", { name: "Show 12 identical fields" }).click();
      await expect(ledger.getByRole("row", { name: /Level\s*Same\s*Staff/ })).toBeVisible();
    },
  },
  {
    name: "review-queue-ai-opinion",
    path: "/review",
    routes: async (page) => {
      await installReviewRoutes(page);
      await page.route("/api/lineage/links/7/analyze", (route) => route.fulfill({
        json: relationshipAssessmentFixture(),
      }));
    },
    ready: async (page) => {
      await queueOpen(page);
      await page.getByRole("button", { name: "Ask AI" }).click();
      await expect(page.getByRole("region", { name: "AI opinion" })).toContainText("Likely the same role");
    },
  },
  {
    name: "review-paired",
    path: "/review",
    routes: async (page) => {
      await installReviewRoutes(page);
      await mockGet(page, "/api/lineage/review?**", (route) => {
        const query = new URL(route.request().url()).searchParams;
        if (query.get("status") === "reviewed") {
          return route.fulfill({ json: { total: 1, limit: 20, offset: 0, items: [decidedPair] } });
        }
        return route.fulfill({ json: query.get("confidence") === "auto"
          ? { total: 1, limit: 50, offset: 0, items: [autoPair] }
          : { total: 1, limit: 50, offset: 0, items: [queuedPair] } });
      });
    },
    ready: async (page) => {
      await queueOpen(page);
      await page.getByRole("tab", { name: /Paired automatically/ }).click();
      await expect(page.getByRole("region", { name: "Side by side" })).toContainText("Product Designer");
    },
  },
  {
    name: "review-decided",
    path: "/review",
    routes: installReviewRoutes,
    ready: async (page) => {
      await queueOpen(page);
      await page.getByRole("tab", { name: /Decided/ }).click();
      await expect(page.getByRole("region", { name: "Decided" })).toContainText("Staff Software Engineer, Platform");
    },
  },
  {
    name: "review-decided-open",
    path: "/review",
    routes: async (page) => {
      await installReviewRoutes(page);
      await mockGet(page, "/api/jobs/99", (route) => route.fulfill({
        json: jobDetailFixture({ id: 99, req_id: "REQ-OLD", title: "Staff Software Engineer, Platform", url: "https://example.test/jobs/99" }),
      }));
      await mockGet(page, "/api/jobs/100", (route) => route.fulfill({
        json: jobDetailFixture({ id: 100, req_id: "REQ-NEW", title: "Staff Software Engineer, Payments", url: "https://example.test/jobs/100" }),
      }));
    },
    ready: async (page) => {
      await queueOpen(page);
      await page.getByRole("tab", { name: /Decided/ }).click();
      const history = page.getByRole("region", { name: "Decided" });
      await history.getByRole("button", { name: /REQ-OLD/ }).click();
      await expect(history.getByRole("region", { name: "Change your decision" })).toBeVisible();
      await expect(history.getByRole("region", { name: "Side by side" })).toContainText("Staff Software Engineer, Payments");
    },
  },
  {
    name: "review-empty",
    path: "/review",
    routes: async (page) => {
      await installReviewRoutes(page);
      await mockGet(page, "/api/lineage/review?**", (route) =>
        route.fulfill({ json: new URL(route.request().url()).searchParams.get("status") === "reviewed"
          ? { total: 1, limit: 20, offset: 0, items: [decidedPair] }
          : emptyList }));
    },
    ready: async (page) => {
      await expect(page.getByText("Queue clear")).toBeVisible();
    },
  },
  {
    name: "review-none-found",
    path: "/review",
    routes: async (page) => {
      await installReviewRoutes(page);
      await mockGet(page, "/api/lineage/review?**", (route) => route.fulfill({ json: emptyList }));
    },
    ready: async (page) => {
      await expect(page.getByText("No duplicates found yet")).toBeVisible();
    },
  },
];

/** The state sets the capture knows, by name (`--states review`). */
export const STATE_SETS: Record<string, MoveProofState[]> = { review };

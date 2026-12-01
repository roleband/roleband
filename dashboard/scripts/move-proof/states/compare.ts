import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { jobFixture, jobListFixture } from "../../../src/test/fixtures";
import { msg } from "../../../src/test/msg";
import { installBoardRoutes } from "../../../tests/ux/boardHarness";
import { mockGet } from "../../../tests/ux/fixtures";
import type { MoveProofState } from "./state";

/* Three roles that agree on level and disagree on pay, place and age, so the
   comparison draws both a Same cell and tinted rows, and its descriptions
   open as columns (`features/compare/`). The roster beside the list's compare
   pill (`patterns/jobs/margin.css`) opens from the keyboard, which a capture
   keeps (a hover is lost when the pointer is parked). */
const SHARED = "Partner with engineering on the platform roadmap.";

const role = (id: number, title: string, company: string, own: string, facts: Partial<typeof jobFixture>) => ({
  ...jobFixture,
  id,
  company,
  req_id: `req-${id}`,
  title,
  url: `https://example.test/jobs/${id}`,
  description_text: `${SHARED}\n${own}`,
  ...facts,
});

const ROLES = [
  role(701, "Staff Product Manager, API", "openai", "Only here: own the public API surface.",
    { comp_low: 650000, comp_high: 820000, comp_median: 735000, locations: ["San Francisco, CA"], workplace_type: "hybrid", listed_days: 48 }),
  role(702, "Principal Engineer, Platform", "google", "Only here: run the ingest pipeline.",
    { comp_low: 228000, comp_high: 308000, comp_median: 268000, locations: ["Mountain View, CA"], workplace_type: "onsite", listed_days: 17 }),
  role(703, "Director, Payments", "amazon", "Only here: chair the payments council.",
    { comp_low: 256000, comp_high: 384000, comp_median: 320000, locations: ["Seattle, WA"], workplace_type: "remote", listed_days: 0 }),
];

const routes = async (page: Page) => {
  await installBoardRoutes(page);
  for (const job of ROLES) {
    await mockGet(page, `/api/jobs/${job.id}`, (route) => route.fulfill({ json: job }));
  }
  await mockGet(page, "/api/jobs?**", (route) =>
    route.fulfill({ json: { ...jobListFixture, total: ROLES.length, items: ROLES } }));
};

const select = async (page: Page, count: number) => {
  for (const job of ROLES.slice(0, count)) {
    await page.getByRole("article").filter({ hasText: job.title })
      .getByRole("button", { name: msg("jobs-compare") }).click();
  }
};

export const compare: MoveProofState[] = [
  {
    name: "compare-screen",
    path: "/",
    routes,
    ready: async (page) => {
      await expect(page.getByRole("article").filter({ hasText: ROLES[2].title })).toBeVisible();
      await select(page, 3);
      await page.goto("/compare");
      await expect(page.getByText("Comparing 3 roles")).toBeVisible();
      await expect(page.locator(".compare-grid .cmp-prose")).toHaveCount(3);
    },
  },
  {
    name: "compare-roster-reveal",
    path: "/",
    routes,
    ready: async (page) => {
      await expect(page.getByRole("article").filter({ hasText: ROLES[1].title })).toBeVisible();
      await select(page, 2);
      const pill = page.getByRole("button", { name: "2 in compare. Compare 2 roles" });
      await pill.focus();
      await page.keyboard.press("ArrowDown");
      await expect(page.getByRole("dialog", { name: "In compare" })).toContainText(ROLES[0].title);
      await page.waitForTimeout(1000);
    },
  },
];

import { expect } from "@playwright/test";
import { facetsFixture, historyFixture, jobListFixture, notificationsFixture, overviewFixture, statsFixture, statusFixture } from "../../../src/test/fixtures";
import { mockGet } from "../../../tests/ux/fixtures";
import { showAdvancedInsights } from "../../../tests/ux/insightsView";
import type { MoveProofState } from "./state";

/* Insights › Overview, with history enough to offer a window. */
export const statistics: MoveProofState[] = [
  {
    name: "statistics-overview",
    path: "/statistics/overview?window=90",
    routes: async (page) => {
      await showAdvancedInsights(page);
      await page.route("/api/profile", (route) => route.fulfill({ json: { profile: null, scope_configured: true } }));
      await page.route("/api/stats", (route) => route.fulfill({ json: statsFixture }));
      await page.route("/api/status", (route) => route.fulfill({ json: statusFixture }));
      await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
      await page.route("/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
      await page.route("/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
      await page.route("/api/statistics/overview**", (route) => route.fulfill({ json: overviewFixture }));
      /* History from long before the capture's fixed clock, so every window is offered. */
      await mockGet(page, "/api/statistics/history**", (route) => route.fulfill({
        json: { ...historyFixture, since: "2026-01-01T06:00:00Z", days: 200 },
      }));
    },
    ready: async (page) => {
      await expect(page.getByRole("button", { name: "90d" })).toHaveAttribute("aria-pressed", "true");
    },
  },
];

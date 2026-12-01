import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { notificationsFixture } from "../../../src/test/fixtures";
import { msg } from "../../../src/test/msg";
import { installBoardRoutes } from "../../../tests/ux/boardHarness";
import { mockGet } from "../../../tests/ux/fixtures";
import type { MoveProofState } from "./state";

/* A scan's notice opened onto its diagnostics
   (`features/notifications/diagnostics/`): the run's facts with their names,
   the error and drift blocks with their heads, and the per-source table with
   its column heads, row heads and status badges. */
const warning = {
  id: 11, created_at: "2026-07-14T14:08:35Z", priority: "normal", category: "sync_warning",
  title: "Sync completed with warnings", body: "Affected source: apple", job_id: null, company: null,
  run_id: 20, source_type: "run", read_at: "2026-07-14T15:00:00Z", dismissed_at: null,
  meta: { sync_state: "warning", diagnostics: {
    run_id: 20, run_status: "partial", started_at: "2026-07-14T14:00:00+00:00",
    finished_at: "2026-07-14T14:08:00+00:00", duration_seconds: 480,
    totals: { sources_ok: 1, sources_total: 3 },
    sources: [
      { source: "apple", scanned: 2442, kept: 389, new: 4, closed: 1, errors: [], drift_count: 1, duration_seconds: 244 },
      { source: "google", scanned: 553, kept: 191, new: 6, closed: 4, errors: [], drift_count: 0, duration_seconds: 61 },
      { source: "meta", scanned: 0, kept: 0, new: 0, closed: 0, errors: ["HTTP 503"], drift_count: 0, duration_seconds: 3 },
    ],
    drift: [{ source: "apple", message: "4 postings", context: { company: "acme" } }],
    errors: [{ source: "meta", error: "HTTP 503 from the careers API" }],
    notes: "One source answered 503 throughout.",
  } },
};

const routes = async (page: Page) => {
  await installBoardRoutes(page);
  await mockGet(page, "/api/notifications?**", (route) => route.fulfill({ json: {
    ...notificationsFixture, total: 1, unread_count: 0, high_unread_count: 0,
    category_counts: { sync_warning: 1 }, items: [warning],
  } }));
};

export const diagnostics: MoveProofState[] = [
  {
    name: "diagnostics-report",
    path: "/notifications",
    routes,
    ready: async (page) => {
      await page.getByRole("button", { name: msg("notifications-notification-row-show-details", { choice: "no" }) }).click();
      const details = page.getByRole("region", { name: msg("notifications-notification-row-details-for", { title: warning.title }) });
      await expect(details.getByRole("table")).toBeVisible();
      await expect(details.getByText("HTTP 503 from the careers API")).toBeVisible();
      /* The row's actions fade out once neither the pointer nor focus is on
         the row, and the click left both there. Take both away as the capture
         will, and let the fade end before it reads. */
      const viewport = page.viewportSize()!;
      await page.mouse.move(viewport.width - 1, viewport.height - 1);
      await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
      await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
      await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
    },
  },
];

import type { Page } from "@playwright/test";

/* A scan still collecting, as its notification row carries it: the progress
   block has no per-company roster, so the panel draws the phase, the bar and
   the four stat tiles. */
const liveScanRow = {
  id: 3, created_at: "2026-07-13T00:02:00Z", priority: "normal", category: "sync_started",
  title: "Scan started", body: "", job_id: null, company: null, run_id: 9,
  source_type: "run", read_at: "2026-07-13T01:00:00Z", dismissed_at: null,
  meta: {
    sync_state: "running",
    progress: {
      phase: "collecting", percent: 25, companies_total: 8, companies_collected: 4, companies_recorded: 0,
      companies_scraping: 4, companies_failed: 0, opportunities_detected: 312, opportunities_recorded: 0,
      opportunities_pending: 312,
    },
  },
};

/** The inbox holding only the live scan. */
export async function routeLiveScan(page: Page) {
  await page.route("/api/notifications?**", (route) => route.fulfill({ json: {
    total: 1, limit: 20, offset: 0, unread_count: 0, high_unread_count: 0,
    category_counts: { sync_started: 1 }, items: [liveScanRow],
  } }));
}

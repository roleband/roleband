import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { duplicateProposalFixture, jobDetailFixture, jobDetailRowFixture, relationshipAssessmentFixture } from "../../src/test/fixtures";
import { mockGet, viewChoices } from "../../tests/ux/fixtures";
import { decidedPair, installReviewRoutes, queuedPair } from "../../tests/ux/reviewHarness";
import { installSettingsRoutes, syncSchedule } from "../../tests/ux/settingsHarness";
import { installBoardRoutes, twoJobList } from "../../tests/ux/boardHarness";
import { companyList, scopeCatalog, scopePreview } from "../../tests/ux/scopeFixtures";
import { showAdvancedInsights } from "../../tests/ux/insightsView";
import {
  facetsFixture, historyFixture, jobListFixture, notificationsFixture, overviewFixture, picksStateFixture, statsFixture,
  statusFixture, usageStateFixture,
} from "../../src/test/fixtures";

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

/* Settings › Schedule (`features/settings/ScheduleSection`). Under the plan
   the dial's hub and the plan's settings show; with the plan off, the
   scheduler's policy strip. Each opens the sheet that holds the ledgers. */
const timerSchedule = { ...syncSchedule, plan: { ...syncSchedule.plan, enabled: false } };
const scheduleRegion = (page: Page) => page.getByRole("region", { name: "Schedule" });
const scheduleOpen = async (page: Page) => {
  await expect(scheduleRegion(page).getByRole("img", { name: /scan clock/i })).toBeVisible();
};
const openSheet = async (page: Page) => {
  await scheduleRegion(page).getByRole("button", { name: "Every company's scans" }).click();
  await expect(page.getByRole("dialog", { name: "Every company's scans" }).getByRole("table").first()).toBeVisible();
};
const timers = async (page: Page) => {
  await installSettingsRoutes(page);
  await mockGet(page, "/api/schedule?**", (route) => route.fulfill({ json: timerSchedule }));
};
const schedule: MoveProofState[] = [
  {
    name: "schedule-plan",
    path: "/settings/schedule",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await scheduleOpen(page);
      await expect(page.getByRole("complementary", { name: "When scans run" }).getByLabel("Full scan done by")).toBeVisible();
    },
  },
  {
    name: "schedule-plan-sheet",
    path: "/settings/schedule",
    routes: installSettingsRoutes,
    ready: async (page) => {
      await scheduleOpen(page);
      await openSheet(page);
    },
  },
  {
    name: "schedule-timers",
    path: "/settings/schedule",
    routes: timers,
    ready: async (page) => {
      await scheduleOpen(page);
      await expect(scheduleRegion(page).getByRole("group", { name: "Scheduler policy" })).toBeVisible();
    },
  },
  {
    name: "schedule-timers-sheet",
    path: "/settings/schedule",
    routes: timers,
    ready: async (page) => {
      await scheduleOpen(page);
      await openSheet(page);
    },
  },
];

/* Insights › Overview, with history enough to offer a window. */
const statistics: MoveProofState[] = [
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

/* Profile › Direction, the walk (`features/scope/walk/`), with the routes
   profile.spec.ts answers. */
const installProfileRoutes = async (page: Page) => {
  await viewChoices(page);
  await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: picksStateFixture() }));
  await mockGet(page, "/api/companies/names", (route) => route.fulfill({ json: { names: {} } }));
  await mockGet(page, "/api/compare-selection**", (route) => route.fulfill({ json: { job_ids: [] } }));
  await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language: "en", region: null } }));
  await mockGet(page, "/api/usage", (route) => route.fulfill({ json: usageStateFixture("declined") }));
  await mockGet(page, "/api/scope/rules", (route) => route.fulfill({ json: { rules: [] } }));
  await mockGet(page, "/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await mockGet(page, "/api/status", (route) => route.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/companies/directory/status", (route) => route.fulfill({ json: {
    size: 0, following: false, since: null, checked: 0, to_check: 0, with_roles: 0, waiting_for_power: false,
  } }));
  await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
  await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
  await mockGet(page, "/api/scope/catalog", (route) => route.fulfill({ json: scopeCatalog }));
  await page.route("/api/scope/preview", (route) => route.fulfill({ json: scopePreview }));
  await mockGet(page, "/api/scope/places?**", (route) => route.fulfill({ json: { places: [], unions: [] } }));
  await mockGet(page, "/api/profile", (route) => route.fulfill({ json: { profile: null, scope_configured: true } }));
  await mockGet(page, "/api/profile/suggestions", (route) => route.fulfill({ json: { suggestions: [] } }));
  await mockGet(page, "/api/profile/pay-floor", (route) => route.fulfill({ json: { pay_floor: null } }));
  await mockGet(page, "/api/companies", (route) => route.fulfill({ json: companyList }));
};
const walkLists = (page: Page) => page.getByRole("group", { name: "Choose a list, then tick what goes in it" });
const openWorld = async (page: Page) => {
  await page.getByRole("tablist", { name: "Steps" }).getByRole("tab", { name: "World", exact: true }).click();
  await expect(walkLists(page)).toBeVisible();
};
const walk: MoveProofState[] = [
  {
    name: "walk-world",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: openWorld,
  },
  {
    /* A tick in "Not interested in", read from the other list: its card
       carries the tag that names the list it is in. */
    name: "walk-world-other-list",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: async (page) => {
      await openWorld(page);
      await walkLists(page).getByRole("radio", { name: "Not interested in" }).check();
      await page.getByRole("group", { name: "Not interested in" }).getByLabel("Logistics & Fulfillment").check();
      await walkLists(page).getByRole("radio", { name: "Interested in", exact: true }).check();
      await expect(page.locator(".walk-cards .select-card.is-other").first()).toBeVisible();
    },
  },
];

/* The Radar with a search the server read as filters. */
const radar: MoveProofState[] = [
  {
    name: "radar-interpreted",
    path: "/",
    routes: async (page) => {
      await installBoardRoutes(page);
      await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: {
        ...twoJobList,
        parsed: {
          company: ["google"], level_band: ["staff"], family: [], workplace_type: [], location_group: [],
          comp_min: null, comp_max: null, remainder: "",
        },
      } }));
    },
    ready: async (page) => {
      await expect(page.getByRole("group", { name: "Interpreted filters" })).toBeVisible();
    },
  },
];

/** The state sets the capture knows, by name (`--states review`). */
export const STATE_SETS: Record<string, MoveProofState[]> = { review, schedule, statistics, walk, radar };

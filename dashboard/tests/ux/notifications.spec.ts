import { installJobDetailRoutes } from "./boardHarness";
import { msg } from "../../src/test/msg";
import { routeLiveScan } from "./syncProgressFixtures";
import { expect, mockGet, test } from "./fixtures";
import { detail } from "./boardHarness";
import { installSettingsRoutes } from "./settingsHarness";
import { installTopPicksRoutes } from "./topPicksHarness";
import { expectMeasuredToolbar } from "./measuredToolbar";
import type { Locator, Page } from "@playwright/test";
import { facetsFixture, jobFixture, jobListFixture, statsFixture, statusFixture } from "../../src/test/fixtures";

// The notification lenses (status, priority, category) live in the query
// string, so a filtered inbox is shareable and survives reload. These specs
// pin that the URL drives the fetch and the controls, and that an unknown
// value falls back. The register stands beside the list at rail widths
// (>= 1360, ui/FilterRail RAIL_QUERY) and folds into the toolbar's Filters
// panel below them — the desktop project runs at rail width, the mobile
// project exercises the folded home.

const items = [
  {
    id: 1, created_at: "2026-07-13T00:00:00Z", priority: "high", category: "sync_failed",
    title: "Scan failed", body: "Apple adapter error", job_id: null, company: null, run_id: 7,
    source_type: "run", read_at: null, dismissed_at: null, meta: {},
  },
  {
    // A job-linked notification carries the company slug (already read, so the
    // click doesn't need a mark-read round-trip).
    id: 2, created_at: "2026-07-13T00:01:00Z", priority: "high", category: "high_comp_match",
    title: "High comp match at OpenAI", body: "Staff PM", job_id: 101, company: "openai", run_id: 1,
    source_type: "event", read_at: "2026-07-13T01:00:00Z", dismissed_at: null, meta: {},
  },
];
const notifList = {
  total: 2, limit: 20, offset: 0, unread_count: 2, high_unread_count: 1,
  category_counts: { sync_failed: 1, high_comp_match: 1 }, items,
};

/** The register's home: the rail at desktop, the toolbar's panel on mobile. */
async function openFilters(page: Page, isMobile: boolean) {
  if (isMobile) await page.getByRole("button", { name: /^Filters/ }).click();
  return page.locator(".notif-filters");
}

// Route notifications with a per-test URL sink so assertions can inspect the query.
async function routeNotifications(page: Page, sink?: string[]) {
  await page.route("/api/notifications?**", (route) => {
    sink?.push(route.request().url());
    return route.fulfill({ json: notifList });
  });
}

test.beforeEach(async ({ page, isMobile }) => {
  await installJobDetailRoutes(page);
  await page.route("/api/profile", (route) => route.fulfill({ json: {
    profile: null, scope_configured: true,
  } }));
  if (!isMobile) await page.setViewportSize({ width: 1600, height: 900 });
  await page.route("/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await page.route("/api/status", (route) => route.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: jobFixture }));
  await page.route("/api/jobs/*/similar**", (route) => route.fulfill({ json: { scope: "cross", items: [] } }));
  await page.route("/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
});

test("notification toolbar measurements track CSS-only reflow in both themes", async ({ page }) => {
  await routeNotifications(page);
  for (const theme of ["light", "dark"]) {
    await page.goto("/notifications");
    await expect(page.getByRole("searchbox", { name: "Search notifications" })).toBeVisible();
    await page.locator("html").evaluate((node, value) => node.setAttribute("data-theme", value), theme);
    await expectMeasuredToolbar(page, ".notif-center", ".notif-toolbar", "--notif-toolbar-h");
  }
});

test("a deep link applies the status and category filters", async ({ page, isMobile }) => {
  const requests: string[] = [];
  await routeNotifications(page, requests);

  await page.goto("/notifications?status=unread&category=sync_failed");

  // The fetch carried both filters (a filter the UI ignored would be silently wrong).
  await expect
    .poll(() =>
      requests.some((u) => {
        const p = new URL(u).searchParams;
        return p.get("status") === "unread" && p.get("category") === "sync_failed";
      }),
    )
    .toBe(true);

  // ...and the controls reflect them. Scope to the register: a notification row
  // in the list can share the "Scan failed" text. The status switch is a
  // ui/Segmented (`aria-pressed`, the one announced convention) and a category
  // is a checkbox row in its facet group, shown at rest because it is chosen.
  const filters = await openFilters(page, isMobile);
  await expect(filters.locator(".notif-status").getByRole("button", { name: "Unread" })).toHaveAttribute("aria-pressed", "true");
  await expect(filters.getByRole("checkbox", { name: "Scan failed", exact: true })).toBeChecked();
  await expect(filters.getByRole("button", { name: "Scans · 1" })).toBeVisible();
});

test("a priority lens and several categories travel in the URL", async ({ page, isMobile }) => {
  const requests: string[] = [];
  await routeNotifications(page, requests);
  await page.goto("/notifications?priority=high&category=sync_failed&category=daily_digest");
  await expect
    .poll(() =>
      requests.some((u) => {
        const p = new URL(u).searchParams;
        return p.get("priority") === "high" && p.getAll("category").join(",") === "sync_failed,daily_digest";
      }),
    )
    .toBe(true);
  const filters = await openFilters(page, isMobile);
  await expect(filters.locator(".notif-priority").getByRole("button", { name: "High" })).toHaveAttribute("aria-pressed", "true");
  await expect(filters.getByRole("checkbox", { name: "For you", exact: true })).toBeChecked();
});

test("toggling a filter writes it into the URL", async ({ page, isMobile }) => {
  await routeNotifications(page);
  await page.goto("/notifications");
  await expect(page).toHaveURL(/\/notifications$/);

  const filters = await openFilters(page, isMobile);
  await filters.locator(".notif-status").getByRole("button", { name: "Unread" }).click();
  await expect(page).toHaveURL(/status=unread/);

  // A group at rest is one headline; open it to reach an unchosen row.
  await filters.getByRole("button", { name: "Scans", exact: true }).click();
  await filters.getByRole("checkbox", { name: "Scan failed", exact: true }).click();
  await expect(page).toHaveURL(/category=sync_failed/);

  // Reset all takes every lens back in one step. It lives in the toolbar band,
  // not inside the register — the Board's placement, so the same words mean
  // the same scope on both screens. On mobile the panel
  // is covering it, so close the panel first.
  if (isMobile) await page.keyboard.press("Escape");
  await page.locator(".notif-toolbar").getByRole("button", { name: "Reset all" }).click();
  await expect(page).toHaveURL(/\/notifications$/);
});

/* A query narrows the list but is not a filter, so it survives Reset all and
 * never reaches the folded opener's count: the Board's `q: queryContext`,
 * stated once. */
test("Reset all clears the lenses and leaves the query standing", async ({ page }) => {
  const requests: string[] = [];
  await routeNotifications(page, requests);
  await page.goto("/notifications?status=unread&category=sync_failed");
  await page.getByRole("searchbox", { name: "Search notifications" }).fill("openai");
  await expect.poll(() => new URL(requests[requests.length - 1]).searchParams.get("q")).toBe("openai");

  await page.locator(".notif-toolbar").getByRole("button", { name: "Reset all" }).click();
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(page.getByRole("searchbox", { name: "Search notifications" })).toHaveValue("openai");
  await expect
    .poll(() => {
      const p = new URL(requests[requests.length - 1]).searchParams;
      return `${p.get("q")}@${p.get("status")}@${p.getAll("category").length}`;
    })
    .toBe("openai@all@0");
  // A query alone is not an active filter, so the undo is gone and the folded
  // opener wears no count.
  await expect(page.locator(".notif-toolbar").getByRole("button", { name: "Reset all" })).toHaveCount(0);
});

test("filters survive a reload", async ({ page, isMobile }) => {
  await routeNotifications(page);
  await page.goto("/notifications?status=unread&category=sync_failed");
  let filters = await openFilters(page, isMobile);
  await expect(filters.locator(".notif-status").getByRole("button", { name: "Unread" })).toHaveAttribute("aria-pressed", "true");

  await page.reload();
  await expect(page).toHaveURL(/status=unread/);
  filters = await openFilters(page, isMobile);
  await expect(filters.getByRole("checkbox", { name: "Scan failed", exact: true })).toBeChecked();
});

/* Filter memory. The address carries these lenses through a RELOAD, but not
   through a visit by the nav rail or the bell, which lands on a bare
   `/notifications`. The same mechanism the Board's
   register uses, on a screen whose filters live in the query string
   (routing/useRememberedParams). */
test("the lenses come back on a bare address, and a reset comes back too", async ({
  page, isMobile,
}) => {
  const requests: string[] = [];
  await routeNotifications(page, requests);
  const sent = () => new URL(requests[requests.length - 1]).searchParams;
  await page.goto("/notifications");
  const filters = await openFilters(page, isMobile);
  await filters.locator(".notif-status").getByRole("button", { name: "Unread" }).click();
  await filters.getByRole("button", { name: "Scans", exact: true }).click();
  await filters.getByRole("checkbox", { name: "Scan failed", exact: true }).click();
  await expect(page).toHaveURL(/category=sync_failed/);
  /* Wait for the LIST to carry it, not just the address. The URL moves with
     the history entry; the screen has not finished the render that records
     the choice until the request for it goes out, and `goto` an instant later
     would tear the page down in between. */
  await expect.poll(() => sent().getAll("category")).toEqual(["sync_failed"]);
  if (isMobile) await page.keyboard.press("Escape");

  // Away, and back the way the bell brings you: no query at all.
  await page.goto("/");
  await page.goto("/notifications");
  await expect(page).toHaveURL(/status=unread/);
  await expect(page).toHaveURL(/category=sync_failed/);
  await expect
    .poll(() => new URL(requests[requests.length - 1]).searchParams.get("status"))
    .toBe("unread");
  // And the group the reader opened is open, which is the other half. Its
  // head wears the count now, so match the name by its stem.
  const back = await openFilters(page, isMobile);
  await expect(back.getByRole("button", { name: /^Scans/ }))
    .toHaveAttribute("aria-expanded", "true");
  if (isMobile) await page.keyboard.press("Escape");

  // Reset all is a choice too: come back and the inbox is still unfiltered.
  await page.locator(".notif-toolbar").getByRole("button", { name: "Reset all" }).click();
  await expect(page).toHaveURL(/\/notifications$/);
  await expect.poll(() => `${sent().get("status")}@${sent().getAll("category").length}`).toBe("all@0");
  await page.goto("/");
  await page.goto("/notifications");
  await expect(page).toHaveURL(/\/notifications$/);
});

test("a link that names a lens outranks what was remembered", async ({ page, isMobile }) => {
  const requests: string[] = [];
  await routeNotifications(page, requests);
  await page.goto("/notifications");
  const filters = await openFilters(page, isMobile);
  await filters.locator(".notif-status").getByRole("button", { name: "Unread" }).click();
  await expect(page).toHaveURL(/status=unread/);
  await expect
    .poll(() => new URL(requests[requests.length - 1]).searchParams.get("status"))
    .toBe("unread");
  if (isMobile) await page.keyboard.press("Escape");

  // An address that speaks for itself is a choice made just now; memory is one
  // made last night, and it does not get merged in beside it.
  await page.goto("/notifications?priority=high");
  await expect(page).toHaveURL(/priority=high/);
  await expect(page).not.toHaveURL(/status=unread/);
});

test("the verb is a ghost at the toolbar end and its toast undoes it", async ({ page }) => {
  await routeNotifications(page);
  let unreadPosted: unknown = null;
  // `undoable` gates the Undo action: above the server's bulk-unread bound the
  // ids come back empty and no Undo is offered, because a partial restore
  // reported as success is worse than none.
  await page.route("/api/notifications/read_all", (route) =>
    route.fulfill({ json: { updated: 2, undoable: true, ids: [1, 2] } }));
  await page.route("/api/notifications/unread", (route) => {
    unreadPosted = route.request().postDataJSON();
    return route.fulfill({ json: { updated: 2 } });
  });
  await page.goto("/notifications");

  const verb = page.getByRole("button", { name: "Mark all read" });
  await expect(verb).toBeVisible();
  await expect(verb).toHaveClass(/ui-btn-ghost/);
  await expect(page.locator(".page-hero").getByRole("button")).toHaveCount(0);
  // The screen carries no count line at all: the bar is search, filters, verb.
  await expect(page.locator(".notif-toolbar .results-count")).toHaveCount(0);
  // A COUNT, which is what "no count line" means — not the bare word. Rows carry
  // an sr-only "unread" for assistive tech, and matching the bare
  // word here would forbid that too, which is a different claim than this one.
  await expect(page.getByText(/\d+\s*(unread|high priority)/)).toHaveCount(0);

  await verb.click();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect.poll(() => unreadPosted).toEqual({ ids: [1, 2] });
});

test("search asks the server and the pager walks the offset", async ({ page }) => {
  const requests: string[] = [];
  await page.route("/api/notifications?**", (route) => {
    const url = new URL(route.request().url());
    requests.push(url.toString());
    const offset = Number(url.searchParams.get("offset") ?? 0);
    return route.fulfill({ json: { ...notifList, total: 45, offset } });
  });
  await page.goto("/notifications");
  const pages = page.getByRole("navigation", { name: msg("shared-pager-label") });
  await expect(pages.locator("[aria-current=page]")).toHaveText("1");
  await expect(pages.getByRole("button", { name: msg("shared-pager-page", { page: 3 }) })).toBeVisible();

  await pages.getByRole("button", { name: msg("shared-pager-page", { page: 2 }) }).click();
  await expect(pages.locator("[aria-current=page]")).toHaveText("2");
  await expect.poll(() => new URL(requests[requests.length - 1]).searchParams.get("offset")).toBe("20");

  await page.getByRole("searchbox", { name: "Search notifications" }).fill("google");
  await expect.poll(() => {
    const p = new URL(requests[requests.length - 1]).searchParams;
    return `${p.get("q")}@${p.get("offset")}`;
  }).toBe("google@0");
  await expect(pages.locator("[aria-current=page]")).toHaveText("1");
});

test("an unknown status falls back to All", async ({ page, isMobile }) => {
  await routeNotifications(page);
  await page.goto("/notifications?status=bogus");

  const statusSeg = (await openFilters(page, isMobile)).locator(".notif-status");
  await expect(statusSeg.getByRole("button", { name: "All" })).toHaveAttribute("aria-pressed", "true");
  await expect(statusSeg.getByRole("button", { name: "Unread" })).toHaveAttribute("aria-pressed", "false");
});

test("clicking a job notification opens the company-scoped position URL", async ({ page }) => {
  await routeNotifications(page);
  await page.goto("/notifications");

  // The notification carries the job's company, so the click lands on the nested
  // position URL rather than a bare /job/:id.
  await page.getByRole("button", { name: /High comp match at OpenAI/ }).click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page)).toBeVisible();
});

// A top pick opens its own posting in full, over Top picks: closing the posting
// lands where the pick's reasons are, and Back again returns to the feed. The
// click is the row's own, so it works from the feed as it would from the bell.
test("a top pick's notification opens its posting over Top picks", async ({ page }) => {
  await installTopPicksRoutes(page);
  const pick = {
    id: 3, created_at: "2026-11-26T09:00:00Z", priority: "high", category: "top_pick",
    title: "New top pick at OpenAI", body: "Staff PM", job_id: 101, company: "openai", run_id: null,
    source_type: "pick", read_at: "2026-11-26T09:30:00Z", dismissed_at: null, meta: {},
  };
  await mockGet(page, "/api/notifications?**", (route) =>
    route.fulfill({ json: { ...notifList, total: 1, items: [pick], category_counts: { top_pick: 1 } } }),
  );
  await page.goto("/notifications");

  await page.getByRole("button", { name: /New top pick at OpenAI/ }).click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page)).toBeVisible();

  await detail(page).getByRole("button", { name: msg("role-job-detail-back-2") }).click();
  await expect(page).toHaveURL(/\/top-picks$/);
  await expect(detail(page)).toHaveCount(0);
  await expect(page.getByText("Staff Product Manager, API")).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(page.getByRole("button", { name: /New top pick at OpenAI/ })).toBeVisible();
});

// Marking read is incidental to opening. An UNREAD role whose read POST never
// answers still opens at once; the click never waits on the write.
test("an unread job notification opens even while its read mark never answers", async ({ page }) => {
  const unread = { ...items[1], read_at: null };
  await page.route("/api/notifications?**", (route) =>
    route.fulfill({ json: { ...notifList, items: [items[0], unread] } }),
  );
  const pending: unknown[] = [];
  await page.route("/api/notifications/2/read", (route) => {
    pending.push(route); // never fulfilled: the write hangs
  });
  await page.goto("/notifications");

  await page.getByRole("button", { name: /High comp match at OpenAI/ }).click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page)).toBeVisible();
  expect(pending).toHaveLength(1);
});

// The panel cannot rely on a translucent ground plus backdrop-filter to stay
// readable. It lives inside `.topbar`, which has a backdrop-filter of its own
// and therefore forms a backdrop root, so a blur never reaches the page
// behind the panel: content would show through sharp and the texts collide.
test("the notifications panel is opaque enough to read over page content", async ({ page, isMobile }) => {
  test.skip(isMobile, "the bell lives in the desktop topbar");
  await installSettingsRoutes(page);
  await routeNotifications(page);
  await page.goto("/settings/companies");
  await page.getByRole("button", { name: "Notifications" }).click();

  const panel = page.locator(".notif-popover");
  await expect(panel).toBeVisible();

  const alpha = await panel.evaluate((el) => {
    const bg = getComputedStyle(el).backgroundColor;
    const parts = bg.match(/[\d.]+/g)!.map(Number);
    return parts.length > 3 ? parts[3] : 1;
  });
  expect(alpha).toBe(1);
});

test("View all sits in the panel's foot, clear of the panel's edges", async ({ page, isMobile }) => {
  /* The button carries its own edge. Stretched to the panel's sides with no
     inset, that edge runs along the panel's and its corners sit inside the
     panel's rounder ones. The foot is a band like the head: a hairline above,
     the head's side inset around the button. */
  test.skip(isMobile, "the bell lives in the desktop topbar");
  await installSettingsRoutes(page);
  await mockGet(page, "/api/notifications?**", (route) => route.fulfill({ json: notifList }));
  await page.goto("/settings/companies");
  await page.getByRole("button", { name: "Notifications" }).click();

  const panel = page.locator(".notif-popover .ui-popover-inner");
  const viewAll = page.getByRole("button", { name: "View all" });
  await expect(viewAll).toBeVisible();
  // The panel opens with a small scale-in: a box read mid-scale is short by a fraction of a pixel.
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  const outer = (await panel.boundingBox())!;
  const inner = (await viewAll.boundingBox())!;
  const headInset = await page.locator(".notif-popover-head").evaluate((el) => parseFloat(getComputedStyle(el).paddingLeft));
  expect(inner.x - outer.x, "left inset").toBeGreaterThanOrEqual(headInset);
  expect(outer.x + outer.width - (inner.x + inner.width), "right inset").toBeGreaterThanOrEqual(headInset);
  expect(outer.y + outer.height - (inner.y + inner.height), "bottom inset").toBeGreaterThanOrEqual(8);
});


/* The folded register is patterns/FilterSurface over ui/Overlay on every
 * screen, so the panel closes by Escape, and a viewport that grows into rail
 * mode and shrinks again does not find the panel open when nobody asked
 * for it. */
test("the folded filter panel closes by Escape, and does not survive a trip through rail mode", async ({ page, isMobile }) => {
  // A touch tap does not focus a button, so focus-return is a pointer-and-
  // keyboard contract; and the trip through rail mode is a desktop resize.
  test.skip(isMobile, "desktop pointer + keyboard contract");
  await routeNotifications(page);
  await page.setViewportSize({ width: 1200, height: 800 });
  await page.goto("/notifications");
  const opener = page.getByRole("button", { name: /^Filters/ });
  await opener.click();
  const panel = page.getByRole("dialog", { name: "Filters" });
  await expect(panel).toBeVisible();
  await expect(panel).toHaveAttribute("aria-modal", "true");

  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(opener).toBeFocused();

  await opener.click();
  await expect(panel).toBeVisible();
  await page.setViewportSize({ width: 1400, height: 800 });
  await expect(page.getByRole("complementary", { name: "Filters" })).toBeVisible();
  await expect(panel).toHaveCount(0);
  await page.setViewportSize({ width: 1200, height: 800 });
  await expect(opener).toBeVisible();
  await expect(panel).toHaveCount(0);
  await expect(opener).toHaveAttribute("aria-expanded", "false");
});

// A followed company's careers page gone from its address: Hex moved to
// another careers platform. The notice is where the person answers, so
// it finds the new page, moves the company there on one click, and is gone.
test("a careers page gone from its address is found and moved to from its notice", async ({ page }) => {
  const gone = {
    id: 9, created_at: "2026-10-04T16:06:01Z", priority: "normal", category: "coverage",
    title: "Careers page gone: Hex Technologies · 2 days",
    body: "Its careers page is no longer at its last address.",
    job_id: null, company: null, run_id: null, source_type: "binding", read_at: null, dismissed_at: null,
    meta: { company: "hex-technologies", display: "Hex Technologies", cause: "board_missing", held_open: 3 },
  };
  let moved = false;
  let putBody: unknown = null;
  await page.route("/api/notifications?**", (route) => route.fulfill({ json: {
    total: moved ? 0 : 1, limit: 20, offset: 0, unread_count: moved ? 0 : 1, high_unread_count: 0,
    category_counts: moved ? {} : { coverage: 1 }, items: moved ? [] : [gone],
  } }));
  await page.route("/api/companies/hex-technologies/board/find", (route) => route.fulfill({ json: {
    candidate: { adapter: "ashby", board_token: "hex", board_region: null, roles: 36, shared: 30, found_by: "name" },
  } }));
  await page.route("/api/companies/hex-technologies/board", (route) => {
    putBody = route.request().postDataJSON();
    moved = true;
    return route.fulfill({ json: {
      slug: "hex-technologies", display: "Hex Technologies", adapter: "ashby", board_token: "hex",
      careers_url: null, status: "active", enabled: true, visible: true, source: "directory-set",
      builtin: false, job_count: 3, role_catalog_status: "pending", role_catalog_scanned_at: null,
      role_catalog_error: null,
    } });
  });
  await page.goto("/notifications");

  const answers = page.getByRole("group", { name: "Careers page: Hex Technologies" });
  await answers.getByRole("button", { name: "Find new careers page" }).click();
  await expect(answers.getByText(
    "Found it: 36 roles, 30 of them seen at Hex Technologies before.",
  )).toBeVisible();
  await answers.getByRole("button", { name: "Use this careers page" }).click();

  await expect.poll(() => putBody).toEqual({ adapter: "ashby", board_token: "hex", board_region: null });
  await expect(page.getByText("Now scanning the new careers page of Hex Technologies")).toBeVisible();
  await expect(page.getByText("Careers page gone: Hex Technologies · 2 days")).toHaveCount(0);
});

/* A running scan's row opens onto its progress: the phase name over the bar and
   a name under each count. They are small uppercase labels that name a value,
   so they wear the shared label type, and the counts beside them do not. */
test("a running scan's details name the phase and each count in the small label type, and the counts keep their own", async ({ page }) => {
  await routeLiveScan(page);
  await page.goto("/notifications");
  await page.getByRole("button", { name: msg("notifications-notification-row-show-details", { choice: "no" }) }).click();

  const details = page.getByRole("region", { name: msg("notifications-notification-row-details-for", { title: "Scan started" }) });
  const style = (locator: Locator) => locator.evaluate((el) => {
    const css = getComputedStyle(el);
    return { transform: css.textTransform, family: css.fontFamily, size: css.fontSize };
  });

  const phase = details.getByText(msg("notifications-model-scanning-companies"), { exact: true });
  await expect(phase).toBeVisible();
  const labels = [
    phase,
    details.getByText(msg("notifications-sync-progress-panel-companies-scanned"), { exact: true }),
    details.getByText(msg("notifications-sync-progress-panel-still-scraping"), { exact: true }),
    details.getByText(msg("notifications-sync-progress-panel-roles-found"), { exact: true }),
    details.getByText(msg("notifications-sync-progress-panel-recorded"), { exact: true }),
  ];
  // A bare eyebrow, the shared label type the panel's names must match.
  const reference = await details.evaluate((el) => {
    const probe = el.appendChild(document.createElement("span"));
    probe.className = "eyebrow";
    const css = getComputedStyle(probe);
    const type = { transform: css.textTransform, family: css.fontFamily, size: css.fontSize };
    probe.remove();
    return type;
  });
  for (const label of labels) {
    await expect(label).toBeVisible();
    const drawn = await style(label);
    expect(drawn.transform).toBe("uppercase");
    expect(drawn.family).toBe(reference.family);
    expect(drawn.size).toBe(reference.size);
  }

  // The figure above a name is the tile's other child, in its own type: the
  // name holds no number.
  const rolesFound = labels[3];
  const tile = details.locator(".sync-stat").filter({ hasText: msg("notifications-sync-progress-panel-roles-found") });
  await expect(tile.locator(".sync-stat-value")).toHaveText("312");
  expect((await style(tile.locator(".sync-stat-value"))).transform).toBe("none");
  await expect(rolesFound).not.toContainText("312");
});

test("a drag across a scan's diagnostics copies the report with its heads", async ({ page, isMobile }) => {
  /* People paste this report into a bug report or a support message. Its
     heads (Run, Status, the block names, the table's column heads) are what
     make "#20 ok 8m 0s" mean something, and in Chromium a drag that starts on
     unselectable text selects nothing at all, so the heads stay selectable
     on the shared label (docs/ui.md, "Text selection"). */
  test.skip(isMobile, "a pointer drag; the desktop project covers it");
  const warning = {
    id: 11, created_at: "2026-07-14T14:08:35Z", priority: "normal", category: "sync_warning",
    title: "Sync completed with warnings", body: "Affected source: apple", job_id: null, company: null,
    run_id: 20, source_type: "run", read_at: "2026-07-14T15:00:00Z", dismissed_at: null,
    meta: { sync_state: "warning", diagnostics: {
      run_id: 20, run_status: "ok", started_at: "2026-07-14T14:00:00+00:00",
      finished_at: "2026-07-14T14:08:00+00:00", duration_seconds: 480,
      totals: { sources_ok: 1, sources_total: 2 },
      sources: [
        { source: "apple", scanned: 2442, kept: 389, new: 4, closed: 1, errors: [], drift_count: 1, duration_seconds: 244 },
        { source: "google", scanned: 553, kept: 191, new: 6, closed: 4, errors: [], drift_count: 0, duration_seconds: 61 },
      ],
      drift: [{ source: "apple", message: "4 postings", context: { company: "acme" } }],
      errors: [], notes: null,
    } },
  };
  await mockGet(page, "/api/notifications?**", (route) => route.fulfill({ json: {
    ...notifList, total: 1, unread_count: 0, high_unread_count: 0, category_counts: { sync_warning: 1 }, items: [warning],
  } }));
  await page.goto("/notifications");
  await page.getByRole("button", { name: msg("notifications-notification-row-show-details", { choice: "no" }) }).click();
  const details = page.getByRole("region", { name: msg("notifications-notification-row-details-for", { title: warning.title }) });
  const table = details.getByRole("table");
  await expect(table).toBeVisible();
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));

  /* A point on an element's own text, not the empty space around it. */
  const onText = (target: Locator, edge: "start" | "end") => target.evaluate((element, at) => {
    const range = document.createRange();
    range.selectNodeContents(element);
    const rects = [...range.getClientRects()];
    const rect = at === "start" ? rects[0] : rects[rects.length - 1];
    return { x: at === "start" ? rect.left + 2 : rect.right - 1, y: rect.top + rect.height / 2 };
  }, edge);
  const from = await onText(details.getByText(msg("notifications-notif-diagnostics-run"), { exact: true }), "start");
  const to = await onText(table.getByRole("row").last().getByText(msg("notifications-notif-diagnostics-ok"), { exact: true }), "end");
  await page.evaluate(() => window.getSelection()?.removeAllRanges());
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 12 });
  const copied = (await page.evaluate(() => window.getSelection()?.toString() ?? "")).replace(/\s+/g, " ").trim();
  await page.mouse.up();

  // Labels are uppercased by CSS, and a copy carries that case.
  expect(copied).toMatch(/^Run #20 Status ok Duration 8m 0s Sources OK 1\/2 /i);
  expect(copied).toMatch(/\bDrift alerts \(1\) apple 4 postings company=acme\b/i);
  expect(copied).toMatch(/\bPer-source Source Scanned Kept New Closed Took Status apple 2442 389 4 1 4m 4s 1 drift\b/i);
  expect(copied).toMatch(/\bgoogle 553 191 6 4 1m 1s ok$/i);
});

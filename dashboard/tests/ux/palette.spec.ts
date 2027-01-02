import { installJobDetailRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test } from "./fixtures";
import type { Locator, Page } from "@playwright/test";
import { detail } from "./boardHarness";
import {
  applicationCardFixture,
  facetsFixture,
  jobFixture,
  jobListFixture,
  notificationsFixture,
  historyFixture, overviewFixture,
  statsFixture,
  statusFixture,
  stepFixture,
  syncStartedFixture,
} from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { edgesWhileGrowing, offWholePixels, WHOLE } from "./geometry";
import { expectOnTop, pointAndClick } from "./paint";

const emptyDemand = {
  open_total: 0, new: 0, closed: 0, companies: [], regions: [], unplaced: 0, employer_dated_share: null,
};
const velocityFixture = {
  days: 30,
  since: null,
  kpis: {
    open_total: 12, opened: 5, closed: 1,
    median_days_open: 20, median_observed_listing_duration_days: null, closed_sample: 1,
  },
  aging: [{ lo: 0, hi: 30, label: "0–30d", count: 8 }],
  by_company: [
    { company: "google", open: 6, opened: 3, closed: 1, median_days_open: 18, median_observed_listing_duration_days: null },
  ],
};

test.beforeEach(async ({ page }) => {
  await installJobDetailRoutes(page);
  await page.route("/api/profile", (route) => route.fulfill({ json: {
    profile: null, scope_configured: true,
  } }));
  await page.route("/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await page.route("/api/status", (route) => route.fulfill({ json: statusFixture }));
  await page.route("/api/sync", (route) => route.fulfill({ json: syncStartedFixture }));
  await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
  await page.route("/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
  await page.route("/api/demand", (route) => route.fulfill({ json: emptyDemand }));
  await page.route("/api/statistics/overview**", (route) => route.fulfill({ json: overviewFixture }));
  await mockGet(page, "/api/statistics/history**", (route) => route.fulfill({ json: historyFixture }));
  await page.route("/api/statistics/velocity**", (route) => route.fulfill({ json: velocityFixture }));
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: jobFixture }));
  await page.route("/api/jobs/*/similar**", (route) => route.fulfill({ json: { scope: "cross", items: [] } }));
  await page.route("/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
});

/* The ⌘K listener is attached by the app shell's effect, after React's first
   commit, which can land AFTER the page's load event: a key pressed the moment
   `goto` resolves can reach a page with nobody listening, and the palette never
   opens. Pressed right after the navigation commits, it is lost every time;
   under host load, sometimes. A rendered role row means the shell has mounted
   and its effects have run. */
async function openRadar(page: Page) {
  await page.goto("/");
  // A precondition, not a claim: it may take as long as the host needs.
  await expect(page.getByRole("article").first()).toBeVisible({ timeout: 15_000 });
}

/* ui/Overlay repairs a Tab that the browser sent out of a dialog AFTER the
   browser moved focus (a zero-delay timer queued on keydown), because WebKit
   skips buttons and walks out from a text field. Judging focus the instant the
   key press resolves races that repair. Timers of equal delay run in the order
   they were queued, so one more zero-delay timer, queued after the key, runs
   after the repair: this judges focus once the trap's own work is done and
   nothing later. One round trip per key, not two, so a loop of ~60 keys stays
   inside the test budget on a loaded host. */
const focusInsideAfterRepair = (dialog: Locator) =>
  dialog.evaluate((el) =>
    new Promise<boolean>((resolve) => setTimeout(() => resolve(el.contains(document.activeElement)), 0)));

test("cmd-k opens the palette and arrow+enter navigates to a route", async ({ page }) => {
  await openRadar(page);

  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await expect(page.getByLabel("Command query")).toBeFocused();

  await page.keyboard.type("insights");
  // A command the text names comes before the role search.
  await expect(palette.getByRole("option", { name: "Insights", exact: true })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");

  await expect(palette).toBeHidden();
  // Insights opens on its Overview sub-tab, whose hero names it.
  await expect(page.locator(".insight-hero .eyebrow")).toHaveText("Overview");
});

/* A window on the standard opens a share of the browser window's height from
   its top and is drawn magnified: both are fractions of a pixel, and so is
   half the free space beside it on a browser window of odd width. */
test("a window on the standard stands on whole pixels, magnified as it is", async ({ page, isMobile }) => {
  test.skip(isMobile, "a phone draws the window at its plain size, against its own edges");
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [] } }));
  await page.setViewportSize({ width: 1601, height: 1001 });
  await page.goto("/statistics/velocity");
  await expect(page.getByRole("tab", { name: msg("shell-tab-insights-pace") }))
    .toHaveAttribute("aria-selected", "true", { timeout: 15_000 });
  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: msg("shell-palette-aria") });
  await page.keyboard.type(msg("shell-palette-capture-step"));
  await expect(palette.getByRole("option", { name: msg("shell-palette-capture-step"), exact: true })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");
  const capture = page.getByRole("dialog", { name: msg("applications-capture-step-title") });
  await expect(capture).toBeVisible();

  for (const size of [{ width: 1601, height: 1001 }, { width: 1777, height: 1093 }]) {
    await page.setViewportSize(size);
    await expect.poll(async () => {
      const at = await offWholePixels(capture);
      return Math.max(at.x, at.y);
    }, { message: `at ${size.width} by ${size.height}` }).toBeLessThan(WHOLE);
  }
  expect((await offWholePixels(capture)).shifted, "the browser's own place was between pixels").toBe(true);

  // A step that changes the window's height keeps its top edge and its left:
  // half a pixel from either neighbour, a new measure must not pick the other.
  const edges = await edgesWhileGrowing(capture);
  expect(edges, "both edges hold").toEqual([edges[0], edges[0], edges[0], edges[0]]);
});

/* Quick capture: a next step added to a role from a tab that is not the
   Pipeline, through the palette, with the screen left where it was. */
test("a next step is captured from another tab, and the tab stays", async ({ page }) => {
  const card = applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "applied", starred: true, title: "Staff PM, API" });
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));
  const sent: unknown[] = [];
  await mockApi(page, "POST", "/api/jobs/101/pursuit/steps", (route) => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({ json: { step: stepFixture({ id: 9, text: "Email the recruiter" }) } });
  });
  await page.goto("/statistics/velocity");
  // A precondition: the shell has mounted, so its key listener is there.
  await expect(page.getByRole("tab", { name: msg("shell-tab-insights-pace") }))
    .toHaveAttribute("aria-selected", "true", { timeout: 15_000 });

  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: msg("shell-palette-aria") });
  await page.keyboard.type(msg("shell-palette-capture-step"));
  await expect(palette.getByRole("option", { name: msg("shell-palette-capture-step"), exact: true })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");
  await expect(palette).toBeHidden();

  const capture = page.getByRole("dialog", { name: msg("applications-capture-step-title") });
  await expect(capture.getByRole("combobox", { name: msg("applications-capture-find") })).toBeFocused();
  const match = capture.getByRole("listbox", { name: msg("applications-capture-matches") }).getByRole("option", { name: /Staff PM, API/ });
  await expectOnTop(match, "the matching role");
  await pointAndClick(page, match);
  // The role stands as the object the words go on, with a way to change it.
  await expect(capture.getByRole("button", { name: msg("applications-capture-change") })).toBeVisible();
  const words = capture.getByLabel(msg("applications-capture-step"));
  await expect(words).toBeFocused();
  await words.fill("Email the recruiter");
  const tomorrow = capture.getByRole("button", { name: msg("applications-capture-due-tomorrow") });
  await pointAndClick(page, tomorrow);
  await expect(tomorrow).toHaveAttribute("aria-pressed", "true");
  const add = capture.getByRole("button", { name: new RegExp(msg("applications-capture-step-add")) });
  await expectOnTop(add, "Add step");
  await pointAndClick(page, add);

  await expect(capture).toBeHidden();
  await expect(page.getByText(msg("applications-capture-step-added", { title: "Staff PM, API" }))).toBeVisible();
  // Due by the end of tomorrow, in the reader's own zone.
  const endOfDay = await page.evaluate(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 23, 59).toISOString();
  });
  expect(sent).toEqual([{ text: "Email the recruiter", due: endOfDay }]);
  await expect(page).toHaveURL(/\/statistics\/velocity$/);
});

/* The palette closes as the capture window opens, so the window hands focus
   back to what held it before the palette, on the first opening and the next. */
test("a capture opened from the palette and left with Escape gives the keyboard back to the page", async ({ page }) => {
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [] } }));
  await page.goto("/statistics/velocity");
  const tab = page.getByRole("tab", { name: msg("shell-tab-insights-pace") });
  await expect(tab).toHaveAttribute("aria-selected", "true", { timeout: 15_000 });
  await tab.focus();

  const palette = page.getByRole("dialog", { name: msg("shell-palette-aria") });
  const capture = page.getByRole("dialog", { name: msg("applications-capture-step-title") });
  for (const opening of ["first", "second"]) {
    await page.keyboard.press("ControlOrMeta+k");
    await palette.getByRole("combobox", { name: msg("shell-palette-query-aria") }).fill(msg("shell-palette-capture-step"));
    await expect(palette.getByRole("option", { name: msg("shell-palette-capture-step"), exact: true })).toHaveAttribute("aria-selected", "true");
    await page.keyboard.press("Enter");
    await expect(capture.getByRole("combobox", { name: msg("applications-capture-find") })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(capture).toHaveCount(0);
    await expect(tab, `the ${opening} time`).toBeFocused();
  }
});

/* Another kind of capture chosen from the palette over an untouched window
   is a new window for that kind; over words being typed it leaves the window
   as it is. The words typed for a step are never saved as a comment, nor
   lost. */
test("another capture from the palette replaces an untouched window and keeps one with words typed", async ({ page }) => {
  const card = applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "applied", starred: true, title: "Staff PM, API" });
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));
  const comments: unknown[] = [];
  await mockApi(page, "POST", "/api/jobs/101/pursuit/comments", (route) => {
    comments.push(route.request().postDataJSON());
    return route.fulfill({ status: 500, json: {} });
  });
  await page.goto("/statistics/velocity");
  await expect(page.getByRole("tab", { name: msg("shell-tab-insights-pace") }))
    .toHaveAttribute("aria-selected", "true", { timeout: 15_000 });

  const palette = page.getByRole("dialog", { name: msg("shell-palette-aria") });
  const choose = async (command: string) => {
    await page.keyboard.press("ControlOrMeta+k");
    await expect(palette).toBeVisible();
    // The palette keeps the last query it ran; this one replaces it.
    await palette.getByRole("combobox", { name: msg("shell-palette-query-aria") }).fill(command);
    await expect(palette.getByRole("option", { name: command, exact: true })).toHaveAttribute("aria-selected", "true");
    await page.keyboard.press("Enter");
    await expect(palette).toBeHidden();
  };
  const step = page.getByRole("dialog", { name: msg("applications-capture-step-title") });
  const comment = page.getByRole("dialog", { name: msg("applications-capture-comment-title") });

  // Over an untouched window: the comment window opens in its place.
  await choose(msg("shell-palette-capture-step"));
  await expect(step).toBeVisible();
  await choose(msg("shell-palette-capture-comment"));
  await expect(comment).toBeVisible();
  await expect(step).toHaveCount(0);
  // The new window starts at its first step, with no role and no words.
  await expect(comment.getByRole("combobox", { name: msg("applications-capture-find") })).toBeFocused();
  await expect(comment.getByLabel(msg("applications-capture-comment"))).toHaveCount(0);
  await comment.getByRole("button", { name: msg("applications-capture-cancel") }).click();
  await expect(comment).toHaveCount(0);

  // Over words being typed: the step window stays, with its role and words.
  await choose(msg("shell-palette-capture-step"));
  await pointAndClick(page, step.getByRole("option", { name: /Staff PM, API/ }));
  await step.getByLabel(msg("applications-capture-step")).fill("Email the recruiter");
  await choose(msg("shell-palette-capture-comment"));
  await expect(step).toBeVisible();
  await expect(comment).toHaveCount(0);
  await expect(step.getByLabel(msg("applications-capture-step"))).toHaveValue("Email the recruiter");
  expect(comments).toEqual([]);
});

/** Twelve roles on the pipeline, the newest touched first, and among them one
 *  whose title is a single unbroken word far wider than the window. */
const LONG_TITLE = "Principal".repeat(24);
const manyRoles = Array.from({ length: 12 }, (_, i) => applicationCardFixture({
  job_id: 500 + i,
  pursuit_id: 50 + i,
  stage: i % 2 ? "applied" : "researching",
  title: i === 1 ? LONG_TITLE : `Role ${i + 1}`,
  company: "openai",
  last_activity_at: new Date(Date.UTC(2026, 10, 30 - i, 9)).toISOString(),
}));

/** The frame's top edge and width, as drawn. */
const frameOf = (dialog: Locator) => dialog.evaluate((el) => {
  const box = el.getBoundingClientRect();
  return { top: Math.round(box.top * 10) / 10, width: Math.round(box.width * 10) / 10 };
});

/* The window as a person meets it from the palette: a command's name typed
   and Enter runs that command, not a role search. Its list holds every role,
   each on two lines that stay inside it, the ninth as reachable by the keys as
   the first; the step that follows keeps the frame's width and top edge. */
test("quick capture lists every role inside its frame, and its second step keeps the frame", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: manyRoles } }));
  const searches: string[] = [];
  await mockGet(page, "/api/jobs?**", (route) => {
    const q = new URL(route.request().url()).searchParams.get("q");
    if (q) searches.push(q);
    return route.fulfill({ json: jobListFixture });
  });
  await openRadar(page);

  await page.keyboard.press("ControlOrMeta+k");
  await page.keyboard.type("comm");
  await page.keyboard.press("Enter");
  const capture = page.getByRole("dialog", { name: msg("applications-capture-comment-title") });
  await expect(capture).toBeVisible();
  // The typed words named a command: no role search ran and the Radar's own
  // search is as it was.
  await expect(page.getByPlaceholder(msg("radar-search-placeholder"))).toHaveValue("");
  expect(searches).toEqual([]);

  const list = capture.getByRole("listbox", { name: msg("applications-capture-matches") });
  const options = list.getByRole("option");
  await expect(options).toHaveCount(12);
  // The newest touched leads.
  await expect(options.first()).toContainText("Role 1");
  // Nothing scrolls sideways, and the long row is clipped inside the list
  // with its company and stage still on show.
  const sideways = await list.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(sideways).toBeLessThanOrEqual(0);
  const long = options.nth(1);
  const [listBox, rowBox] = [await list.boundingBox(), await long.boundingBox()];
  expect(rowBox!.x).toBeGreaterThanOrEqual(listBox!.x - 0.5);
  expect(rowBox!.x + rowBox!.width).toBeLessThanOrEqual(listBox!.x + listBox!.width + 0.5);
  await expect(long).toContainText(msg("applications-capture-role-meta", { company: "OpenAI", stage: msg("taxonomy-stage-applied") }));
  const meta = long.locator(".capture-face-meta");
  const metaBox = await meta.boundingBox();
  expect(metaBox!.x + metaBox!.width).toBeLessThanOrEqual(listBox!.x + listBox!.width + 0.5);

  // The ninth role, past where a capped list would stop, by the keys alone.
  for (let i = 0; i < 8; i++) await page.keyboard.press("ArrowDown");
  const ninth = options.nth(8);
  await expect(ninth).toHaveAttribute("aria-selected", "true");
  await expect(ninth).toBeInViewport();

  const before = await frameOf(capture);
  await page.keyboard.press("Enter");
  const words = capture.getByLabel(msg("applications-capture-comment"));
  await expect(words).toBeFocused();
  await expect(capture).toContainText("Role 9");
  expect(await frameOf(capture)).toEqual(before);

  // Long unbroken words wrap inside the field rather than widening it.
  await words.fill("x".repeat(400));
  const overflow = await words.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  expect(await frameOf(capture)).toEqual(before);

  // Change goes back to the role it left, in sight in a list the window scrolls.
  const change = capture.getByRole("button", { name: msg("applications-capture-change") });
  await change.click();
  const last = options.nth(11);
  await expect(last, "every row fits, so nothing would have to scroll").not.toBeInViewport({ ratio: 1 });
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await change.click();
  await expect(last).toHaveAttribute("aria-selected", "true");
  await expect(last).toBeInViewport({ ratio: 1 });

  // Beside Change, the long title takes two lines before it ends, inside the frame.
  await options.nth(1).click();
  const title = capture.locator(".capture-role .capture-face-title");
  const lines = await title.evaluate((el) => {
    // Heights at the same width with the clamp set by hand: one line, and none.
    const at = (clamp: string) => {
      el.style.cssText = `-webkit-line-clamp:${clamp};line-clamp:${clamp}`;
      const height = el.getBoundingClientRect().height;
      el.style.cssText = "";
      return height;
    };
    const [shown, one, whole] = [el.getBoundingClientRect().height, at("1"), at("none")];
    return { lines: shown / one, clipped: whole > shown + 1 };
  });
  // Two lines: twice the height of one, and the rest cut.
  expect(lines.lines).toBeGreaterThan(1.8);
  expect(lines.lines).toBeLessThan(2.2);
  expect(lines.clipped).toBe(true);
  const [frameBox, titleBox] = [await capture.boundingBox(), await title.boundingBox()];
  expect(titleBox!.x + titleBox!.width).toBeLessThanOrEqual(frameBox!.x + frameBox!.width);
  expect(await frameOf(capture)).toEqual(before);
});

test("the palette deep-links to a section's sub-tab", async ({ page }) => {
  await openRadar(page);

  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();

  await page.keyboard.type("Pace");
  // "Pace" starts a word of "Insights: Pace", so the jump leads the role search.
  await expect(
    palette.getByRole("option", { name: "Insights: Pace", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");

  await expect(palette).toBeHidden();
  await expect(page).toHaveURL(/\/statistics\/velocity$/);
  await expect(page.getByRole("tab", { name: "Pace" })).toHaveAttribute("aria-selected", "true");
});

/* Arrowing scrolls the list under a pointer resting on it, and the browser
   reports each row that arrives as the pointer entering it. Enter runs the
   highlighted row, so the highlight must stay where the keys put it. */
test("arrowing past a resting pointer lands where the keys took it", async ({ page, isMobile }) => {
  test.skip(isMobile, "the palette is a keyboard surface");
  await page.setViewportSize({ width: 1440, height: 900 });
  await openRadar(page);
  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();

  // A moving pointer picks a row. The Capture group leads the list, so the
  // row is brought into the list's view before the pointer goes to it.
  const profile = palette.getByRole("option", { name: "Profile", exact: true });
  await profile.scrollIntoViewIfNeeded();
  const box = (await profile.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 4 });
  await page.mouse.move(box.x + box.width / 2 + 3, box.y + box.height / 2);
  await expect(profile).toHaveAttribute("aria-selected", "true");

  const names = await palette.getByRole("option").allTextContents();
  const target = names[names.indexOf("Profile") + 12];
  for (let i = 0; i < 12; i++) await page.keyboard.press("ArrowDown");
  // The list has scrolled, so the row the keys reached is no longer under the pointer.
  const reached = palette.getByRole("option", { name: target, exact: true });
  await expect(reached).toHaveAttribute("aria-selected", "true");
  await expect(profile).not.toBeInViewport();
});

test("palette free text runs a role search on the board", async ({ page }) => {
  const jobRequests: string[] = [];
  await page.route("/api/jobs?**", (route) => {
    jobRequests.push(route.request().url());
    return route.fulfill({ json: jobListFixture });
  });

  await openRadar(page);
  await page.keyboard.press("ControlOrMeta+k");
  await page.keyboard.type("api product");
  await page.keyboard.press("Enter");

  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeHidden();
  await expect(page.getByPlaceholder(msg("radar-search-placeholder"))).toHaveValue("api product");
  await expect
    .poll(() => jobRequests.some((url) => new URL(url).searchParams.get("q") === "api product"))
    .toBe(true);
});

test("escape closes the palette without acting", async ({ page }) => {
  await openRadar(page);
  await page.keyboard.press("ControlOrMeta+k");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeHidden();
  await expect(page.getByText("Staff Product Manager, API")).toBeVisible();
});

/* A role's detail opened over the list is a cover, and the palette over it
   takes the first Escape, and only the palette closes. Surfaces that each
   listen at the window for themselves would both close on one press. */
test("over a role's detail, Escape closes the palette and the detail stays open", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Staff Product Manager, API").click();
  const cover = page.getByRole("dialog", { name: /^Role:/ });
  await expect(cover).toHaveAttribute("aria-modal", "true");
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);

  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(palette).toBeHidden();

  // Stepping back is `history.go(-1)`, which lands a task after the key press;
  // so the detail is asserted a beat later, not the instant the palette hides.
  await page.waitForTimeout(300);
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(cover).toContainText("Lead API product strategy.");

  // The next Escape is the cover's: one step, back to the board.
  await page.keyboard.press("Escape");
  await expect(cover).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("Staff Product Manager, API")).toBeVisible();
});

/* "/" reaches the search of the screen on show. Behind an open cover that
   search is inert and cannot take focus, so the key opens the palette there
   rather than doing nothing. */
test("/ focuses the screen's search, and over a role's detail opens the palette instead", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "a hardware-keyboard shortcut");
  await openRadar(page);
  await page.locator("body").press("/");
  await expect(page.getByPlaceholder(msg("radar-search-placeholder"))).toBeFocused();
  await page.keyboard.press("Escape");

  await page.getByText("Staff Product Manager, API").click();
  const cover = page.getByRole("dialog", { name: /^Role:/ });
  await expect(cover).toBeVisible();
  await cover.getByRole("heading").first().click();
  await page.keyboard.press("/");
  await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
  await expect(page.getByPlaceholder(msg("radar-search-placeholder"))).not.toBeFocused();
});

test("signal rows support keyboard open and arrow movement", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Keyboard row navigation is a desktop flow.");

  await page.goto("/");
  const row = page.locator(".job-row").first();
  await row.focus();
  await page.keyboard.press("Enter");

  // Enter opens the full-screen detail at its own company-scoped URL.
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  const detailPanel = detail(page);
  await expect(detailPanel).toContainText("Lead API product strategy.");

  // Escape closes it and returns to the board.
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(/\/$/);
  await expect(detailPanel).toHaveCount(0);
});

/* A palette that declares aria-modal must hold focus: one that holds nothing
   lets Tabs land on the page behind it (the board's search field, the sort
   select, a role row), and the page still scrolls underneath. A modal holds
   the keyboard and the page, all
   the way round its ring in both directions. */
test("the palette holds focus and the page: Tab never reaches what is behind it, and Escape hands focus back", async ({ page }) => {
  // ~60 key presses, each judged after the trap's own repair: a long walk by
  // design, and WebKit's is the slow one. More time, not fewer checks.
  test.slow();
  await page.goto("/");
  const row = page.getByRole("article").first();
  await row.focus();

  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).overflow)).toBe("hidden");

  // Every option plus the query field, and two more: past the end of the ring.
  const presses = (await palette.getByRole("option").count()) + 3;
  for (const key of ["Tab", "Shift+Tab"]) {
    for (let i = 1; i <= presses; i++) {
      await page.keyboard.press(key);
      const inside = await focusInsideAfterRepair(palette);
      expect(inside, `${key} #${i} left the palette`).toBe(true);
    }
  }

  await page.keyboard.press("Escape");
  await expect(palette).toBeHidden();
  await expect(row).toBeFocused();
});

/* The palette reads the compare selection, which the app hydrates from the
   server after load. When that answer lands while the palette is open, the
   palette re-renders — and that must not move the user's focus or forget where
   Escape hands it back. A focus callback ref that is a new function every
   render does both: React re-runs it, which focuses the input again and
   re-captures the "opener" as whatever holds focus at that moment. */
test("a re-render while the palette is open keeps focus where the user put it", async ({ page }) => {
  let answer: () => void = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("/api/compare-selection**", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await held;
    await route.fulfill({ json: { job_ids: [] } });
  });

  await page.goto("/");
  const row = page.getByRole("article").first();
  await row.focus();
  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();

  // Focus the second option directly: how it gets there (Tab, pointer) is the
  // focus-trap test's concern, not this one's.
  const option = palette.getByRole("option").nth(1);
  await option.focus();
  await expect(option).toBeFocused();

  const hydrated = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/compare-selection");
  answer();
  await hydrated;
  // Let the state update commit before judging it.
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))));

  await expect(option).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(palette).toBeHidden();
  await expect(row).toBeFocused();
});


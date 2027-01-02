/* The opportunity detail: what the full-screen cover shows, how it is reached,
   and what it writes. The shell is full-screen, so its entry paths (row
   click, /job/:id, company-scoped URL, back/forward) are the contract. */

import type { Locator, Page } from "@playwright/test";
import { msg } from "../../src/test/msg";
import { expect, mockApi, mockGet, test, viewChoices, watchReads } from "./fixtures";
import { agentAccessFixture, applicationCardFixture, applicationDetailFixture, compPackageFixture, jobDetailFixture, jobFixture, stepFixture } from "../../src/test/fixtures";
import { appleJobFixture, comparison, detail, installBoardRoutes, jobFixture2, twoJobList } from "./boardHarness";
import { expectOnTop, groundStray, pointAndClick, strangersOver } from "./paint";

/* Controls named by what the catalog says, so a copy edit cannot fail a test
   that is not about copy. A stage button carries its days after the stage, and
   the stage menu its posting's title, so both stay prefixes. */
const STAGE_APPLIED = new RegExp(`^${msg("taxonomy-stage-applied")}\\b`);
const STAGE_MENU = new RegExp(`^${msg("applications-stage-menu-label", { title: "" }).trimEnd()}`);
const VIEW_APPLY = new RegExp(`^${msg("role-job-detail-view-apply")}$`, "i");
/** The saved star in the bar, named by the stage it opens. */
const stageStar = (stage: string) => msg("applications-stage-star", { stage });

test.beforeEach(async ({ page }) => {
  await installBoardRoutes(page);
});

test("opening an opportunity shows a full-screen detail that fills the viewport", async ({ page }) => {
  await page.goto("/");

  const mission = page.getByRole("banner", { name: msg("shell-topbar-aria") });
  await expect(mission).toContainText("Radar");
  await expect(mission.locator(".stat-chip").nth(0)).toHaveAttribute("aria-label", "1 new in the last 2 days");
  await expect(mission.getByRole("status", { name: /Last scan/ })).toContainText("Last scan");
  await expect(page.getByRole("main")).toContainText("2 roles");
  await expect(page.getByRole("status", { name: /Last scan/ })).toContainText(msg("shell-freshness-checked", { age: msg("format-age-hours", { count: 2 }) }));
  await expect(page.getByText("Staff Product Manager, API")).toBeVisible();
  // The row's pay is the base: the fixture posts no base range, so its estimate.
  await expect(page.locator(`[data-job-id="${jobFixture.id}"] .comp`)).toHaveText(/^\$400K /);

  await page.getByText("Staff Product Manager, API").click();

  const panel = detail(page);
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Staff Product Manager, API" })).toBeVisible();
  await expect(panel).toContainText("Lead API product strategy.");
  await expect(panel.getByRole("link", { name: VIEW_APPLY })).toHaveAttribute("href", jobFixture.url);

  // Full-screen: the detail covers the whole viewport, not a narrow side panel.
  const viewport = page.viewportSize()!;
  const box = await panel.boundingBox();
  expect(box!.width).toBeGreaterThan(viewport.width - 2);
  expect(box!.height).toBeGreaterThan(viewport.height - 2);
});

test("an open role cover leaves one h1 and an inert page behind it", async ({ page }) => {
  // Fail-first: the list stayed in the accessibility tree under the cover,
  // so the document had two h1s and a virtual cursor read the list.
  await page.goto("/");
  await page.getByText("Staff Product Manager, API").click();
  const panel = detail(page);
  await expect(panel).toBeVisible();

  const reachable = () => page.locator("h1").evaluateAll((hs) => hs.filter((h) => !h.closest("[inert]")).length);
  await expect.poll(reachable).toBe(1);
  await expect(page.locator(".workspace")).toHaveAttribute("inert", "");
  await expect(page.locator(".nav-rail")).toHaveAttribute("inert", "");
  await expect(panel).not.toHaveAttribute("inert", "");

  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(page.locator(".workspace")).not.toHaveAttribute("inert", "");
  await expect(page.locator(".nav-rail")).not.toHaveAttribute("inert", "");
});

test("a closed posting nobody saved says so in the danger ink, unless its role moved", async ({ page }) => {
  let moved = false;
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: jobDetailFixture({
    id: 101, status: "closed", closed_at: "2026-07-12T00:00:00Z", moved,
  }) }));
  const status = detail(page).locator("dd", { hasText: new RegExp(`^${msg("role-job-status-closed")}$`) });
  const danger = () => status.evaluate((el) => {
    const probe = el.appendChild(document.createElement("i"));
    probe.style.color = "var(--app-danger)";
    const same = getComputedStyle(probe).color === getComputedStyle(el).color;
    probe.remove();
    return same;
  });
  await page.goto("/job/101");
  await expect.poll(danger).toBe(true);

  moved = true;
  await page.reload();
  await expect(status).toBeVisible();
  await expect(detail(page).getByRole("heading", { level: 1 })).toBeVisible();
  await expect.poll(danger).toBe(false);
});

// Sources publish a run of cities in one string, then each again on its own:
// "San Francisco, CA | New York City, NY" and then "New York City, NY" a
// second time.
test("a posting that names a city twice lists each place once", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture, locations: ["San Francisco, CA | New York City, NY", "New York City, NY"],
  } }));
  await page.goto("/job/101");

  const meta = detail(page).locator(".job-meta");
  await expect(meta.getByText("San Francisco, CA", { exact: true })).toHaveCount(1);
  await expect(meta.getByText("New York City, NY", { exact: true })).toHaveCount(1);
  await expect(meta).not.toContainText("|");
});

// The place line names the posting's own places and nothing the app adds:
// no metro area, country or region tag, even where a place lies in one.
test("the place line shows the posting's places and no area tags", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture,
    locations: ["Mountain View, CA, USA", "Redmond, WA, USA"],
    location_groups: ["silicon_valley", "pacific_northwest", "united_states", "north_america", "city_5375480"],
    places: ["Mountain View, CA", "Redmond, WA"],
  } }));
  await page.goto("/job/101");

  const meta = detail(page).locator(".job-meta");
  await expect(meta.getByText("Mountain View, CA", { exact: true })).toBeVisible();
  await expect(meta.getByText("Redmond, WA", { exact: true })).toBeVisible();
  for (const area of ["Bay Area", "Pacific Northwest", "United States", "North America"]) {
    await expect(detail(page).locator(".jd-hero").getByText(area, { exact: true })).toHaveCount(0);
  }
  await expect(meta.locator(".ui-badge")).toHaveCount(0);
});

// A board writes one office several ways beside bare countries; the server
// sends the places once each, and the line reads that, never the raw strings.
test("the place line reads the server's tidied places over the source's own strings", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture,
    locations: ["GB", "Dublin, D, IE", "United Kingdom, Multiple Locations, Multiple Locations", "Ireland, Dublin, Dublin"],
    location_groups: ["ireland", "uk", "europe"],
    places: ["Dublin, Ireland", "United Kingdom"],
  } }));
  await page.goto("/job/101");

  const meta = detail(page).locator(".job-meta");
  await expect(meta.getByText("Dublin, Ireland", { exact: true })).toBeVisible();
  await expect(meta.getByText("United Kingdom", { exact: true })).toBeVisible();
  await expect(meta).not.toContainText("Multiple Locations");
  await expect(meta).not.toContainText("Dublin, D, IE");
  await expect(meta).not.toContainText("GB");
});

test("Apple detail preserves source sections and Pay & Benefits", async ({ page }) => {
  await page.goto("/job/303");

  const panel = detail(page);
  await expect(panel.getByRole("heading", { name: "Summary" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Minimum Qualifications" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Pay & Benefits" })).toBeVisible();
  await expect(panel.getByText(/\$250,800 and \$376,300/)).toBeVisible();
  await expect(panel.getByText("10+ years of product management experience")).toBeVisible();
  await expect(panel.getByText("Legacy fallback should not replace structured sections.")).toHaveCount(0);
});

const readyRequirements = {
  state: "ready",
  extractor_version: "test",
  qualifications: [],
  required_years: null,
  skills: [
    {
      concept_id: 1,
      slug: "python",
      facet: "technology",
      category: "Languages",
      importance_band: "core",
      importance_score: 1,
      confidence: "high",
      modality: "required",
      evidence: [],
    },
  ],
};

// The description is the screen's long read, so it is set for reading: the
// reading size of the posting's step, the text colour of the heading above it
// (not the muted one), across the column under the pay panel, edge to edge
// with it. The role requirements panel is off the posting.
//
// The measuring tests below open the company-scoped URL. A short /job/:id
// rewrites itself once the job loads, which remounts the whole detail, so a
// one-shot measurement taken after the first paint can land on nodes the
// remount has already detached: `boundingBox()` answers null and a query
// finds nothing.
const READ_PX = 17;
/** How long the first posting a cover turns to may take to show. The Docker
 *  WebKit draws a view transition in software and holds the page for seconds
 *  over its first one (after which the app gives it no more). */
const FIRST_TURN = { timeout: 20_000 };
for (const [width, read] of [[1440, READ_PX], [1600, 18]] as const) {
  test(`the description is set for reading at ${width}px, under the pay panel`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await mockGet(page, "/api/jobs/303", (route) =>
      // A package with a figure: a posting with none draws no pay panel to measure against.
      route.fulfill({ json: { ...appleJobFixture, comp_package: compPackageFixture(), requirements: readyRequirements } }),
    );
    await page.goto("/company/apple/job/303");

    const panel = detail(page);
    const card = panel.locator(".comp-panel");
    await expect(card).toBeVisible();
    await expect(panel.locator(".req-panel"), "no requirements panel, even for a posting that has them").toHaveCount(0);
    const cardBox = (await card.boundingBox())!;
    const ink = await panel.locator(".jd-hero h1").evaluate((el) => getComputedStyle(el).color);

    for (const heading of ["Summary", "Minimum Qualifications"]) {
      const section = panel.locator(".jd-section").filter({ has: page.getByRole("heading", { name: heading }) });
      const box = (await section.boundingBox())!;
      expect(Math.abs(box.x - cardBox.x), `${heading} left edge`).toBeLessThanOrEqual(1);
      expect(Math.abs(box.width - cardBox.width), `${heading} spans the column`).toBeLessThanOrEqual(1);
      const text = section.locator("p, li").first();
      expect(await text.evaluate((el) => [getComputedStyle(el).fontSize, getComputedStyle(el).color])).toEqual([`${read}px`, ink]);
    }
  });
}

test("a plain-text description is set for reading too", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mockGet(page, "/api/jobs/101", (route) =>
    route.fulfill({ json: { ...jobFixture, comp_package: compPackageFixture(), requirements: readyRequirements } }),
  );
  await page.goto("/company/openai/job/101");

  const panel = detail(page);
  const card = panel.locator(".comp-panel");
  const text = panel.locator(".jd-fallback");
  await expect(card).toBeVisible();
  await expect(text).toContainText("Lead API product strategy.");
  const cardBox = (await card.boundingBox())!;
  const box = (await text.boundingBox())!;
  expect(Math.abs(box.x - cardBox.x)).toBeLessThanOrEqual(1);
  expect(Math.abs(box.width - cardBox.width), "spans the column").toBeLessThanOrEqual(1);
  expect(await text.evaluate((el) => getComputedStyle(el).fontSize)).toBe(`${READ_PX}px`);
});

/* A section's text keeps its shape: a short line ending in a colon is a
   sub-heading, a run of unfinished one-line paragraphs is a list, and prose
   stays prose (patterns/jobs/descriptionShape.ts). */
test("a section's sub-headings and lists are drawn as headings and lists", async ({ page }) => {
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({ json: { ...appleJobFixture, description_sections: [
    { key: "the_role", title: "The role", content: [
      "This role looks across forty offices.", "A typical day:", "Run a portfolio of programs",
      "Map one process end to end", "Coach two program managers", "We decide in writing.",
      "Team Leadership", "Hire and develop the engineers on site. Set clear expectations.",
    ].join("\n\n") },
  ] } }));
  await page.goto("/company/apple/job/303");
  const section = detail(page).locator(".jd-section");
  await expect(section.getByRole("heading", { level: 3, name: "A typical day" })).toBeVisible();
  await expect(section.getByRole("listitem")).toHaveText(["Run a portfolio of programs", "Map one process end to end", "Coach two program managers"]);
  // A title with no colon, standing before whole sentences, is a sub-heading too.
  await expect(section.getByRole("heading", { level: 3, name: "Team Leadership" })).toBeVisible();
  await expect(section.locator("p")).toHaveText([
    "This role looks across forty offices.", "We decide in writing.",
    "Hire and develop the engineers on site. Set clear expectations.",
  ]);
});

/* The server says what each line is, read from the employer's markup. The words
   here mislead on purpose: guessed at, the headings join the lists and the
   finished sentences are paragraphs (patterns/jobs/sectionBlocks.ts). */
test("an employer's own headings, lists and lists inside them are drawn as written", async ({ page }) => {
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({ json: { ...appleJobFixture, description_sections: [
    { key: "job_description", title: "Job description", content: [
      "We run forty offices", "Ten of them are new", "Your tasks:", "Own the roadmap.", "Ship every week.",
      "Your profile", "Experience:", "10+ years in consulting", "Matrix companies", "French and English",
    ].join("\n"), lines: [
      "paragraph", "paragraph", "heading", "item", "item", "heading", "item", "subitem", "subitem", "item",
    ] },
  ] } }));
  await page.goto("/company/apple/job/303");
  const section = detail(page).locator(".jd-section");
  await expect(section.getByRole("heading", { level: 3 })).toHaveText(["Your tasks", "Your profile"]);
  await expect(section.locator("p")).toHaveText(["We run forty offices", "Ten of them are new"]);
  const [tasks, profile] = [section.locator(":scope > ul").nth(0), section.locator(":scope > ul").nth(1)];
  await expect(tasks.getByRole("listitem")).toHaveText(["Own the roadmap.", "Ship every week."]);
  const inner = profile.locator("li ul");
  await expect(inner.getByRole("listitem")).toHaveText(["10+ years in consulting", "Matrix companies"]);

  // The inner list stands in from the item that holds it, and its lines keep the list's own rhythm.
  const left = (at: import("@playwright/test").Locator) => at.evaluate((el) => el.getBoundingClientRect().left);
  expect(await left(inner)).toBeGreaterThan(await left(profile));
  const gaps = await profile.locator("li").evaluateAll((items) => {
    const words = items.map((el) => {
      const range = document.createRange();
      range.selectNodeContents(el.querySelector(":scope > span")!);
      return range.getBoundingClientRect();
    });
    return words.slice(1).map((box, i) => Math.round(box.top - words[i].bottom));
  });
  expect(Math.max(...gaps) - Math.min(...gaps), `gaps ${gaps}`).toBeLessThanOrEqual(1);
});

// Ragged right, words whole: justified lines stretch the spaces of a short
// list item and break words at the line's end, and both slow reading down.
const descriptionSetting = (page: import("@playwright/test").Page) =>
  detail(page).locator(".jd-section p, .jd-section li").evaluateAll((els) =>
    els.map((el) => {
      const s = getComputedStyle(el);
      return { align: s.textAlign, hyphens: s.hyphens || s.getPropertyValue("-webkit-hyphens") };
    }),
  );

for (const [name, size] of [["a wide screen", { width: 1440, height: 900 }], ["a phone", { width: 375, height: 812 }]] as const) {
  test(`the description is left-aligned and breaks no word on ${name}`, async ({ page }) => {
    await page.setViewportSize(size);
    await page.goto("/company/apple/job/303");
    await expect(detail(page).getByRole("heading", { name: "Summary" })).toBeVisible();

    const settings = await descriptionSetting(page);
    expect(settings.length).toBeGreaterThan(2);
    for (const setting of settings) expect(setting).toEqual({ align: "start", hyphens: "manual" });
  });
}

test("a role with no twins never asks for them", async ({ page }) => {
  const twins = watchReads(page, "GET", "/api/jobs/101/twins");
  const placeSet = watchReads(page, "GET", "/api/jobs/101/place-set");
  await page.goto("/job/101");
  await expect(page.getByRole("link", { name: "Apply", exact: true })).toBeVisible();
  // Its sibling section asks as the page opens, so by its answer the deck would have asked too.
  await expect.poll(() => placeSet.answered).toBeGreaterThan(0);
  expect(twins.started).toBe(0);
  await expect(page.getByRole("button", { name: /Has a related role/ })).toHaveCount(0);
});

test("a confirmed twin opens as a paper stack and compares full descriptions", async ({ page }) => {
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, twin_count: 1 } }));
  await page.route("/api/jobs/101/twins", (route) => route.fulfill({ json: {
    job_id: 101,
    size: 3,
    direct_count: 1,
    members: [
      { job: jobFixture, direct: false, link: null },
      { job: jobFixture2, direct: true, link: { proposal_kind: "twin", id: 8 } },
      { job: appleJobFixture, direct: false, link: null },
    ],
  } }));

  await page.goto("/job/101");
  await page.getByRole("button", { name: /Has a related role/ }).click();
  await expect(page.getByText("Principal Engineer, Platform")).toBeVisible();
  await expect(page.getByText(/Head of Product, Global AI Learning Platform/)).toBeVisible();
  await expect(page.getByText(/not directly related/)).toBeVisible();

  /* One primary per surface. Job detail's is "Apply" — the
     one thing that page exists for — so opening this disclosure must not put a
     second filled button beside it. A rank rule of "primary = commits state"
     cannot express this: neither of these two commits anything. */
  const primaries = await page.locator(".ui-btn-primary:visible").allInnerTexts();
  expect(
    primaries.map((t) => t.trim()),
    "more than one primary is visible on Job detail",
  ).toEqual(["Apply"]);

  await page.getByRole("button", { name: "Compare with related roles" }).click();
  await expect(page).toHaveURL(/\/compare$/);
  /* Compare folds each description pair behind its own line, so the
     comparison is one click in, and each region is named for the ROLE it reads
     against the baseline rather than all sharing one name. */
  /* The comparison covers the role page it opened from. Each
     twin's description sits under its role, and what only one posting says
     is on screen at once — no baseline, nothing to unfold. */
  const cover = comparison(page);
  await expect(cover.locator(".cmp-prose").filter({ hasText: "Lead API product strategy." })).toHaveCount(1);
  await expect(cover.locator(".cmp-prose").filter({ hasText: "Own core platform reliability." })).toHaveCount(1);
});

test("each opportunity's URL nests it under its company", async ({ page }) => {
  await page.goto("/");

  // A position is a sub-resource of its company: /company/<slug>/job/<id>.
  await page.getByText("Staff Product Manager, API").click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page).getByRole("heading", { name: "Staff Product Manager, API" })).toBeVisible();

  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.getByText("Principal Engineer, Platform").click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/202$/);
  await expect(detail(page).getByRole("heading", { name: "Principal Engineer, Platform" })).toBeVisible();
});

test("a company's name is a link: a held modifier opens its profile in a new tab and leaves the list as it is", async ({ page, isMobile }) => {
  test.skip(isMobile, "a modifier needs a keyboard");
  await page.context().route((url) => url.pathname === "/company/openai", (route) =>
    route.fulfill({ contentType: "text/html", body: "<title>Company</title>" }));
  await page.goto("/");
  const name = msg("shared-company-chip-aria", { company: "OpenAI" });
  const row = page.locator(".job-row", { hasText: "Staff Product Manager, API" });
  const opened = page.context().waitForEvent("page");
  await row.getByRole("link", { name }).click({ modifiers: ["ControlOrMeta"] });
  const tab = await opened;
  await expect(tab).toHaveURL(/\/company\/openai$/);
  await tab.close();
  await expect(page).toHaveURL(/\/$/);
  await expect(detail(page), "the row under the name is not opened").toHaveCount(0);

  // On a role outside the pipeline the plain click is an ordinary move.
  await page.goto("/company/openai/job/101");
  await expect(detail(page).locator(".jd-hero").getByRole("link", { name })).not.toHaveAttribute("target");
});

test("a short /job/:id link canonicalizes to the company-scoped URL and reloads", async ({ page }) => {
  await page.goto("/job/202");

  // The flat /job/:id link still resolves, then rewrites itself to the nested form.
  await expect(page).toHaveURL(/\/company\/openai\/job\/202$/);
  const panel = detail(page);
  await expect(panel.getByRole("heading", { name: "Principal Engineer, Platform" })).toBeVisible();
  await expect(panel.getByRole("link", { name: VIEW_APPLY })).toHaveAttribute("href", jobFixture2.url);

  // Refresh on the canonical URL keeps the same opportunity.
  await page.reload();
  await expect(page).toHaveURL(/\/company\/openai\/job\/202$/);
  await expect(detail(page).getByRole("heading", { name: "Principal Engineer, Platform" })).toBeVisible();

  // From a direct link there is no in-app history, so Back returns to the board.
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("main")).toContainText("2 roles");
});

// Rewriting the URL is not a new page: the role drawn from the first URL is the
// one still on screen, not a second copy drawn after a reload of the detail.
for (const entry of ["/job/202", "/company/not-openai/job/202"]) {
  test(`${entry} rewrites its URL without drawing the role twice`, async ({ page }) => {
    await page.addInitScript(() => {
      const drawn = new Set<Element>();
      new MutationObserver(() => {
        for (const title of document.querySelectorAll(".jd-hero h1")) drawn.add(title);
      }).observe(document, { childList: true, subtree: true });
      (window as unknown as { roleTitlesDrawn: () => number }).roleTitlesDrawn = () => drawn.size;
    });
    const drawn = () => page.evaluate(() => (window as unknown as { roleTitlesDrawn: () => number }).roleTitlesDrawn());

    await page.goto(entry);
    await expect(page).toHaveURL(/\/company\/openai\/job\/202$/);
    await expect(detail(page).getByRole("heading", { name: "Principal Engineer, Platform" })).toBeVisible();
    // Past every fetch a remount would make again.
    await page.waitForLoadState("networkidle");
    expect(await drawn()).toBe(1);
  });
}

test("browser back and forward move between the board and an opportunity", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Staff Product Manager, API").click();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page)).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(/\/$/);
  await expect(detail(page)).toHaveCount(0);
  await expect(page.getByRole("main")).toContainText("2 roles");

  await page.goForward();
  await expect(page).toHaveURL(/\/company\/openai\/job\/101$/);
  await expect(detail(page).getByRole("heading", { name: "Staff Product Manager, API" })).toBeVisible();
});

/* ---- one scroll ---------------------------------------------------------- *
 *
 * The Board scrolls the way Settings > Companies scrolls: `.main`
 * is the ONE scroller, the hero slides away like any page content, the
 * toolbar docks at the top through the shared `.app-toolbar` recipe, and the
 * column head and the filter register pin beneath it at the toolbar's
 * measured height. A page of roles is rendered IN FULL in the flow — no inner
 * scroll windows anywhere — and the list wears the register's ledger
 * treatment (no floating-card frame), which is what makes rows sliding under
 * an opaque pinned band drawable at all.
 *
 * The register renders as the left rail from 1360px; below that the toolbar
 * carries a "Filters · N" opener over the same component.
 */

/* The bar holds one control for where the person stands with the role. Off
   the pipeline it is the star; once saved, the star's place holds the
   pipeline's own stage button, and the side column gains a Pipeline section:
   the stage, its days, and what waits, in plain words. The stage is changed
   in the bar and read in the section. Nothing about the pipeline shows
   before the role is in it. */
const DAY = 86_400_000;
const tomorrowNoon = () => {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, 12).toISOString();
};
const appliedPursuit = {
  id: 10, job_id: 101, stage: "applied", priority: 3, notes: null, next_action: "Email the recruiter",
  next_action_due: null, created_at: "2026-10-20T09:00:00Z", updated_at: "2026-10-29T09:00:00Z",
};

test("a save that fails reads the posting back, and shows the stage the role reached elsewhere", async ({ page }) => {
  // Another window moves the role to Applied while this posting shows it off
  // the pipeline; this window's save then fails.
  let movedElsewhere = false;
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: movedElsewhere
    ? { ...jobFixture, is_favorite: false, pursuit: appliedPursuit }
    : { ...jobFixture, is_favorite: false, pursuit: null } }));
  await mockGet(page, "/api/applications/101", (route) => (movedElsewhere
    ? route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", starred: false, stage_since: new Date(Date.now() - 2 * DAY).toISOString() }),
    }) })
    : route.fulfill({ status: 404, json: { detail: "not on the board" } })));
  await mockApi(page, "PUT", "/api/jobs/101/favorite", (route) => {
    movedElsewhere = true;
    return route.fulfill({ status: 500, json: { detail: "unavailable" } });
  });
  await page.goto("/company/openai/job/101");
  const bar = detail(page).locator(".cover-bar");
  await bar.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Couldn't save this role" })).toBeVisible();
  await expect(bar.getByRole("button", { name: stageStar("Applied"), exact: true }), "where the role stands now").toBeVisible();
  await expect(bar.getByRole("button", { name: "Save", exact: true })).toHaveCount(0);
});

test("a role off the pipeline shows the star alone, and saving turns it into the stage in its place", async ({ page }) => {
  let saved = false;
  await mockApi(page, "PUT", "/api/jobs/101/favorite", (route) => {
    saved = true;
    return route.fulfill({ json: { job_id: 101, is_favorite: true } });
  });
  await mockGet(page, "/api/applications/101", (route) => saved
    ? route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({ stage: "saved", stage_since: new Date().toISOString() }),
      stages_reached: [{ stage: "saved", at: new Date().toISOString() }],
    }) })
    : route.fulfill({ status: 404, json: { detail: { code: "application-not-found" } } }));
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  await expect(panel.getByRole("heading", { name: "Staff Product Manager, API" })).toBeVisible();

  await expect(panel.getByText("Your progress")).toHaveCount(0);
  await expect(panel.locator(".jd-aside .section-title", { hasText: msg("applications-posting-row") })).toHaveCount(0);
  await expect(panel.getByRole("link", { name: VIEW_APPLY })).toHaveClass(/ui-btn-primary/);

  // Where the bar's controls and the star itself stand: saving adds the
  // stage menu's arrow in room the star already keeps, so none of them moves.
  const bar = panel.locator(".cover-bar");
  const places = () => bar.evaluate((el) => {
    const left = (node: Element | null | undefined) => node ? Math.round(node.getBoundingClientRect().left * 10) / 10 : null;
    const star = el.querySelector(".star-btn");
    return {
      compare: left(el.querySelector('[aria-label="Compare"]')),
      star: left(star),
      mark: left(star?.querySelector("svg")),
      apply: left(el.querySelector("a.ui-btn-primary")),
    };
  });
  const before = await places();
  expect(Object.values(before), "every control found").not.toContain(null);

  await panel.getByRole("button", { name: msg("jobs-save"), pressed: false }).click();
  // Saved just now: the stage alone, with no count of days.
  await expect(panel.getByRole("button", { name: stageStar("Considering"), exact: true })).toBeVisible();
  expect(await places(), "nothing in the bar moves as the role is saved").toEqual(before);
  await expect(panel.getByRole("button", { name: msg("jobs-save") }), "the stage takes the star's place").toHaveCount(0);
  const facts = panel.locator("dl.jd-pipeline-facts");
  await expect(facts.locator("dd").first()).toHaveText(msg("taxonomy-stage-saved"));
  await expect(facts).toContainText(msg("applications-posting-since-today"));
  // Nothing waits yet: no row says so.
  await expect(facts.getByText(msg("applications-posting-next-step"), { exact: true })).toHaveCount(0);
  await expect(facts.getByText(msg("applications-posting-interview"), { exact: true })).toHaveCount(0);
  // Still deciding: applying stays the action.
  await expect(panel.getByRole("link", { name: VIEW_APPLY })).toHaveClass(/ui-btn-primary/);
});

test("an applied role names its stage in the bar, and its days and what is due in the Pipeline section", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      pursuit_id: 10, stage: "applied", stage_since: new Date(Date.now() - 12 * DAY).toISOString(),
      next_action: "Email the recruiter", next_action_due: tomorrowNoon(),
    }),
  }) }));
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  const bar = panel.locator(".cover-bar");

  await expect(bar.getByRole("button", { name: stageStar("Applied"), exact: true })).toBeVisible();
  await expect(bar.getByText(/\d+d\b|days/), "the bar holds the stage, never its age").toHaveCount(0);
  const due = msg("applications-posting-due-day", { offset: 1, date: "" });
  // Applied, the employer's page is no longer the action: the bar offers no link.
  await expect(bar.getByRole("link")).toHaveCount(0);
  const facts = panel.locator("dl.jd-pipeline-facts");
  const value = (term: string) => facts.locator("dt", { hasText: new RegExp(`^${term}$`) }).locator("xpath=following-sibling::dd[1]");
  // The stage is read here, in the row's own ink, and changed in the bar.
  const stage = value(msg("applications-posting-stage"));
  await expect(stage).toHaveText(msg("taxonomy-stage-applied"));
  await expect(facts.getByRole("link")).toHaveCount(0);
  const twelveDays = msg("applications-fact-days-value", { days: 12 });
  await expect(value(msg("applications-fact-days"))).toContainText(twelveDays);
  // The step and the day it is due are two rows of plain words: no pill.
  await expect(value(msg("applications-posting-next-step"))).toHaveText("Email the recruiter");
  await expect(value(msg("applications-posting-due"))).toHaveText(due);
  await expect(facts.locator(".ui-badge")).toHaveCount(0);
  const ink = (row: Locator) => row.evaluate((el) => getComputedStyle(el).color);
  const plain = await ink(value(msg("applications-fact-days")));
  expect(await ink(stage), "the stage is not coloured").toBe(plain);
  expect(await ink(value(msg("applications-posting-due"))), "a date still to come is not coloured").toBe(plain);
  // The bar holds controls only: the date is read once, in the section.
  await expect(bar.getByText(due)).toHaveCount(0);

  // Every row is one line high, the ones with the priority's button and the
  // history's clock included: a control taller than the text must not push
  // its row apart from the rest.
  const heights = await facts.locator("dd").evaluateAll((rows) => rows.map((row) => Math.round(row.getBoundingClientRect().height)));
  expect(heights.length).toBe(5);
  expect(new Set(heights).size, `row heights ${heights.join(", ")}`).toBe(1);
  // The priority's word stands at the other values' edge.
  const word = await value(msg("applications-fact-priority")).evaluate((dd) => {
    const range = document.createRange();
    range.selectNodeContents(dd.querySelector("button")!);
    return range.getBoundingClientRect().left - dd.getBoundingClientRect().left;
  });
  expect(word, "the mark and the word start at the row's edge").toBeLessThanOrEqual(1);

  // The section leads nowhere: the Workspace is a tab of this same screen.
  await expect(panel.locator(".jd-aside").getByRole("link")).toHaveCount(0);
  await expect(panel.getByRole("tab", { name: msg("role-job-detail-tab-workspace") })).toBeVisible();

  // The clock stands right after the days it explains, and says which history it opens.
  const clock = facts.getByRole("button", { name: msg("applications-posting-history-title") });
  await expect(clock).toHaveText("");
  const days = (await facts.getByText(twelveDays).boundingBox())!;
  const mark = (await clock.boundingBox())!;
  expect(mark.x, "after the figure").toBeGreaterThanOrEqual(days.x + days.width);
  expect(mark.x - (days.x + days.width), "and beside it").toBeLessThanOrEqual(12);
  await clock.click();
  const history = page.getByRole("dialog", { name: msg("applications-posting-history-title") });
  // The newest record leads, at its time under its day's name; how long it has stood there is the row's, not a line.
  const records = history.getByRole("listitem").filter({ hasNot: page.getByRole("list") });
  await expect(records).toHaveCount(2);
  await expect(records.first()).toHaveText(/Applied$/);
  await expect(records.first().locator("time")).toHaveText(/^\d{1,2}:\d{2}\s?[AP]M$/);
  // The fixture's Applied day may fall in another year than the clock's, which the day's name then says.
  const named = [0, 1].map((offset) => msg("applications-history-day", { offset, date: "" })).join("|");
  await expect(history.getByRole("list").nth(1)).toHaveAccessibleName(new RegExp(`^(${named}|\\w{3} \\d{1,2}(, \\d{4})?)$`));
  // Opened straight on the posting, before anything loads the Workspace, the records still stand in their columns.
  await expect(records.first()).toHaveCSS("display", "grid");
  await expect(records.first().locator("time")).toHaveCSS("white-space", "nowrap");
  await expect(history.getByText(twelveDays)).toHaveCount(0);
  await expectOnTop(history.getByText(msg("applications-posting-history-title")), "the application history");
});

/* The side column is the person's own facts first, then the posting's: where
   the application stands, the Details, then similar roles. The radar's guess
   at a posting's world is not shown: stored with the posting, it reaches no
   one until it has something to say. */
test("the side column reads Pipeline, Details, then More like this, and shows no guess at the role's world", async ({ page }) => {
  let relevance = "relevant";
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture, is_favorite: true, pursuit: appliedPursuit,
    relevance_review: {
      domain: relevance === "uncertain" ? null : "payments_fintech", relevance, confidence: 0.63,
      rationale: "Nearest world anchor: 'Payments & Fintech' (cosine 0.30, margin 0.020 over 'Customer Support & Service').",
      tracked_worlds: ["ai_ml"], prompt_version: "relevance_review/emb-v1",
      provider: "builtin", model_id: "lightonai/DenseOn", reviewed_at: "2026-08-07T12:00:00Z",
    },
  } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: new Date(Date.now() - 3 * DAY).toISOString() }),
  }) }));
  await mockGet(page, "/api/jobs/101/similar**", (route) => route.fulfill({ json: {
    scope: new URL(route.request().url()).searchParams.get("scope"),
    items: [{ ...jobFixture, id: 900, title: "A similar role", score: 0.9 }],
  } }));
  await page.goto("/company/openai/job/101");
  const column = detail(page).locator(".jd-aside");
  for (relevance of ["relevant", "irrelevant", "uncertain"]) {
    await page.reload();
    await expect(column.locator(".similar-row").first()).toBeVisible();
    expect(await column.locator(".section-title").allTextContents(), `a ${relevance} review`).toEqual([
      msg("applications-posting-row"), msg("role-job-detail-details"), msg("role-job-detail-more-like-this"),
    ]);
    for (const internal of [/Payments/, /cosine/i, /margin/i, /anchor/i, /DenseOn/, /builtin/]) {
      await expect(column, `a ${relevance} review`).not.toContainText(internal);
    }
  }
});

/* Sections are told apart before their rows are read: a hairline opens each
   one after the first, with more room above it than between two rows, and the
   first stands flush with the top of the column. */
test("each side-column section after the first opens with a hairline and room above it", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: new Date(Date.now() - 3 * DAY).toISOString() }),
  }) }));
  await page.goto("/company/openai/job/101");
  const column = detail(page).locator(".jd-aside");
  await expect(column.locator("dl.jd-pipeline-facts")).toBeVisible();
  const heads = await column.locator(".section-title").evaluateAll((titles) => titles.map((title) => {
    const style = getComputedStyle(title);
    return { rule: parseFloat(style.borderTopWidth), above: parseFloat(style.marginTop) + parseFloat(style.paddingTop) };
  }));
  const rowGap = await column.locator("dl.kv").first().evaluate((list) => parseFloat(getComputedStyle(list).rowGap));
  expect(heads.length).toBeGreaterThanOrEqual(2);
  expect(heads[0], "the first section starts the column").toEqual({ rule: 0, above: 0 });
  for (const head of heads.slice(1)) {
    expect(head.rule).toBeGreaterThan(0);
    expect(head.above, "more room than between two rows").toBeGreaterThan(rowGap * 2);
  }
});

test("the saved star opens the stage menu, names the stage only in its label, and stays the radar's gold after an ending", async ({ page }) => {
  let ended = false;
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture(ended
      ? { pursuit_id: 10, stage: "rejected", ended_at_stage: "applied", stage_since: new Date().toISOString() }
      : { pursuit_id: 10, stage: "applied", stage_since: new Date(Date.now() - 12 * DAY).toISOString() }),
  }) }));
  await page.goto("/company/openai/job/101");
  const bar = detail(page).locator(".cover-bar");
  const stage = bar.locator(".jd-stage");
  await expect(stage).toHaveAccessibleName(stageStar("Applied"));
  // The bar holds controls: the stage's word is read in the side column.
  await expect(stage).toHaveText("");
  await expect(bar.getByText("Applied", { exact: true })).toHaveCount(0);
  await expect(detail(page).locator("dl.jd-pipeline-facts")).toContainText(msg("taxonomy-stage-applied"));
  // The colour the radar paints a saved star, resolved in this theme.
  const gold = await page.evaluate(() => {
    const probe = document.createElement("span");
    probe.style.color = "var(--app-chosen-mark)";
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });
  const star = () => stage.locator(".jd-stage-star svg").evaluate((svg) => getComputedStyle(svg).color);
  expect(await star()).toBe(gold);

  await stage.click();
  await expect(page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: jobFixture.title }) })).toBeVisible();
  await page.keyboard.press("Escape");

  ended = true;
  await page.reload();
  await expect(stage).toHaveAttribute("data-ended", "");
  expect(await star(), "an ending never quiets the star").toBe(gold);
});

/* The side column stays in view while the description scrolls: where the
   person stands with the role, and the role's facts, are read beside any part
   of a long posting. The page has one scroll, and the column none of its own:
   it keeps its first rows under the bar, and the last rows of a column taller
   than the window come into view at the page's end. In one column it follows
   the description. */
const longPosting = {
  ...appleJobFixture,
  comp_package: compPackageFixture(),
  is_favorite: true,
  pursuit: { ...appliedPursuit, job_id: 303 },
  description_sections: [
    ...appleJobFixture.description_sections,
    { key: "responsibilities", title: "Responsibilities", content: Array.from({ length: 30 }, (_, i) =>
      `Paragraph ${i + 1}. You will set the direction for a platform that many teams build on, and explain what it leaves out to the people who depend on it.`).join("\n\n") },
  ],
};
/** The long posting, of a role in the pipeline unless `inPipeline` is false:
 *  then it reads as any posting on the Radar, with no tabs. */
async function openLongPosting(page: Page, size: { width: number; height: number }, { inPipeline = true } = {}) {
  await page.setViewportSize(size);
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: inPipeline ? longPosting : { ...longPosting, is_favorite: false, pursuit: null },
  }));
  if (inPipeline) {
    await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({ job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - 3 * DAY).toISOString() }),
    }) }));
  }
  await mockGet(page, "/api/jobs/303/similar**", (route) => route.fulfill({ json: {
    scope: "cross", items: [1, 2, 3].map((n) => ({ ...jobFixture, id: 900 + n, title: `Principal Product Manager, Platform ${n}`, score: 0.9 })),
  } }));
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/company/apple/job/303");
  const panel = detail(page);
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();
  await expect(panel.locator(".similar-row")).toHaveCount(4);
  const tabs = panel.locator(".jd-tabs");
  await expect(tabs).toHaveCount(inPipeline ? 1 : 0);
  return {
    column: panel.locator(".jd-aside"),
    scroll: panel.locator(".cover-scroll"),
    pipeline: panel.locator(".jd-aside .section-title").first(),
    lastRow: panel.locator(".similar-row").last(),
    /** How tall the tabs held under the bar are; what else is held stops under them. */
    held: inPipeline ? (await tabs.boundingBox())!.height : 0,
  };
}
/** How far under the bar, or the tabs, the column stops: the page's own top inset. */
const STUCK = 40;
/** Scrolls the posting and waits for what follows its scroll (the pay copy,
 *  the role in the bar): drawn on the scroll event, fired with the next frame.
 *  Under reduced motion a change of style still takes a transition of a
 *  frame, which is finished here. */
const scrollPosting = (scroll: Locator, top: number) => scroll.evaluate(async (box, y) => {
  box.scrollTop = y;
  await new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())));
  for (const animation of document.getAnimations()) animation.finish();
}, top);

test("the side column stays in view while a long description scrolls", async ({ page }) => {
  const { column, scroll, pipeline, lastRow, held } = await openLongPosting(page, { width: 1440, height: 1000 });
  const card = (await detail(page).locator(".comp-panel").boundingBox())!;
  const atRest = (await column.boundingBox())!;
  expect(atRest.y, "at the top it stands beside the pay panel").toBeCloseTo(card.y, 0);

  await scrollPosting(scroll, 1500);
  const box = (await scroll.boundingBox())!;
  const stuck = (await column.boundingBox())!;
  expect(stuck.y - box.y, "stopped under the tabs").toBeCloseTo(held + STUCK, 0);
  await expect(pipeline).toBeInViewport({ ratio: 1 });
  // Its More like this rows have folded away while the posting is read.
  await expect(lastRow).toBeHidden();
  await expect(column.locator("dl.kv").first()).toBeInViewport({ ratio: 1 });
  // Fail-first: a column that scrolls with the page is 1500px above the window here.
  await expect(detail(page).getByText("Paragraph 12.")).toBeInViewport();
});

test("a side column taller than the window keeps its first rows in view, and its last rows come at the end of the page", async ({ page }) => {
  const { column, scroll, pipeline, lastRow, held } = await openLongPosting(page, { width: 1440, height: 560 });
  const atRest = (await column.boundingBox())!;
  const box = (await scroll.boundingBox())!;
  expect(atRest.height, "taller than its room").toBeGreaterThan(box.height - held - 2 * STUCK);
  // Fail-first: a column with a scroll of its own is clipped to its room.
  expect(await column.evaluate((el) => [getComputedStyle(el).overflowY, el.scrollHeight - el.clientHeight])).toEqual(["visible", 0]);

  await scrollPosting(scroll, 1500);
  // More like this folds while the posting is read; opened again, the column is its full length.
  // Its button is one of the rows below the window's edge here, so it is pressed
  // where it stands: a pointer click would first scroll the page to its end.
  const more = column.getByRole("button", { name: msg("role-job-detail-more-like-this") });
  await expect(more).not.toBeInViewport();
  await more.dispatchEvent("click");
  await expect(lastRow).toBeVisible();
  expect(Math.abs((await scroll.evaluate((el) => el.scrollTop)) - 1500), "the page stays where it was read").toBeLessThanOrEqual(1);
  const stuck = (await column.boundingBox())!;
  expect(stuck.y - box.y, "stopped under the tabs").toBeCloseTo(held + STUCK, 0);
  expect(stuck.height, "whole").toBeGreaterThanOrEqual(atRest.height);
  await expect(pipeline).toBeInViewport({ ratio: 1 });
  await expect(lastRow).not.toBeInViewport();
  await expect(detail(page).getByText("Paragraph 12.")).toBeInViewport();

  // The one scroll reaches the column's last row: at the page's end the column leaves with the text.
  await scrollPosting(scroll, 100000);
  await expect(lastRow).toBeInViewport({ ratio: 1 });
});

/* A long read has its own ramp: the title a clear step above the section
   headings, the headings a step above the text. Sections are parted by room
   alone: the heading marks the break, and a rule over it would say it twice. */
test("section headings outrank the text by a step, and sections are parted by room, not rules", async ({ page }) => {
  await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const size = (one: Locator) => one.evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  const heading = panel.locator(".jd-section-minimum_qualifications h2");
  const text = panel.locator(".jd-section-summary p").last();
  expect((await size(heading)) / (await size(text)), "a heading a step above the text").toBeGreaterThanOrEqual(1.15);
  expect((await size(panel.locator(".jd-hero h1"))) / (await size(heading)), "the title a step above its headings")
    .toBeGreaterThanOrEqual(1.2);

  const rules = await panel.locator(".jd-section:not(.jd-section-pay_and_benefits)")
    .evaluateAll((all) => all.map((one) => getComputedStyle(one).borderTopWidth));
  expect(rules.length).toBeGreaterThan(2);
  expect([...new Set(rules)], "no rule over any section").toEqual(["0px"]);

  // The room above a heading's words: at least two lines of the text.
  const words = await heading.evaluate((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getBoundingClientRect().top;
  });
  const above = (await text.boundingBox())!;
  const line = await text.evaluate((el) => parseFloat(getComputedStyle(el).lineHeight));
  expect(words - (above.y + above.height)).toBeGreaterThanOrEqual(2 * line);
});

/* While a section is read its heading stays at the top of the reading column,
   and the bar carries the role once the posting's own heading has left, at
   the heading's left edge. */
test("a section's heading stays at the top of the column, and the role rises into the bar", async ({ page }) => {
  const { scroll, held } = await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const role = panel.locator(".jd-bar-role");
  const heading = panel.getByRole("heading", { name: "Responsibilities" });
  await expect(role).not.toHaveAttribute("data-shown", "");
  await expect.poll(() => role.evaluate((el) => getComputedStyle(el).opacity)).toBe("0");
  await expect(role, "a copy for the eye: the heading is the one read out").toHaveAttribute("aria-hidden", "true");

  await scrollPosting(scroll, 1500);
  const box = (await scroll.boundingBox())!;
  expect((await heading.boundingBox())!.y, "stuck under the tabs at the top of the scroll box").toBeCloseTo(box.y + held, 0);
  await expect(panel.getByText("Paragraph 12.")).toBeInViewport();
  // Stuck, it stands on the canvas, solid: nothing passing beneath shows
  // through it, blurred or not.
  await expect(heading).toHaveAttribute("data-stuck", "");
  const ground = await heading.evaluate((el) => {
    const style = getComputedStyle(el);
    const probe = document.createElement("i");
    probe.style.color = "var(--app-canvas)";
    el.append(probe);
    const canvas = getComputedStyle(probe).color;
    probe.remove();
    return {
      colour: style.backgroundColor,
      canvas,
      blur: style.backdropFilter || style.getPropertyValue("-webkit-backdrop-filter") || "none",
      edge: style.boxShadow,
      layers: el.querySelectorAll("[aria-hidden]").length,
    };
  });
  expect(ground.colour, "the canvas itself, solid").toBe(ground.canvas);
  expect(ground.colour).not.toBe("rgba(0, 0, 0, 0)");
  expect(ground.blur, "no blur of what passes beneath").toBe("none");
  // A line passing under it goes under an edge: a hairline at its foot.
  expect(ground.edge, "a hairline at its foot").toContain(" 0px 1px 0px");
  expect(ground.layers, "no layer drawn behind the words").toBe(0);
  await expect(role).toHaveAttribute("data-shown", "");
  await expect(role.locator(".jd-bar-title")).toHaveText(longPosting.title);
  const title = (await panel.locator(".jd-hero h1").boundingBox())!;
  expect((await role.locator(".jd-bar-title").boundingBox())!.x, "at the heading's left edge").toBeCloseTo(title.x, 0);

  await scrollPosting(scroll, 0);
  await expect(role).not.toHaveAttribute("data-shown", "");
  // In its place a heading draws no ground: nothing lies over its section's first line.
  await expect(heading).not.toHaveAttribute("data-stuck", "");
  await expect.poll(() => heading.evaluate((el) => {
    const style = getComputedStyle(el);
    return [style.backgroundColor, style.boxShadow];
  })).toEqual(["rgba(0, 0, 0, 0)", "none"]);
});

/* The pay panel leads the page. As its last part leaves, its small copy grows
   at the top of the side column, with the scroll and back with it; it says
   what the panel says. */
test("the pay panel's small copy grows above Pipeline as the panel leaves, and goes when it returns", async ({ page }) => {
  const { column, scroll, pipeline, held } = await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const dock = column.locator(".jd-dock");
  const height = async () => (await dock.boundingBox())!.height;
  expect(await height(), "nothing at the top of the page").toBe(0);
  await expect(dock).toHaveAttribute("aria-hidden", "true");
  const gap = async () => (await pipeline.boundingBox())!.y - (await column.boundingBox())!.y;
  const before = await gap();

  const leaves = await scroll.evaluate((el) => {
    const card = el.querySelector(".pkg-panel")!.getBoundingClientRect();
    return card.bottom - el.getBoundingClientRect().top;
  });
  // Under reduced motion (how the posting was opened) the copy does not grow: it is absent, then whole.
  await scrollPosting(scroll, leaves - 85);
  expect(await height(), "reduced motion: nothing part way").toBe(0);
  await scrollPosting(scroll, leaves + 200);
  const full = await height();
  expect(full).toBeGreaterThan(40);
  expect(await gap(), "Pipeline moved down by the copy").toBeCloseTo(before + full, 0);
  await expect(dock.locator(".pkg-mini .big")).toHaveText(await panel.locator(".pkg-panel .big").innerText());
  await expect(dock.locator(".pkg-mini-eyebrow")).toHaveText(await panel.locator(".pkg-panel .pkg-eyebrow").innerText());
  expect((await dock.boundingBox())!.y - (await scroll.boundingBox())!.y, "in view, under the tabs").toBeCloseTo(held + STUCK, 0);

  await scrollPosting(scroll, 0);
  expect(await height()).toBe(0);
  expect(await gap()).toBeCloseTo(before, 0);
  // With motion allowed it follows the scroll: part way while the panel's last part leaves.
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.reload();
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();
  await scrollPosting(scroll, leaves - 85);
  const half = await height();
  expect(half, "part way").toBeGreaterThan(0);
  expect(half).toBeLessThan(full);
  await scrollPosting(scroll, leaves + 200);
  expect(await height()).toBeCloseTo(full, 0);
});

/* A posting with no pay figure and no estimate draws no pay panel, and nothing
   docks, because there is nothing to keep in view. */
test("a posting with no pay figure docks nothing above Pipeline", async ({ page }) => {
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({ json: {
    ...longPosting, comp_package: compPackageFixture({ state: "none_stated", estimate: null }),
  } }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ job_id: 303, pursuit_id: 10, stage: "applied", company: "apple" }),
  }) }));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/company/apple/job/303");
  const panel = detail(page);
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();
  await expect(panel.locator(".comp-panel"), "no pay panel").toHaveCount(0);
  await expect(panel.getByText(/no pay|no range/i), "no line about the posting's pay").toHaveCount(0);
  const scroll = panel.locator(".cover-scroll");
  const column = panel.locator(".jd-aside");
  await scrollPosting(scroll, 1500);
  expect((await column.locator(".jd-dock").boundingBox())!.height).toBe(0);
  await expect(column.locator(".pkg-mini")).toHaveCount(0);
  await expect(column.locator(".section-title").first(), "Pipeline leads the column").toHaveText(msg("applications-posting-row"));
  const held = (await panel.locator(".jd-tabs").boundingBox())!.height;
  expect((await column.boundingBox())!.y - (await scroll.boundingBox())!.y, "under the tabs").toBeCloseTo(held + STUCK, 0);
});

/* Stuck, a section's heading stands level with the first line of the side
   column: the two columns open on one line. */
test("a stuck section heading is level with the side column's first line", async ({ page }) => {
  const { column, scroll } = await openLongPosting(page, { width: 1440, height: 1000 });
  await scrollPosting(scroll, 1500);
  const middle = (locator: Locator) => locator.evaluate((el) => {
    // The words only, not the heading's padded box.
    const range = document.createRange();
    range.selectNodeContents(el);
    const box = range.getBoundingClientRect();
    return (box.top + box.bottom) / 2;
  });
  const heading = await middle(detail(page).getByRole("heading", { name: "Responsibilities" }));
  const kicker = await middle(column.locator(".pkg-mini-eyebrow"));
  expect(Math.abs(heading - kicker), "the heading's words and the column's first kicker").toBeLessThanOrEqual(1.5);
});

/* A role outside the pipeline reads as any posting on the Radar: one view,
   the hero's foot line, and what is held stops under the bar. */
test("a role outside the pipeline has no tabs, and its headings and side column stop under the bar", async ({ page }) => {
  const { column, scroll } = await openLongPosting(page, { width: 1440, height: 1000 }, { inPipeline: false });
  const panel = detail(page);
  await expect(panel.getByRole("tablist")).toHaveCount(0);
  expect(await panel.locator(".jd-hero").evaluate((el) => getComputedStyle(el).borderBottomWidth), "the hero's line").toBe("1px");
  // Reached by its link, Back goes to the Radar and says so.
  await expect(panel.getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-nav-radar") }) }))
    .toHaveText(msg("shell-nav-radar"));
  await scrollPosting(scroll, 1500);
  const box = (await scroll.boundingBox())!;
  expect((await panel.getByRole("heading", { name: "Responsibilities" }).boundingBox())!.y, "at the box's top edge").toBeCloseTo(box.y, 0);
  expect((await column.boundingBox())!.y - box.y).toBeCloseTo(STUCK, 0);
});

/* A role in the pipeline reads in two tabs under its title. They take the
   hero's foot line without moving the title, and once scrolled to they are
   held under the bar with room above their words. */
test("a role in the pipeline has its tabs right under its title, as words on the hero's foot line, and holds them under the bar", async ({ page }) => {
  const outside = await openLongPosting(page, { width: 1440, height: 1000 }, { inPipeline: false });
  const titleOutside = (await detail(page).locator(".jd-hero h1").boundingBox())!.y;
  expect(outside.held).toBe(0);
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await installBoardRoutes(page);

  const { scroll, held } = await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const tabs = panel.locator(".jd-tabs");
  expect((await panel.locator(".jd-hero h1").boundingBox())!.y, "the title stands where it did").toBeCloseTo(titleOutside, 0);
  // The tabs follow the title at a small step, and their band's foot is the
  // hero's line: the chosen word's mark sits on it.
  const title = (await panel.locator(".jd-hero h1").boundingBox())!;
  const bar = (await panel.getByRole("tablist").boundingBox())!;
  expect(bar.y - (title.y + title.height), "the tabs follow the title").toBeGreaterThanOrEqual(0);
  expect(bar.y - (title.y + title.height), "at a small step, not a band's").toBeLessThanOrEqual(12);
  const posting = panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") });
  await expect(posting, "opened by its link: the posting").toHaveAttribute("aria-selected", "true");
  const band = (await tabs.boundingBox())!;
  const mark = await posting.evaluate((el) => {
    const drawn = getComputedStyle(el, "::after");
    return { foot: el.getBoundingClientRect().bottom - parseFloat(drawn.bottom), height: parseFloat(drawn.height), fill: drawn.backgroundColor };
  });
  expect(mark.foot, "the chosen word's mark sits on the band's foot line").toBeCloseTo(band.y + band.height, 0);
  expect(mark.height).toBe(2);
  expect(mark.fill, "the mark is drawn").not.toBe("rgba(0, 0, 0, 0)");
  expect(await posting.evaluate((el) => getComputedStyle(el).backgroundColor), "a word, not a pill").toBe("rgba(0, 0, 0, 0)");
  expect(await tabs.evaluate((el) => getComputedStyle(el).backgroundColor), "in their place, no ground over the hero's")
    .toBe("rgba(0, 0, 0, 0)");

  await scrollPosting(scroll, 1500);
  const box = (await scroll.boundingBox())!;
  const at = (await tabs.boundingBox())!;
  expect(at.y, "held at the top of the box, under the bar").toBeCloseTo(box.y, 0);
  expect(at.height).toBe(held);
  const words = (await posting.boundingBox())!;
  expect(words.y - box.y, "the words clear of the bar's edge").toBeGreaterThanOrEqual(6);
  expect(words.y + words.height, "and of the band's foot").toBeLessThanOrEqual(at.y + at.height - 6);
  await expect.poll(() => tabs.evaluate((el) => getComputedStyle(el).backgroundColor), "solid, so the text passes under it")
    .not.toBe("rgba(0, 0, 0, 0)");
});

test("switching tabs while they are held opens the other one from its start, with the tabs still held", async ({ page }) => {
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  const { scroll } = await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const tabs = panel.locator(".jd-tabs");
  const box = (await scroll.boundingBox())!;
  // Where the tabs stand unheld: the scroll at which they reach the box's top.
  const natural = (await tabs.boundingBox())!.y - box.y;

  // Above that line, a switch leaves the page where it is.
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-workspace") }).click();
  await expect(page).toHaveURL(/\?tab=workspace$/);
  expect(await scroll.evaluate((el) => el.scrollTop)).toBe(0);
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect(page).toHaveURL(/\?tab=posting$/);
  // The address changes before the posting is drawn: scrolled any sooner, the
  // short Workspace would still stand and the page could not go down.
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();

  await scrollPosting(scroll, 1500);
  expect(await scroll.evaluate((el) => el.scrollTop), "read past the tabs").toBeGreaterThan(natural);
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-workspace") }).click();
  await expect(panel.locator(".jd-main .app-ws")).toBeVisible();
  // Within a pixel: a phone's scroll lands on whole device pixels.
  await expect.poll(async () => Math.abs((await scroll.evaluate((el) => el.scrollTop)) - natural), "the Workspace from its start").toBeLessThanOrEqual(1);
  expect((await tabs.boundingBox())!.y, "still held").toBeCloseTo(box.y, 0);

  await scrollPosting(scroll, 1500);
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect.poll(async () => Math.abs((await scroll.evaluate((el) => el.scrollTop)) - natural), "the posting from its start").toBeLessThanOrEqual(1);
  expect((await tabs.boundingBox())!.y).toBeCloseTo(box.y, 0);
  await expect(panel.locator(".pkg-panel")).toBeInViewport();
});

/** The long posting's Workspace, its application as `card` says and its
 *  activity as `items` holds. */
async function openWorkspace(
  page: Page,
  { card = {}, items = [], done = [], size = { width: 1440, height: 1000 } }: {
    card?: Parameters<typeof applicationCardFixture>[0];
    items?: unknown[];
    done?: ReturnType<typeof stepFixture>[];
    size?: { width: number; height: number };
  } = {},
) {
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items } }));
  await openLongPosting(page, size);
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - 3 * DAY).toISOString(),
      ...card,
    }),
    done_steps: done,
  }) }));
  await page.goto("/company/apple/job/303?tab=workspace");
  const panel = detail(page);
  await expect(panel.locator(".jd-main .app-ws")).toBeVisible();
  return { panel, column: panel.locator(".jd-aside"), scroll: panel.locator(".cover-scroll") };
}

/* A role opened on its Workspace with little in it yet scrolls as a posting
   does: to the end, the tabs are held under the bar, not left with the hero's
   last line at the top. */
test("a short Workspace still scrolls its tabs up under the bar, in any window height", async ({ page }) => {
  const { panel, scroll } = await openWorkspace(page);
  const tabs = panel.locator(".jd-tabs");
  for (const height of [1000, 1300]) {
    await page.setViewportSize({ width: 1440, height });
    const box = (await scroll.boundingBox())!;
    // Fail-first: what the Workspace holds is shorter than the room under the tabs.
    const content = await panel.locator(".jd-main").evaluate((el) => el.scrollHeight);
    expect(content, "a short Workspace").toBeLessThan(box.height - (await tabs.boundingBox())!.height);
    // The room is measured again once the window has changed: scrolled to the
    // end after that, the tabs are held.
    await expect.poll(async () => {
      await scrollPosting(scroll, 100000);
      return (await tabs.boundingBox())!.y - box.y;
    }, `held at ${height}`).toBeCloseTo(0, 0);
    await expect(tabs).toHaveAttribute("data-stuck", "");
    await scrollPosting(scroll, 0);
  }
});

/* The room under the tabs is measured from where they stand unheld, under the
   hero. Measured from where they are held, far down a posting, the columns
   would keep the height of all that was scrolled past, and a shorter tab
   would end on blank space. */
test("a window resized far down a posting leaves the columns no taller than the window", async ({ page }) => {
  const { panel, scroll } = await openWorkspace(page);
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  const grid = panel.locator(".jd-grid");
  const minHeight = () => grid.evaluate((el) => Number.parseFloat(el.style.minHeight));
  // The click returns before the posting is drawn: scrolled any sooner, the
  // short Workspace would still stand and the page could not go down.
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();
  await scrollPosting(scroll, 3000);
  // Fail-first: the columns start far above the held tabs.
  const scrolledPast = (await panel.locator(".jd-tabs").boundingBox())!.y - (await grid.boundingBox())!.y;
  expect(scrolledPast, "scrolled far past where the tabs stand unheld").toBeGreaterThan(500);
  const before = await minHeight();

  await page.setViewportSize({ width: 1440, height: 900 });
  await expect.poll(minHeight, "measured again for the new window").not.toBe(before);
  expect(await minHeight()).toBeLessThan(await scroll.evaluate((el) => el.clientHeight));
});

/* Held, the tabs' band ends inside the page's wash, which brightens toward the
   window's top right. Its ground is the page's own, so where it ends no edge
   shows: the pixel just inside its right end and the one just outside match. */
for (const theme of ["dark", "light"] as const) {
  test(`held tabs end on the page's wash with no edge (${theme})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    const { panel, scroll } = await openWorkspace(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const tabs = panel.locator(".jd-tabs");
    await expect.poll(async () => {
      await scrollPosting(scroll, 100000);
      return tabs.getAttribute("data-stuck");
    }).toBe("");
    const band = (await tabs.boundingBox())!;
    const right = Math.floor(band.x + band.width);
    expect(right, "the band ends inside the window").toBeLessThan(page.viewportSize()!.width - 8);
    // Mid-height: clear of the tab words at the left and the hairline at the foot.
    const y = Math.floor(band.y + band.height / 2);
    const [inside, , , , outside] = await pixels(page, await page.screenshot({ clip: { x: right - 3, y, width: 5, height: 1 }, scale: "css" }));
    const canvas = await page.evaluate(() => {
      const probe = document.createElement("i");
      probe.style.color = "var(--app-canvas)";
      document.body.append(probe);
      const [r, g, b] = getComputedStyle(probe).color.match(/\d+/g)!.map(Number);
      probe.remove();
      return [r, g, b] as Rgb;
    });
    // Fail-first: here the wash differs from the base colour, so a band
    // filled with the base colour alone would show its edge.
    expect(distance(outside, canvas), "the wash is visible where the band ends").toBeGreaterThan(3);
    expect(distance(inside, outside), `inside ${inside} vs outside ${outside}`).toBeLessThanOrEqual(2);
  });
}

type Rgb = [number, number, number];

/** Decodes a screenshot in the page and returns each pixel's sRGB channels. */
async function pixels(page: Page, png: Buffer): Promise<Rgb[]> {
  return page.evaluate(async (bytes) => {
    const bitmap = await createImageBitmap(new Blob([new Uint8Array(bytes)], { type: "image/png" }));
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    const context = canvas.getContext("2d")!;
    context.drawImage(bitmap, 0, 0);
    const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height);
    const out: [number, number, number][] = [];
    for (let i = 0; i < data.length; i += 4) out.push([data[i], data[i + 1], data[i + 2]]);
    return out;
  }, [...png]);
}

/** The largest per-channel difference between two colours. */
const distance = (a: Rgb, b: Rgb) => Math.max(...a.map((c, i) => Math.abs(c - b[i])));

/** True when two boxes share any area. */
const overlaps =(a: { x: number; y: number; width: number; height: number }, b: typeof a) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

test("on the Workspace the side column keeps where the role stands, under the short lists, with no posted pay or posting facts", async ({ page }) => {
  const { panel, column } = await openWorkspace(page, { card: { next_action: "Email the recruiter", next_action_due: tomorrowNoon() } });
  await expect(column.locator(".jd-pipeline-facts")).toBeVisible();
  await expect(column.locator(".jd-dock"), "the posted pay is the posting's").toHaveCount(0);
  await expect(column.getByText(msg("role-job-detail-details"), { exact: true }), "the posting's Details stay on its tab").toHaveCount(0);
  await expect(column.locator(".similar-row")).toHaveCount(0);
  await expect(panel.locator(".pkg-panel")).toHaveCount(0);
  // The window has two columns (the helper opens it 1440 wide): the next steps
  // stand beside the writing, over where the role stands.
  const step = column.getByText("Email the recruiter");
  await expect(step).toBeVisible();
  expect((await step.boundingBox())!.y, "the short lists lead the column").toBeLessThan((await column.locator(".jd-pipeline-facts").boundingBox())!.y);
  await expect(panel.locator(".jd-main").getByRole("textbox", { name: msg("applications-notes-label") }), "the writing keeps the main column").toBeVisible();
  const terms = await column.locator("dl.jd-pipeline-facts dt").allTextContents();
  expect(terms).not.toContain(msg("applications-posting-next-step"));
  expect(terms).not.toContain(msg("applications-posting-due"));
  expect(terms).toContain(msg("applications-fact-priority"));

  // Back on the posting, its pay and Details return.
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect(panel.locator(".pkg-panel")).toBeVisible();
  await expect(column.locator(".jd-dock")).toHaveCount(1);
  await expect(column.getByText(msg("role-job-detail-details"), { exact: true })).toBeVisible();
});

/* The Tailor your CV step hands the role to the person's assistant from the
   step itself. The CV kept with the role sits under Pipeline as a page beside
   the cover letter's: chosen, it is ready to send and the step is ticked;
   pressed, it opens to read and download; discarded after a question, the
   empty page takes another. */
test("the Tailor your CV step opens the hand-off at the step, and the CV under Pipeline is added, read and discarded", async ({ page, isMobile }) => {
  await assistant(page, true);
  const tailor = stepFixture({ id: 31, text: "Tailor your CV", kind: "tailor_cv" });
  const PDF = "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n";
  const NAME = "Ana Ruiz CV.pdf";
  let cv: Record<string, unknown> | null = null;
  let ticked = false;
  const sent: unknown[] = [];
  let discarded = 0;
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: { ...longPosting, pursuit: { ...longPosting.pursuit, stage: "researching", next_action: tailor.text } },
  }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "researching", company: "apple", stage_since: new Date(Date.now() - DAY).toISOString(),
      steps: ticked ? [] : [tailor],
    }),
    done_steps: ticked ? [{ ...tailor, done_at: new Date().toISOString() }] : [],
    stages_reached: [{ stage: "researching", at: new Date(Date.now() - DAY).toISOString() }],
    documents: { drafts: cv ? [cv] : [], for_review: [], submissions: [] } as never,
  }) }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/documents", (route, request) => {
    sent.push(request.postDataJSON());
    cv = { id: 5, kind: "cv", filename: NAME, media_type: "application/pdf", size_bytes: PDF.length, attached_at: new Date().toISOString() };
    ticked = true;
    return route.fulfill({ json: { documents: { drafts: [cv], for_review: [], submissions: [] } } });
  });
  await mockApi(page, ["GET", "DELETE"], "/api/jobs/303/pursuit/documents/5", (route, request) => {
    if (request.method() === "GET") return route.fulfill({ contentType: "application/pdf", body: PDF });
    discarded += 1;
    cv = null;
    return route.fulfill({ json: { documents: { drafts: [], for_review: [], submissions: [] } } });
  });
  // The reader frames the CV from memory: a refusal by the page's policy is a blank reader.
  const refused: string[] = [];
  page.on("console", (message) => {
    if (/Content Security Policy/i.test(message.text())) refused.push(message.text());
  });
  await page.goto("/company/apple/job/303?tab=workspace");
  const panel = detail(page);
  const column = panel.locator(".jd-aside");

  // The step reads in the person's words, and its press opens the hand-off where the step is.
  const step = column.getByRole("button", { name: msg("applications-step-tailor-cv"), exact: true });
  await step.click();
  const handOff = page.getByRole("dialog", { name: msg("role-job-detail-tailor-heading") });
  await expect(handOff).toContainText(msg("role-job-detail-tailor-sentence", { id: 303, title: longPosting.title, company: "Apple" }));
  const row = (await column.locator('[data-step-id="31"]').boundingBox())!;
  const pop = (await handOff.boundingBox())!;
  const gap = Math.min(Math.abs(pop.y - (row.y + row.height)), Math.abs(row.y - (pop.y + pop.height)));
  expect(gap, "the hand-off opens at the step").toBeLessThan(32);
  await page.keyboard.press("Escape");
  await expect(handOff).toHaveCount(0);

  // The CV's empty page and the cover letter's sit side by side under one heading.
  await expect(column.getByText(msg("applications-documents-title"))).toBeVisible();
  const add = column.getByRole("button", { name: msg("applications-cv-empty") });
  const addLetter = column.getByRole("button", { name: msg("applications-letter-empty") });
  await expect(add).toContainText(msg("applications-cv-empty"));
  const [cvBox, letterBox] = [(await add.boundingBox())!, (await addLetter.boundingBox())!];
  expect(Math.abs(cvBox.y - letterBox.y), "the two pages share a row").toBeLessThanOrEqual(1);
  expect(cvBox.x + cvBox.width, "the CV's first").toBeLessThan(letterBox.x);

  // A CV chosen from the empty page is kept, ready to send, and ticks the step.
  await column.locator('[data-kind="cv"] input[type="file"]').setInputFiles({ name: NAME, mimeType: "application/pdf", buffer: Buffer.from(PDF) });
  await expect(column.getByTitle(msg("applications-cv-ready"))).toBeVisible();
  expect(sent).toEqual([{ kind: "cv", filename: NAME, content_base64: Buffer.from(PDF).toString("base64"), replaces: null }]);
  await expect(add).toHaveCount(0);
  await expect(step, "keeping a CV ticks the step").toHaveCount(0);

  // Its download corner shows while the page is pointed at, and always where nothing points.
  const sheet = column.getByRole("button", { name: msg("applications-cv-open") });
  const corner = column.getByRole("button", { name: msg("applications-cv-download-label") });
  if (!isMobile) {
    await expect(corner).toHaveCSS("opacity", "0");
    await sheet.hover();
  }
  await expect(corner).toHaveCSS("opacity", "1");

  // Pressed, the page opens the CV in the app's dialog, framed from memory, with Download.
  await sheet.click();
  const reader = page.getByRole("dialog", { name: NAME });
  await expect(reader.getByText(msg("applications-cv-ready"))).toBeVisible();
  await expect(reader.locator("iframe")).toHaveAttribute("src", /^blob:/);
  // A browser with no PDF viewer of its own, headless Chromium among them,
  // saves the framed PDF as a download under its blob's name: the one awaited
  // is Download's, from a blob of its own.
  const framed = await reader.locator("iframe").getAttribute("src");
  const saved = page.waitForEvent("download", (download) => download.url() !== framed);
  await reader.getByRole("button", { name: msg("applications-cv-download") }).click();
  // WebKit saves a name's spaces as underscores.
  expect((await saved).suggestedFilename().replaceAll("_", " ")).toBe(NAME);
  expect(refused, refused.join("\n")).toEqual([]);

  // Discard asks first; Escape leaves only the question, and the CV stays.
  const bin = reader.getByRole("button", { name: msg("applications-cv-discard-label") });
  const question = reader.getByRole("group", { name: msg("applications-cv-discard-confirm") });
  await bin.click();
  await expect(question).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(question).toHaveCount(0);
  await expect(reader).toBeVisible();
  expect(discarded).toBe(0);
  await bin.click();
  await question.getByRole("button", { name: msg("applications-cv-discard") }).click();
  await expect(reader).toHaveCount(0);
  expect(discarded).toBe(1);
  await expect(add, "the empty page takes another").toBeVisible();
});

/* Once the role is applied to, the empty page still takes a CV. Kept then, it
   reads Ready to send until the person marks it sent in the reader; Undo takes
   Mark as sent's place, so a wrong press is taken back where it was made. */
test("a CV added after applying reads ready to send until the person marks it sent, and Undo takes that back in place", async ({ page, isMobile }) => {
  const PDF = "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n";
  const NAME = "Ana Ruiz CV, after applying.pdf";
  let cv: Record<string, unknown> | null = null;
  let sentAt: string | null = null;
  const documents = () => sentAt
    ? { drafts: [], for_review: [], submissions: [{ id: 9, sent_at: sentAt, posting: "kept", documents: [cv] }] }
    : { drafts: cv ? [cv] : [], for_review: [], submissions: [] };
  const marks: unknown[] = [];
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: { ...longPosting, pursuit: { ...longPosting.pursuit, stage: "applied" } },
  }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - DAY).toISOString(), steps: [],
    }),
    stages_reached: [{ stage: "applied", at: new Date(Date.now() - DAY).toISOString() }],
    documents: documents() as never,
  }) }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/documents", (route) => {
    cv = { id: 5, kind: "cv", filename: NAME, media_type: "application/pdf", size_bytes: PDF.length, attached_at: new Date().toISOString() };
    return route.fulfill({ json: { documents: documents() } });
  });
  await mockGet(page, "/api/jobs/303/pursuit/documents/5", (route) => route.fulfill({ contentType: "application/pdf", body: PDF }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/submissions", (route) => {
    marks.push(true);
    sentAt = new Date().toISOString();
    return route.fulfill({ json: { documents: documents() } });
  });
  await mockApi(page, "DELETE", "/api/jobs/303/pursuit/submissions/9", (route) => {
    marks.push(false);
    sentAt = null;
    return route.fulfill({ json: { documents: documents() } });
  });
  await page.goto("/company/apple/job/303?tab=workspace");
  const column = detail(page).locator(".jd-aside");

  const add = column.getByRole("button", { name: msg("applications-cv-empty") });
  await expect(add, "the empty page still takes a CV after applying").toContainText(msg("applications-cv-empty"));
  await column.locator('[data-kind="cv"] input[type="file"]').setInputFiles({ name: NAME, mimeType: "application/pdf", buffer: Buffer.from(PDF) });
  await expect(column.getByTitle(msg("applications-cv-ready")), "kept after applying, it is not said to have gone").toBeVisible();
  expect(marks).toEqual([]);

  await column.getByRole("button", { name: msg("applications-cv-open") }).click();
  const reader = page.getByRole("dialog", { name: NAME });
  const mark = reader.getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) });
  const download = reader.getByRole("button", { name: msg("applications-cv-download") });
  await expect(mark).toBeVisible();
  if (!isMobile) {
    // The reader rises and grows as it opens: measured once it has settled.
    await expect.poll(() => reader.evaluate((el) => el.getAnimations().every((one) => one.playState === "finished"))).toBe(true);
    // One row in the head, inside the reader's edge, clear of Download.
    const [markBox, downloadBox, readerBox] = [(await mark.boundingBox())!, (await download.boundingBox())!, (await reader.boundingBox())!];
    expect(Math.abs(markBox.y - downloadBox.y), "Mark as sent shares Download's row").toBeLessThanOrEqual(1);
    expect(markBox.x + markBox.width, "and ends before it").toBeLessThanOrEqual(downloadBox.x);
    expect(markBox.x, "inside the reader").toBeGreaterThanOrEqual(readerBox.x);
  }

  await mark.click();
  await expect(reader.getByText(msg("applications-documents-sent"), { exact: true })).toBeVisible();
  await expect(column.locator(".app-docs-facts dt")).toHaveText(msg("applications-documents-sent"));
  const undo = reader.getByRole("button", { name: msg("applications-cv-mark-sent-undo") });
  await expect(undo).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(reader.getByText(msg("applications-cv-ready"))).toBeVisible();
  await expect(mark).toBeFocused();
  expect(marks).toEqual([true, false]);
});

/* Activity tells each change to the CV: the feed reads again after the person
   marks it sent and after they take that back, and names the file each time. */
test("marking the CV sent and taking it back each show in Activity, by the file's name", async ({ page }) => {
  const NAME = "Ana Ruiz CV.pdf";
  const cv = { id: 5, kind: "cv", filename: NAME, media_type: "application/pdf", size_bytes: 40, attached_at: new Date(Date.now() - DAY).toISOString() };
  let sentAt: string | null = null;
  const documents = () => sentAt
    ? { drafts: [], for_review: [], submissions: [{ id: 9, sent_at: sentAt, posting: "kept", documents: [cv] }] }
    : { drafts: [cv], for_review: [], submissions: [] };
  const told: Record<string, unknown>[] = [];
  const tell = (action: "sent" | "unsent") => told.push({
    kind: "event", id: told.length + 1, created_at: new Date().toISOString(), actor: "user", source: "app", event_type: "updated",
    from_stage: "applied", to_stage: "applied", changed: ["documents"], documents: [{ kind: "cv", action, filename: NAME }],
  });
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [...told].reverse() } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - DAY).toISOString(), steps: [],
    }),
    documents: documents() as never,
  }) }));
  await mockGet(page, "/api/jobs/303/pursuit/documents/5", (route) => route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4\n%%EOF\n" }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/submissions", (route) => {
    sentAt = new Date().toISOString();
    tell("sent");
    return route.fulfill({ json: { documents: documents() } });
  });
  await mockApi(page, "DELETE", "/api/jobs/303/pursuit/submissions/9", (route) => {
    sentAt = null;
    tell("unsent");
    return route.fulfill({ json: { documents: documents() } });
  });
  await page.goto("/company/apple/job/303?tab=workspace");
  const panel = detail(page);
  const feed = panel.getByRole("region", { name: msg("applications-feed-title") });
  await expect(feed).toContainText(msg("applications-feed-empty"));

  await panel.locator(".jd-aside").getByRole("button", { name: msg("applications-cv-open") }).click();
  const reader = page.getByRole("dialog", { name: NAME });
  await reader.getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }).click();
  await expect(feed, "the feed reads again once the mark is saved").toContainText(msg("applications-feed-cv-sent", { file: NAME }));
  await expect(feed).not.toContainText(msg("applications-feed-cv-unsent", { file: NAME }));

  await reader.getByRole("button", { name: msg("applications-cv-mark-sent-undo") }).click();
  // Two changes in a row fold under a line that only counts them; opened, each reads on its own.
  const run = feed.getByRole("button", { name: msg("applications-feed-fold", { count: 2 }), exact: true });
  await expect(run, "the feed reads again once the mark is taken back").toBeVisible();
  await page.keyboard.press("Escape");
  await expect(reader).toHaveCount(0);
  await run.click();
  await expect(feed.getByText(msg("applications-feed-cv-unsent", { file: NAME }), { exact: true })).toBeVisible();
  await expect(feed.getByText(msg("applications-feed-cv-sent", { file: NAME }), { exact: true })).toBeVisible();
  await expect(feed.getByText(msg("applications-feed-updated"), { exact: true })).toHaveCount(0);
});

/* The Workspace's short lists stand above the Pipeline section and the CV
   pages, and all of them are pressed. A block that arrived after the ones
   under it would push them down, and a press aimed at one would land on
   whatever took its place: each is drawn once, where it stays. */
for (const [when, delay] of [["at once", 0], ["late", 600]] as const) {
  test(`opened by its address, the Workspace's side column is drawn where it stays when its code arrives ${when}`, async ({ page }) => {
    // The built chunk, or the source module the dev server serves.
    await page.route(/\/(assets\/PostingWorkspace-[^/]+\.js|src\/features\/applications\/PostingWorkspace\.tsx)(\?.*)?$/, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, delay));
      await route.fallback();
    });
    await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
    await openLongPosting(page, { width: 1440, height: 1000 });
    // Every place the stage and the CV's page are painted at, frame by frame:
    // a layout no frame shows is one nobody can press.
    await page.addInitScript(() => {
      const seen: Record<string, number[]> = { stage: [], cv: [] };
      (window as unknown as { placesSeen: typeof seen }).placesSeen = seen;
      const look = () => {
        for (const [what, selector] of [["stage", ".jd-aside .jd-pipeline-stage"], ["cv", '.jd-aside [data-kind="cv"]']] as const) {
          const top = document.querySelector(selector)?.getBoundingClientRect().top;
          if (top !== undefined && seen[what].at(-1) !== Math.round(top)) seen[what].push(Math.round(top));
        }
        requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    });
    await page.goto("/company/apple/job/303?tab=workspace");
    const column = detail(page).locator(".jd-aside");
    await expect(column.getByRole("region", { name: msg("applications-ws-next") })).toBeVisible();
    await expect(column.getByRole("button", { name: msg("applications-cv-empty") })).toBeVisible();
    // Two frames on, the places they rest at are among those seen.
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const seen = await page.evaluate(() => (window as unknown as { placesSeen: Record<string, number[]> }).placesSeen);
    expect(seen.stage, "the stage is drawn in one place").toHaveLength(1);
    expect(seen.cv, "the CV's page is drawn in one place").toHaveLength(1);
  });
}

/* An application sent twice keeps both versions. The pages show the CV and
   letter of the latest send, marked sent; New version brings back the empty
   pages, a draft is replaced from its reader, and Mark as sent freezes the new
   CV, while every send stays in Document history, the newest first, each
   record on one row and each file's name opening the file that went. */
test("an application sent twice keeps the CV and letter of each send, and a replaced draft never touches what went", async ({ page }) => {
  type Doc = { id: number; kind: "cv" | "letter"; filename: string; media_type: string; size_bytes: number; attached_at: string };
  const at = (days: number) => new Date(Date.now() - days * DAY).toISOString();
  // Two years back on a two-digit day at a two-digit evening hour, in the
  // browser's own zone: its day's name carries the year, and its time is the
  // widest a row says.
  const anotherYear = () => {
    const day = new Date();
    day.setFullYear(day.getFullYear() - 2, 11, 18);
    day.setHours(22, 30, 0, 0);
    return day.toISOString();
  };
  const doc = (id: number, kind: Doc["kind"], filename: string): Doc => ({
    id, kind, filename, media_type: kind === "cv" ? "application/pdf" : "text/plain", size_bytes: 64, attached_at: at(9),
  });
  const bodies: Record<number, string> = {
    1: "%PDF-1.4\n% first CV\n%%EOF\n",
    2: "Dear Apple, the first letter.",
  };
  let drafts: Doc[] = [];
  const submissions = [
    { id: 9, sent_at: at(8), posting: "kept", documents: [doc(1, "cv", "Ana CV, March.pdf"), doc(2, "letter", "Letter, March.txt")] },
    // A send from an earlier year: its moment is the longest a record says.
    { id: 4, sent_at: anotherYear(), posting: "kept", documents: [doc(3, "cv", "Ana CV, last year.pdf"), doc(4, "letter", "Letter, last year.txt")] },
  ];
  const documents = () => ({ drafts, for_review: [], submissions });
  const kept: unknown[] = [];
  let nextId = 7;
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: { ...longPosting, pursuit: { ...longPosting.pursuit, stage: "interviewing" } },
  }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "interviewing", company: "apple", stage_since: at(2), steps: [],
    }),
    documents: documents() as never,
  }) }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/documents", (route, request) => {
    const body = request.postDataJSON() as { kind: Doc["kind"]; filename: string; content_base64: string; replaces: number | null };
    kept.push({ kind: body.kind, filename: body.filename, replaces: body.replaces });
    const added = doc(nextId++, body.kind, body.filename);
    bodies[added.id] = Buffer.from(body.content_base64, "base64").toString();
    drafts = [...drafts.filter((d) => d.id !== body.replaces), added];
    return route.fulfill({ json: { documents: documents() } });
  });
  await mockGet(page, "/api/jobs/303/pursuit/documents/*", (route) => {
    const id = Number(route.request().url().split("/").pop());
    return route.fulfill({ contentType: id === 2 ? "text/plain" : "application/pdf", body: bodies[id] });
  });
  // The posting as it read at the March send; the page behind shows it as it reads now.
  await mockGet(page, "/api/jobs/303/pursuit/submissions/9/posting", (route) => route.fulfill({ json: {
    kept: "kept", title: "Ledger Lead, as posted in March", description_text: "Keep the March ledger",
    description_sections: [
      { key: "about", title: "The March team", content: "Keep the March ledger", lines: ["paragraph"] },
      { key: "responsibilities", title: "The March work",
        content: Array.from({ length: 60 }, (_, n) => `Close book ${n + 1} with the people who keep it`).join("\n"),
        lines: Array.from({ length: 60 }, () => "item") },
    ],
  } }));
  await mockApi(page, "POST", "/api/jobs/303/pursuit/submissions", (route) => {
    submissions.unshift({ id: 12, sent_at: new Date().toISOString(), posting: "kept", documents: drafts });
    drafts = [];
    return route.fulfill({ json: { documents: documents() } });
  });
  await page.goto("/company/apple/job/303?tab=workspace");
  const column = detail(page).locator(".jd-aside");

  // The first send's CV and letter are the pages, marked sent, with no empty page.
  const sentMarks = column.locator(".ui-file-mark[data-mark='sent']");
  await expect(sentMarks).toHaveCount(2);
  await expect(column.locator(".app-docs-facts dt")).toHaveText(msg("applications-documents-sent"));
  await expect(column.getByRole("button", { name: msg("applications-cv-empty") })).toHaveCount(0);

  // New version brings the empty pages back, the keyboard on the CV's.
  await column.getByRole("button", { name: msg("applications-documents-new-version") }).click();
  const addCv = column.getByRole("button", { name: msg("applications-cv-empty") });
  await expect(addCv).toBeFocused();
  // The empty page is what a pointer lands on, and pressing it opens the file chooser.
  await expectOnTop(addCv, "the CV's empty page");
  const chooser = page.waitForEvent("filechooser");
  await pointAndClick(page, addCv);
  await (await chooser).setFiles({
    name: "Ana CV, May.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% May CV\n%%EOF\n"),
  });
  await expect(column.getByTitle(msg("applications-cv-ready"))).toBeVisible();
  await expect(column.locator(".app-docs-facts dt"), "the pages are the next send's").toHaveText(msg("applications-documents-last-sent"));

  // The draft is replaced from its reader; what went the first time is untouched.
  await column.getByRole("button", { name: msg("applications-cv-open") }).click();
  const mayReader = page.getByRole("dialog", { name: "Ana CV, May.pdf" });
  await mayReader.locator('input[type="file"]').setInputFiles({
    name: "Ana CV, June.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% June CV\n%%EOF\n"),
  });
  const juneReader = page.getByRole("dialog", { name: "Ana CV, June.pdf" });
  await expect(juneReader, "the reader follows the draft put in its place").toBeVisible();
  expect(kept).toEqual([
    { kind: "cv", filename: "Ana CV, May.pdf", replaces: null },
    { kind: "cv", filename: "Ana CV, June.pdf", replaces: 7 },
  ]);

  // Marked sent, the June CV is the latest send's; Undo takes Mark as sent's place.
  await juneReader.getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }).click();
  await expect(juneReader.getByRole("button", { name: msg("applications-cv-mark-sent-undo") })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(juneReader).toHaveCount(0);
  await expect(sentMarks).toHaveCount(1);
  await expect(column.locator(".app-docs-facts dt")).toHaveText(msg("applications-documents-sent"));
  await expect(column.getByRole("button", { name: msg("applications-letter-open") }), "the June send went with no letter").toHaveCount(0);

  // Every send is in Document history, the newest first, in runs of one day.
  // It is read at the narrowest window that keeps the side column beside the
  // text, where its words have the least room.
  if (page.viewportSize()!.width > 861) await page.setViewportSize({ width: 861, height: 800 });
  await column.getByRole("button", { name: msg("applications-documents-history-title") }).click();
  const history = page.getByRole("dialog", { name: msg("applications-documents-history-title") });
  const records = history.getByRole("listitem").filter({ hasNot: page.getByRole("list") });
  await expect(records).toHaveCount(3);
  const both = msg("applications-documents-history-sent", { held: "both", cv: msg("applications-cv-name"), letter: msg("applications-documents-history-letter") });
  await expect(records.nth(0)).toHaveText(new RegExp(`${msg("applications-documents-history-sent", { held: "cv", cv: msg("applications-cv-name"), letter: "" })}$`));
  await expect(records.nth(1)).toHaveText(new RegExp(`${both}$`));
  await expect(records.nth(2)).toHaveText(new RegExp(`${both}$`));
  // Each send stands under its own day; the one from another year names its year there, and its row only the time.
  const runs = history.getByRole("list").filter({ has: page.getByRole("listitem") }).filter({ hasNot: page.getByRole("list") });
  await expect(runs).toHaveCount(3);
  await expect(runs.nth(2)).toHaveAccessibleName(/^\w{3} \d{1,2}, \d{4}$/);
  await expect(records.nth(2).locator("time")).toHaveText(/^10:30\s?PM$/);

  // Each record is one row in the side column's width: no time wraps, and
  // the words of every day start at one edge after the times.
  const rows = await records.evaluateAll((items) => items.map((item) => {
    const when = item.querySelector("time")!;
    const words = item.querySelector(".app-record-text")!;
    const line = parseFloat(getComputedStyle(when).lineHeight);
    return { when: when.getBoundingClientRect().height / line, words: words.getBoundingClientRect().left, item: item.getBoundingClientRect() };
  }));
  for (const row of rows) expect(row.when, "the time stays on one line").toBeLessThan(1.5);
  expect(new Set(rows.map((row) => Math.round(row.words))).size, "the words of every day line up after the times").toBe(1);
  expect(new Set(rows.map((row) => Math.round(row.item.height))).size, "every record stands one row high").toBe(1);
  // A file's name is a control: the ellipsis that ends long words never cuts one.
  const cut = await records.evaluateAll((items) => items.flatMap((item) => {
    const words = item.querySelector(".app-record-text")!.getBoundingClientRect();
    return [...item.querySelectorAll(".app-record-text button")]
      .map((link) => link.getBoundingClientRect())
      .filter((link) => link.right > words.right + 0.5)
      .map((link) => Math.round(link.right - words.right));
  }));
  expect(cut, "every file's name shows whole in its row").toEqual([]);

  // Each file's name opens the copy that went, and the history steps aside for it.
  await records.nth(1).getByRole("button", { name: msg("applications-documents-history-letter") }).click();
  await expect(history).toHaveCount(0);
  const letterReader = page.getByRole("dialog", { name: "Letter, March.txt" });
  await expect(letterReader.getByText("Dear Apple, the first letter.")).toBeVisible();
  await expect(letterReader.getByText(msg("applications-documents-sent"), { exact: true })).toBeVisible();
  await expect(letterReader.getByRole("button", { name: msg("applications-letter-discard-label") }), "a copy that went has no bin").toHaveCount(0);
  await expect(letterReader.getByRole("button", { name: msg("applications-document-replace") })).toHaveCount(0);

  // The reader turns to the posting as it read on the day of that send, and back to the letter.
  await letterReader.getByRole("button", { name: msg("applications-posting-then"), exact: true }).click();
  const then = letterReader.getByRole("article");
  await expect(then.getByRole("heading", { name: "Ledger Lead, as posted in March" })).toBeVisible();
  await expect(then.getByText("Keep the March ledger")).toBeVisible();
  await expect(letterReader.getByText("Dear Apple, the first letter.")).toHaveCount(0);
  // It scrolls by the keyboard, and its headings go with their words.
  const heading = then.getByRole("heading", { name: "The March work" });
  await then.focus();
  await page.keyboard.press("End");
  await expect(then.getByText("Close book 60 with")).toBeInViewport();
  await expect(heading).not.toBeInViewport();
  const spill = await letterReader.evaluate((dialog) => dialog.scrollWidth - dialog.clientWidth);
  expect(spill, "nothing in the reader runs past its side").toBeLessThanOrEqual(0);
  await letterReader.getByRole("button", { name: msg("applications-letter-name"), exact: true }).click();
  await expect(letterReader.getByText("Dear Apple, the first letter.")).toBeVisible();
  await page.keyboard.press("Escape");
  await column.getByRole("button", { name: msg("applications-documents-history-title") }).click();
  await records.nth(1).getByRole("button", { name: msg("applications-cv-name") }).click();
  await expect(page.getByRole("dialog", { name: "Ana CV, March.pdf" })).toBeVisible();
});

test("in a contrast theme the CV page keeps its strokes and its mark", async ({ page, isMobile }) => {
  test.skip(isMobile, "desktop screens only");
  await page.emulateMedia({ forcedColors: "active" });
  const cv = { id: 5, kind: "cv", filename: "Ana Ruiz CV.pdf", media_type: "application/pdf", size_bytes: 64, attached_at: new Date().toISOString() };
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: { ...longPosting, pursuit: { ...longPosting.pursuit, stage: "applied" } },
  }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - DAY).toISOString(), steps: [],
    }),
    documents: { drafts: [cv], for_review: [], submissions: [] } as never,
  }) }));
  await page.goto("/company/apple/job/303?tab=workspace");
  await expect(detail(page).locator(".jd-aside .ui-file-mark")).toBeVisible();
  const paint = await page.evaluate(() => {
    const style = (selector: string) => getComputedStyle(document.querySelector(selector)!).backgroundColor;
    return {
      paper: style(".jd-aside .ui-file-sheet"),
      strokes: [...document.querySelectorAll(".jd-aside .ui-file-strokes i")].map((stroke) => getComputedStyle(stroke).backgroundColor),
      mark: style(".jd-aside .ui-file-mark"),
    };
  });
  // A see-through fill of the paper's own colour draws nothing either.
  const channels = (color: string) => color.match(/[\d.]+/g)!.map(Number);
  const blank = (color: string) => {
    const [r, g, b, alpha = 1] = channels(color);
    const [pr, pg, pb] = channels(paint.paper);
    return alpha === 0 || (r === pr && g === pg && b === pb);
  };
  expect(paint.strokes.length, "the page draws its strokes").toBeGreaterThan(3);
  expect(paint.strokes.filter(blank), `strokes painted ${paint.strokes.join(", ")} on ${paint.paper}`).toEqual([]);
  expect(blank(paint.mark), `the mark paints ${paint.mark} on ${paint.paper}`).toBe(false);
});

const LONG_STEP = `Ask Mo for an ${"introduction".repeat(6)} before the panel, and who else joins the system design round`;

test("a long next step wraps in its own column: nothing paints over its day or its edit button", async ({ page }) => {
  const { panel } = await openWorkspace(page, { card: { next_action: LONG_STEP, next_action_due: tomorrowNoon() } });
  const step = panel.locator(".app-ws-step");
  const words = (await step.locator(".app-ws-step-words").boundingBox())!;
  const due = (await step.locator(".app-due").boundingBox())!;
  const edit = (await step.getByRole("button", { name: msg("applications-ws-next-edit", { step: LONG_STEP }) }).boundingBox())!;
  const lines = await step.locator(".app-ws-step-words").evaluate((el) => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)));
  expect(lines, "the step wraps").toBeGreaterThan(1);
  // The words' own box, and what they paint: nothing reaches past it.
  expect(await step.locator(".app-ws-step-words").evaluate((el) => el.scrollWidth <= el.clientWidth + 1), "no word runs out of its column").toBe(true);
  expect(overlaps(words, due), "the words and the day").toBe(false);
  expect(overlaps(words, edit), "the words and the edit button").toBe(false);
  // The day and the button stay level with the first line.
  expect(due.y + due.height / 2).toBeCloseTo(words.y + (edit.height / 2), -1);
});

test("writing a next step grows its field with the text, with the day and Save step on the line below", async ({ page }) => {
  const { panel } = await openWorkspace(page);
  const field = panel.getByRole("textbox", { name: msg("applications-ws-next-add") });
  const oneLine = (await field.boundingBox())!.height;
  await field.fill(LONG_STEP);
  await expect.poll(async () => (await field.boundingBox())!.height, "the field grows").toBeGreaterThan(oneLine * 1.5);
  expect(await field.evaluate((el) => el.scrollHeight <= el.clientHeight + 1), "every line of it in view").toBe(true);
  const box = (await field.boundingBox())!;
  const day = (await panel.getByLabel(msg("applications-ws-next-due")).boundingBox())!;
  const save = (await panel.getByRole("button", { name: msg("applications-next-save") }).boundingBox())!;
  expect(day.y, "the day is below the words").toBeGreaterThanOrEqual(box.y + box.height);
  expect(save.y, "Save step is below the words").toBeGreaterThanOrEqual(box.y + box.height);
});

/* A step's day is the app's own field: any part of it, and the word Due
   beside it, opens the month the interview form picks its day from. */
test("a click anywhere on a step's day field opens the month, and a day picked shows in it", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const { panel } = await openWorkspace(page);
  await panel.getByRole("textbox", { name: msg("applications-ws-next-add") }).fill("Send the portfolio");
  await expect(panel.locator('input[type="date"]')).toHaveCount(0);
  const field = panel.getByRole("button", { name: new RegExp(`^${msg("applications-ws-next-due")} `) });
  const month = page.getByRole("dialog", { name: msg("applications-ws-next-due") });
  const box = (await field.boundingBox())!;
  // Its icon, its words and its chevron, then the label before it.
  const spots: [string, () => Promise<void>][] = [
    ["the icon", () => field.click({ position: { x: 10, y: box.height / 2 } })],
    ["the words", () => field.click({ position: { x: box.width / 2, y: box.height / 2 } })],
    ["the chevron", () => field.click({ position: { x: box.width - 9, y: box.height / 2 } })],
    ["the label", () => panel.locator("label", { hasText: msg("applications-ws-next-due") }).click()],
  ];
  for (const [spot, click] of spots) {
    await click();
    await expect(month, `${spot} opens the month`).toBeVisible();
    await expect(month.locator(".app-daypicker .app-month-grid")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(month).toBeHidden();
  }
  await field.click();
  const picked = month.locator(".app-month-day:not([data-outside])").nth(14);
  const name = (await picked.getAttribute("aria-label"))!;
  await picked.click();
  await expect(month).toBeHidden();
  // The field writes the day as the month names it.
  await expect(field).toHaveText(name);
});

/** Where a field's words start, from the page's left. */
const textStart = (field: Locator) =>
  field.evaluate((el) => el.getBoundingClientRect().left + parseFloat(getComputedStyle(el).paddingLeft) + parseFloat(getComputedStyle(el).borderLeftWidth));

test("the notes are the page: no box round them, no ring when written in, their words on the column's edge", async ({ page }) => {
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  await notes.click();
  await expect(notes).toBeFocused();
  const look = await notes.evaluate(async (el) => {
    getComputedStyle(el).outlineWidth;
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
    const style = getComputedStyle(el);
    return {
      border: parseFloat(style.borderTopWidth) + parseFloat(style.borderLeftWidth),
      fill: style.backgroundColor,
      ring: style.outlineStyle === "none" ? 0 : parseFloat(style.outlineWidth),
      shadow: style.boxShadow,
      lines: Math.round(el.getBoundingClientRect().height / parseFloat(style.lineHeight)),
    };
  });
  expect(look.border, "no box").toBe(0);
  expect(look.fill, "no ground of its own").toBe("rgba(0, 0, 0, 0)");
  expect(look.ring, "the caret is the mark of focus").toBe(0);
  expect(look.shadow).toBe("none");
  expect(look.lines, "a few lines stay open to write in").toBeGreaterThanOrEqual(5);
  // Its words start on the column's edge, under the block's caption.
  const caption = (await panel.getByRole("heading", { name: msg("applications-notes-title") }).boundingBox())!;
  expect(await textStart(notes)).toBeCloseTo(caption.x, 0);
});

/* Every field in the Workspace but the notes page is a field like any other:
   its ring is drawn over its own edge, and the field, ring and all, stands
   inside its block's edges. A ring outside the edge doubles the frame; a
   field reaching past its block looks misplaced. An add line starts past the
   plus that leads it and ends on the block's edge. */
test("each Workspace field rings on its own edge and stays inside its block", async ({ page }) => {
  const { panel } = await openWorkspace(page);
  await panel.getByRole("textbox", { name: msg("applications-ws-next-add") }).fill("Send the portfolio");
  // Which content edges a field stands on: the next step's field starts past
  // the ticks' column, where the steps' words start.
  const nextStep = panel.getByRole("textbox", { name: msg("applications-ws-next-add") });
  const fields: [string, Locator, { start: boolean; end: boolean }][] = [
    ["next step", nextStep, { start: false, end: true }],
    ["step day", panel.getByRole("button", { name: new RegExp(`^${msg("applications-ws-next-due")} `) }), { start: false, end: false }],
    ["comment", panel.getByRole("textbox", { name: msg("applications-comment-label") }), { start: false, end: true }],
  ];
  for (const [name, field, flush] of fields) {
    // A click on the day opens its month, which takes the keyboard: the day
    // field is reached the way the keyboard reaches it, from the words.
    if (name === "step day") {
      await nextStep.click();
      await page.keyboard.press("Tab");
      await expect(field).toBeFocused();
    } else {
      await field.click();
    }
    const ring = await field.evaluate(async (el) => {
      // Under reduced motion every change of style is a short transition:
      // reading the style starts it, and the ring is read once it has landed.
      getComputedStyle(el).outlineOffset;
      await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
      const style = getComputedStyle(el);
      const width = parseFloat(style.outlineWidth);
      const offset = parseFloat(style.outlineOffset);
      const reach = Math.max(0, offset + width);
      const box = el.getBoundingClientRect();
      const card = el.closest(".app-ws-card")!;
      const cardStyle = getComputedStyle(card);
      const edge = card.getBoundingClientRect();
      const left = edge.left + parseFloat(cardStyle.borderLeftWidth) + parseFloat(cardStyle.paddingLeft);
      const right = edge.right - parseFloat(cardStyle.borderRightWidth) - parseFloat(cardStyle.paddingRight);
      return {
        style: style.outlineStyle,
        width,
        offset,
        border: parseFloat(style.borderTopWidth),
        before: box.left - reach - left,
        after: right - (box.right + reach),
      };
    });
    expect(ring.style, `${name}: the ring`).toBe("solid");
    expect(ring.width, `${name}: the ring's width`).toBeGreaterThanOrEqual(2);
    expect(ring.offset, `${name}: the ring is over the field's edge`).toBeLessThanOrEqual(-ring.border);
    expect(ring.before, `${name}: inside the block's left edge`).toBeGreaterThanOrEqual(-0.5);
    expect(ring.after, `${name}: inside the block's right edge`).toBeGreaterThanOrEqual(-0.5);
    if (flush.start) expect(ring.before, `${name}: on the block's left edge`).toBeLessThanOrEqual(0.5);
    if (flush.end) expect(ring.after, `${name}: on the block's right edge`).toBeLessThanOrEqual(0.5);
  }
});

/* The line that adds a step stands at the steps' own level: a plus in the
   ticks' column and the field's words where the steps' words are. Set in
   under the last step, it would read as part of that step. It is a line of
   words until it is written in: no edge and no ground at rest. */
test("the line that adds a step is a row of the list, level with the steps", async ({ page }) => {
  const { panel } = await openWorkspace(page, { card: { next_action: "Email the recruiter", next_action_due: tomorrowNoon() } });
  const steps = panel.locator(".app-ws-steps");
  const tick = (await steps.getByRole("button", { name: msg("applications-upnext-done-label", { step: "Email the recruiter" }) }).boundingBox())!;
  const words = (await steps.locator(".app-ws-step-words").first().boundingBox())!;
  const plus = (await steps.locator(".app-ws-step-plus").boundingBox())!;
  const field = panel.getByRole("textbox", { name: msg("applications-ws-next-add") });
  const box = (await field.boundingBox())!;
  expect(Math.abs(plus.x - tick.x), "the plus stands in the ticks' column").toBeLessThanOrEqual(0.5);
  expect(Math.abs(plus.width - tick.width), "as wide as a tick").toBeLessThanOrEqual(0.5);
  expect(Math.abs((await textStart(field)) - words.x), "the field's words start where the steps' words do").toBeLessThanOrEqual(0.5);
  expect(Math.abs(plus.y + plus.height / 2 - (box.y + box.height / 2)), "the plus is level with the field").toBeLessThanOrEqual(1);
  const drawn = () => field.evaluate(async (el) => {
    getComputedStyle(el).borderTopColor;
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
    const style = getComputedStyle(el);
    return { edge: style.borderTopColor, ground: style.backgroundColor };
  });
  await page.mouse.move(0, 0);
  expect(await drawn(), "a line of words at rest").toEqual({ edge: "rgba(0, 0, 0, 0)", ground: "rgba(0, 0, 0, 0)" });
  // The plus is the field's label: a click on it is a click into the field,
  // which then shows itself.
  await steps.locator(".app-ws-step-plus").click();
  await expect(field).toBeFocused();
  expect((await drawn()).edge, "a field once it is written in").not.toBe("rgba(0, 0, 0, 0)");
});

/** Typing pauses save the notes: each save is answered with the notes it
 *  sent, so a slow run stays on the page. */
const answerNotesSaves = (page: Page) => mockApi(page, "PUT", "/api/jobs/303/pursuit", (route) => route.fulfill({
  json: { pursuit: { ...appliedPursuit, job_id: 303, notes: route.request().postDataJSON().notes } },
}));

test("the Workspace recovers notes when autosave fails after leaving the editor", async ({ page }) => {
  let rejectFirstSave!: () => void;
  const held = new Promise<void>((resolve) => { rejectFirstSave = resolve; });
  let savedNotes: string | null = null;
  const writes: Array<{ notes: string; notes_was: string }> = [];
  await mockApi(page, "PUT", "/api/jobs/303/pursuit", async (route) => {
    const { notes, notes_was } = route.request().postDataJSON();
    writes.push({ notes, notes_was });
    if (writes.length === 1) {
      await held;
      return route.fulfill({ status: 503, json: { detail: "Unavailable" } });
    }
    savedNotes = notes;
    return route.fulfill({ json: { pursuit: { ...longPosting.pursuit, notes: savedNotes } } });
  });

  const { panel } = await openWorkspace(page, { card: { title: longPosting.title } });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({
    json: { ...longPosting, pursuit: { ...longPosting.pursuit, notes: savedNotes } },
  }));
  const reads = watchReads(page, "GET", "/api/jobs/303");
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  const draft = "Ask the recruiter about the interview timeline";
  await notes.click();
  await page.keyboard.insertText(draft);
  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect(notes).toHaveCount(0);
  rejectFirstSave();
  await expect(page.getByText(msg("applications-change-failed", { title: longPosting.title }))).toBeVisible();
  await expect.poll(() => reads.answered).toBeGreaterThan(0);

  await panel.getByRole("tab", { name: msg("role-job-detail-tab-workspace") }).click();
  await expect(notes).toHaveText(draft);
  await expect.poll(() => savedNotes).toBe(draft);
  expect(writes).toEqual([
    { notes: draft, notes_was: "" },
    { notes: draft, notes_was: "" },
  ]);
});

test("the notes' headings step down in size from the first level to the third, all above the text", async ({ page }) => {
  await answerNotesSaves(page);
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  await notes.click();
  await page.keyboard.type("# One");
  await page.keyboard.press("Enter");
  await page.keyboard.type("## Two");
  await page.keyboard.press("Enter");
  await page.keyboard.type("### Three");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Plain words with `code` in them");
  const size = (selector: string) => notes.locator(selector).first().evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  const [h1, h2, h3, text, code] = [await size("h1"), await size("h2"), await size("h3"), await size("p"), await size("code")];
  expect(h1).toBeGreaterThan(h2);
  expect(h2).toBeGreaterThan(h3);
  expect(h3).toBeGreaterThan(text);
  // Inline code is set apart by its face, not its size alone.
  const face = await notes.locator("code").evaluate((el) => getComputedStyle(el).fontFamily);
  const textFace = await notes.locator("p").first().evaluate((el) => getComputedStyle(el).fontFamily);
  expect(face).not.toBe(textFace);
  expect(code).toBeLessThanOrEqual(text);
});

/* Selected words show a bar of styles over them, as in Google Docs and
   Notion: it stands clear of the words, its buttons keep the selection, and
   ⌘K over them links them while ⌘K anywhere else is still the palette. */
/* The notes take a caret from the moment they are drawn. Their editor is a
   chunk of its own, asked for while the posting is read, so the Workspace
   draws it at once; drawn as plain text first and replaced a moment later,
   they would look ready and take no click and no key in between. */
test("the notes can be written in from the frame they are drawn in, with no plain-text stand-in before the editor", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  const { scroll } = await openLongPosting(page, { width: 1440, height: 1000 });
  await expect(scroll).toBeVisible();
  // The posting is read first, as it is when a role opens from the Board.
  await page.waitForLoadState("networkidle");
  const seen = await page.evaluate(() => new Promise<{ drawn: number; editable: number }>((resolve) => {
    const tab = [...document.querySelectorAll<HTMLElement>('[role="tab"]')].find((one) => one.id === "jd-tab-workspace")!;
    const start = performance.now();
    let drawn = -1;
    const watch = new MutationObserver(() => {
      const notes = document.querySelector<HTMLElement>(".app-ws-notes");
      if (notes && drawn < 0) drawn = performance.now() - start;
      if (notes?.isContentEditable) {
        watch.disconnect();
        resolve({ drawn, editable: performance.now() - start });
      }
    });
    watch.observe(document.body, { subtree: true, childList: true, attributes: true });
    tab.click();
  }));
  expect(seen.editable - seen.drawn, `drawn at ${Math.round(seen.drawn)} ms, editable at ${Math.round(seen.editable)} ms`).toBeLessThan(50);
});

test("where the notes editor is still loading, a press on the notes is taken up by it: the caret is there and the words go in", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await mockApi(page, "PUT", "/api/jobs/303/pursuit", (route) => route.fulfill({
    json: { pursuit: { ...appliedPursuit, job_id: 303, notes: route.request().postDataJSON().notes } },
  }));
  // The editor's chunk on a slow line: the Workspace is opened by its address
  // and drawn before the chunk lands.
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  // The built chunk, or the source module the dev server serves.
  await page.route(/\/(assets\/NotesEditor-[^/]+\.js|src\/features\/applications\/NotesEditor\.tsx)(\?.*)?$/, async (route) => {
    await held;
    await route.fallback();
  });
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await page.goto("/company/apple/job/303?tab=workspace");
  const standIn = detail(page).locator(".jd-main .app-ws-notes");
  await expect(standIn).toBeVisible();
  expect(await standIn.evaluate((el) => (el as HTMLElement).isContentEditable), "the stand-in is plain text").toBe(false);
  await standIn.click();
  release();
  const notes = detail(page).getByRole("textbox", { name: msg("applications-notes-label") });
  await expect(notes).toBeFocused();
  await page.keyboard.type("Ask Sam about the team");
  await expect(notes).toHaveText("Ask Sam about the team");
});

test("a press on the loading notes is let go when the person goes on to write elsewhere: the editor does not take the keyboard back", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/(assets\/NotesEditor-[^/]+\.js|src\/features\/applications\/NotesEditor\.tsx)(\?.*)?$/, async (route) => {
    await held;
    await route.fallback();
  });
  await mockGet(page, "/api/applications/303/activity", (route) => route.fulfill({ json: { items: [] } }));
  await openLongPosting(page, { width: 1440, height: 1000 });
  await page.goto("/company/apple/job/303?tab=workspace");
  const standIn = detail(page).locator(".jd-main .app-ws-notes");
  await expect(standIn).toBeVisible();
  await standIn.click();
  const comment = detail(page).getByRole("textbox", { name: msg("applications-comment-label") });
  await comment.click();
  await page.keyboard.type("Called");
  release();
  await expect(detail(page).getByRole("textbox", { name: msg("applications-notes-label") })).toBeVisible();
  await expect(comment, "the keyboard stays where the person is writing").toBeFocused();
  await page.keyboard.type(" back");
  await expect(comment).toHaveValue("Called back");
});

/* The Workspace leaves the page with its tab: what was typed in it is the only
   copy until it is saved. */
test("words typed in the Workspace and not saved are there after a look at the posting, and save from there", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const posted: unknown[] = [];
  await mockApi(page, "POST", "/api/jobs/303/pursuit/comments", (route, request) => {
    posted.push(request.postDataJSON());
    return route.fulfill({ status: 503, json: { detail: "busy" } });
  });
  const { panel } = await openWorkspace(page, { card: { steps: [stepFixture({ id: 41, text: "Send the portfolio", due: null })] } });
  const comment = panel.getByRole("textbox", { name: msg("applications-comment-label") });
  const step = panel.getByRole("textbox", { name: msg("applications-ws-next-add") });
  const edit = panel.getByRole("textbox", { name: msg("applications-ws-next-edit", { step: "Send the portfolio" }) });
  await comment.fill("The recruiter said the team is remote");
  await step.fill("Ask about the on-call rota");
  await panel.getByRole("button", { name: msg("applications-ws-next-edit", { step: "Send the portfolio" }) }).click();
  await expect(edit).toBeFocused();
  await edit.fill("Send the portfolio today");

  await panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect(panel.locator(".app-ws")).toHaveCount(0);
  const back = panel.getByRole("tab", { name: msg("role-job-detail-tab-workspace") });
  await back.click();

  await expect(comment).toHaveValue("The recruiter said the team is remote");
  await expect(step).toHaveValue("Ask about the on-call rota");
  await expect(edit).toHaveValue("Send the portfolio today");
  await expect(back, "the keyboard stays on the tab that was pressed").toBeFocused();

  await comment.press("Enter");
  await expect.poll(() => posted).toEqual([{ body: "The recruiter said the team is remote" }]);
  await expect(page.getByText(msg("applications-comment-failed"))).toBeVisible();
  await expect(comment, "a comment that did not save stays").toHaveValue("The recruiter said the team is remote");
});

/* The bar is placed over the selection's start. In a drag upward that is
   where the pointer is, so a bar shown while the button is still down comes
   up under the pointer, and the selection stops on it. */
test("the style bar waits for the mouse's release, so a selection dragged upward reaches where the pointer goes", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await mockApi(page, "PUT", "/api/jobs/303/pursuit", (route) => route.fulfill({
    json: { pursuit: { ...appliedPursuit, job_id: 303, notes: route.request().postDataJSON().notes } },
  }));
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  const bar = page.getByRole("toolbar", { name: msg("applications-notes-bar") });
  await notes.click();
  for (const line of ["First line of the notes, the one the drag ends in", "Second line, in between", "Third line of the notes, where the drag begins"]) {
    await page.keyboard.type(line);
    await page.keyboard.press("Enter");
  }
  const first = (await notes.getByText("First line of the notes").boundingBox())!;
  const third = (await notes.getByText("Third line of the notes").boundingBox())!;
  const from = { x: third.x + 220, y: third.y + third.height / 2 };
  const to = { x: first.x + 40, y: first.y + first.height / 2 };
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  const sizes: number[] = [];
  for (let step = 1; step <= 12; step++) {
    await page.mouse.move(from.x + ((to.x - from.x) * step) / 12, from.y + ((to.y - from.y) * step) / 12);
    // Slower than the bar's own wait, so it would have come up by now.
    await page.waitForTimeout(140);
    await expect(bar, `step ${step}: no bar while the button is down`).toBeHidden();
    sizes.push(await page.evaluate(() => getSelection()!.toString().length));
  }
  expect(sizes.every((size, at) => at === 0 || size >= sizes[at - 1]), `the selection only grew: ${sizes.join(", ")}`).toBe(true);
  const dragged = await page.evaluate(() => getSelection()!.toString());
  expect(dragged.startsWith("line of the notes, the one the drag ends in") || dragged.includes("the one the drag ends in"), dragged).toBe(true);
  expect(dragged).toContain("Second line, in between");

  // Released, the bar comes up over the selection, which is kept.
  await page.mouse.up();
  await expect(bar).toBeVisible();
  expect(await page.evaluate(() => getSelection()!.toString())).toBe(dragged);
  const words = (await page.evaluate(() => getSelection()!.getRangeAt(0).getBoundingClientRect().toJSON())) as DOMRect;
  const box = (await bar.boundingBox())!;
  expect(box.y + box.height, "above the words, not over them").toBeLessThanOrEqual(words.y + 1);
});

/* The editor makes a drag selection itself, from where the pointer is over
   the text. A pointer that leaves the page on the way, as a drag to select
   everything does, takes the selection to the text's nearest edge, as in a
   native text field: above or past the start, the start; below or past the
   end, the end; beside a line, that line's near end. */
test("a selection dragged out of the notes reaches the text's nearest edge and drops none of it", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await mockApi(page, "PUT", "/api/jobs/303/pursuit", (route) => route.fulfill({
    json: { pursuit: { ...appliedPursuit, job_id: 303, notes: route.request().postDataJSON().notes } },
  }));
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  const bar = page.getByRole("toolbar", { name: msg("applications-notes-bar") });
  const lines = [
    "First line of the notes, where a drag to select everything ends",
    "Second line, in between",
    "Third line of the notes, where the drag begins",
  ];
  await notes.click();
  await page.keyboard.type(lines.join("\n"));

  /** Where a line's words start and end, from the text itself. */
  const ends = (line: number) => notes.locator("p").nth(line).evaluate((p) => {
    const words = document.createRange();
    words.selectNodeContents(p);
    const box = words.getBoundingClientRect();
    return { start: { x: box.left + 1, y: box.top + box.height / 2 }, end: { x: box.right - 1, y: box.top + box.height / 2 } };
  });
  const selected = () => page.evaluate(() => getSelection()!.toString().replace(/\s+/g, " ").trim());
  type Point = { x: number; y: number };
  // A press inside a selection would carry its words away instead, so each
  // drag starts from a caret, placed by a click well clear of the press that
  // follows: a second press near the first would select by words.
  const drag = async (caret: Point, from: Point, to: Point) => {
    await page.mouse.click(caret.x, caret.y);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 16 });
    await page.mouse.up();
  };
  const box = (await notes.boundingBox())!;

  // From the end of the last line out past the page's top left corner: all of it.
  await drag((await ends(0)).end, (await ends(2)).end, { x: box.x - 40, y: box.y - 40 });
  expect(await selected()).toBe(lines.join(" "));
  // The bar comes up over the selection, and styles every word of it.
  await expect(bar).toBeVisible();
  await bar.getByRole("button", { name: msg("applications-notes-style-bold") }).click();
  await expect(notes.locator("strong")).toHaveText(lines);

  // From the start out past the bottom right corner: all of it.
  await drag((await ends(2)).end, (await ends(0)).start, { x: box.x + box.width + 40, y: box.y + box.height + 40 });
  expect(await selected()).toBe(lines.join(" "));

  // Out to the left, level with the middle line: to that line's start, no further.
  await drag((await ends(0)).end, (await ends(1)).end, { x: box.x - 40, y: (await ends(1)).end.y });
  expect(await selected()).toBe(lines[1]);

  // A press on the block's grip still moves the block, after a drag in its text.
  const names = () => panel.locator("[data-section] .app-ws-label").allTextContents();
  const NOTES = msg("applications-notes-title");
  const ACTIVITY = msg("applications-feed-title");
  expect((await names()).slice(0, 2)).toEqual([NOTES, ACTIVITY]);
  const activity = panel.getByRole("region", { name: ACTIVITY });
  const activityBox = (await activity.boundingBox())!;
  await panel.getByRole("button", { name: msg("applications-ws-move", { section: NOTES }) })
    .dragTo(activity, { targetPosition: { x: 40, y: activityBox.height - 12 } });
  await expect.poll(async () => (await names()).slice(0, 2)).toEqual([ACTIVITY, NOTES]);
});

test("selected words show a bar over them that styles and links them, and ⌘K elsewhere is still the palette", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const saves: string[] = [];
  await mockApi(page, "PUT", "/api/jobs/303/pursuit", (route) => {
    const { notes: written } = route.request().postDataJSON();
    saves.push(written);
    return route.fulfill({ json: { pursuit: { ...appliedPursuit, job_id: 303, notes: written } } });
  });
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  const bar = page.getByRole("toolbar", { name: msg("applications-notes-bar") });
  await notes.click();
  await page.keyboard.type("Ask Sam about the team");
  await expect(bar, "a caret alone selects nothing to style").toHaveCount(0);

  await notes.getByText("Ask Sam about the team").dblclick({ position: { x: 40, y: 8 } });
  await expect(bar).toBeVisible();
  await expect(bar).toBeInViewport();
  const word = await page.evaluate(() => getSelection()!.toString());
  expect(word).toBe("Sam");
  // Above the words, not over them.
  const words = (await page.evaluate(() => getSelection()!.getRangeAt(0).getBoundingClientRect().toJSON())) as DOMRect;
  const barBox = (await bar.boundingBox())!;
  expect(barBox.y + barBox.height).toBeLessThanOrEqual(words.y);

  await bar.getByRole("button", { name: msg("applications-notes-style-bold") }).click();
  await expect(bar.getByRole("button", { name: msg("applications-notes-style-bold") })).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => getSelection()!.toString()), "the words stay selected").toBe("Sam");
  await expect.poll(() => saves.at(-1)).toMatch(/^Ask \*\*Sam\*\* about the team/);

  const palette = page.getByRole("dialog", { name: "Command palette" });
  await page.keyboard.press("ControlOrMeta+k");
  const field = bar.getByRole("textbox", { name: msg("applications-notes-link-field") });
  await expect(field).toBeFocused();
  await expect(palette).toHaveCount(0);
  await field.fill("careers.example.com/team");
  await field.press("Enter");
  await expect(notes).toBeFocused();
  await expect.poll(() => saves.at(-1)).toMatch(/^Ask \[\*\*Sam\*\*\]\(https:\/\/careers\.example\.com\/team\) about the team/);

  // Escape lets go of the words; the role stays open.
  await page.keyboard.press("Escape");
  await expect(bar).toHaveCount(0);
  await expect(notes).toBeVisible();
  await expect(page).toHaveURL(/\/job\/303/);

  // With nothing selected, ⌘K is the palette's, from the page as anywhere.
  await page.keyboard.press("ControlOrMeta+k");
  await expect(palette).toBeVisible();
});

/* The guide promises that each mark it lists, typed at the start of a line,
   makes its block: every row is typed into the page and checked. */
test("each mark the formatting guide lists makes its block at the start of a line", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await answerNotesSaves(page);
  const { panel } = await openWorkspace(page);
  await panel.getByRole("button", { name: msg("applications-notes-help") }).click();
  const guide = page.getByRole("dialog", { name: msg("applications-notes-help-title") });
  await expect(guide).toBeVisible();
  await expect(guide).toBeInViewport();
  const rows = await guide.locator("dl").first().locator(":scope > div").evaluateAll((divs) =>
    divs.map((row) => [row.querySelector("dt")!.textContent ?? "", row.querySelector("dd")!.textContent ?? ""] as const));
  const made: Record<string, string> = {
    [msg("applications-notes-block-heading", { level: 1 })]: "h1",
    [msg("applications-notes-block-heading", { level: 2 })]: "h2",
    [msg("applications-notes-block-heading", { level: 3 })]: "h3",
    [msg("applications-notes-block-bullets")]: "ul:not([data-type]) > li",
    [msg("applications-notes-block-numbers")]: "ol > li",
    [msg("applications-notes-block-checklist")]: "ul[data-type='taskList'] > li",
    [msg("applications-notes-block-quote")]: "blockquote",
    [msg("applications-notes-block-divider")]: "hr",
  };
  expect(rows.map(([name]) => name).sort()).toEqual(Object.keys(made).sort());
  await page.keyboard.press("Escape");
  await expect(guide).toHaveCount(0);

  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  await notes.click();
  for (const [name, mark] of rows) {
    // Two Enters leave whatever block the last line made, for plain text.
    await page.keyboard.press("Enter");
    await page.keyboard.press("Enter");
    const words = `Made by ${mark}`;
    await page.keyboard.type(made[name] === "hr" ? mark : `${mark} ${words}`);
    const block = notes.locator(made[name]);
    if (made[name] === "hr") await expect(block, name).toHaveCount(1);
    else await expect(block.filter({ hasText: words }), name).toHaveCount(1);
  }
});

test("done steps fold under the open ones and read as done when opened", async ({ page }) => {
  const done = [
    stepFixture({ id: 31, text: "Call the recruiter", done_at: new Date(Date.now() - DAY).toISOString() }),
    stepFixture({ id: 32, text: "Tailor the CV", done_at: new Date(Date.now() - 3 * DAY).toISOString() }),
  ];
  const { panel } = await openWorkspace(page, { card: { next_action: "Email the recruiter", next_action_due: tomorrowNoon() }, done });
  const toggle = panel.getByRole("button", { name: msg("applications-ws-next-done-fold", { count: 2 }) });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(panel.getByText("Call the recruiter")).toHaveCount(0);
  await toggle.click();
  const words = panel.locator(".app-ws-done .app-ws-step-words");
  await expect(words).toHaveText(["Call the recruiter", "Tailor the CV"]);
  const open = panel.locator(".app-ws-step-list").first().locator(".app-ws-step-words").first();
  const look = async (el: Locator) => el.evaluate((node) => ({ line: getComputedStyle(node).textDecorationLine, color: getComputedStyle(node).color }));
  const doneLook = await look(words.first());
  const openLook = await look(open);
  expect(doneLook.line, "a done step is struck through").toContain("line-through");
  expect(openLook.line, "an open step is not").not.toContain("line-through");
  expect(doneLook.color, "a done step is in the quiet ink").not.toBe(openLook.color);
  // The done tick shows its check at rest; the open one is empty until pointed at.
  const tick = (step: string) => panel.getByRole("button", { name: msg("applications-upnext-done-label", { step }) });
  const check = (button: Locator) => button.evaluate((el) => getComputedStyle(el).color);
  expect(await check(tick("Call the recruiter"))).not.toBe("rgba(0, 0, 0, 0)");
  expect(await check(tick("Email the recruiter"))).toBe("rgba(0, 0, 0, 0)");
  // Under the pointer, a done tick keeps its ticked paint.
  const paint = (button: Locator) => button.evaluate((el) => {
    const style = getComputedStyle(el);
    return [style.backgroundColor, style.borderColor, style.color];
  });
  const atRest = await paint(tick("Call the recruiter"));
  await tick("Call the recruiter").hover();
  await page.evaluate(() => { for (const animation of document.getAnimations()) animation.finish(); });
  expect(await paint(tick("Call the recruiter"))).toEqual(atRest);
});

test("a / in the notes offers the blocks by name in reach of the pointer, and a picked checklist is saved as Markdown", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the keyboard covers the menu");
  await answerNotesSaves(page);
  const { panel } = await openWorkspace(page);
  const notes = panel.getByRole("textbox", { name: msg("applications-notes-label") });
  await notes.click();
  await page.keyboard.type("/");
  const menu = page.getByRole("listbox", { name: msg("applications-notes-blocks") });
  await expect(menu).toBeVisible();
  await expect(menu).toBeInViewport();
  await expect(menu.getByRole("option")).toHaveCount(9);
  // The role is a dialog over the page: the menu takes the pointer all the same.
  const saved = page.waitForRequest((request) => request.method() === "PUT" && request.url().endsWith("/api/jobs/303/pursuit"));
  await menu.getByRole("option", { name: new RegExp(`^${msg("applications-notes-block-checklist")}`) }).click();
  await expect(menu).toHaveCount(0);
  await page.keyboard.type("Ask about the team");
  const box = notes.getByRole("checkbox", { name: msg("applications-notes-check", { line: "Ask about the team", checked: "no" }) });
  await expect(box).toBeVisible();
  // The box stands on its line's first line, not above it.
  const line = (await notes.getByText("Ask about the team", { exact: true }).boundingBox())!;
  const tick = (await box.boundingBox())!;
  expect(tick.x + tick.width, "the box sits before its words").toBeLessThanOrEqual(line.x);
  expect(Math.abs(tick.y + tick.height / 2 - (line.y + line.height / 2)), "on the same line").toBeLessThan(line.height / 2);
  // Markdown's own marks make a block too.
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("## Questions");
  await expect(notes.getByRole("heading", { level: 2, name: "Questions" })).toBeVisible();
  expect(JSON.parse((await saved).postData() ?? "{}").notes).toMatch(/^- \[ \] Ask about the team/);
});

test("the activity shows under the rows, and a month's divider holds under the tabs while its month passes", async ({ page }) => {
  // Mid-month, so the first month holds enough entries to scroll under the
  // tabs; on a month's first day it would hold one.
  const now = new Date(2026, 10, 20, 12, 0).getTime();
  await page.clock.setFixedTime(now);
  const items = Array.from({ length: 60 }, (_, n) => ({
    kind: "comment", id: 2000 + n, created_at: new Date(now - n * DAY).toISOString(), actor: "user", source: "app",
    body: `Note ${n}: what the recruiter said, and what to send before the next round.`, edited_at: null,
  }));
  const { panel, scroll } = await openWorkspace(page, { items, size: { width: 1440, height: 900 } });
  const feed = panel.getByRole("region", { name: msg("applications-feed-title") });
  // One stream: no switch between kinds of entry.
  await expect(feed.locator("button[aria-pressed]")).toHaveCount(0);
  await expect(feed.getByRole("textbox", { name: msg("applications-comment-label") })).toBeVisible();

  // The notes run a day apart back from the real clock, so the current month
  // may hold a single note; the month before it is always a whole one.
  const first = feed.locator(".app-feed-month").nth(1);
  const divider = first.locator(".app-feed-divider");
  // Scroll until that month's entries pass under the tabs.
  const reach = await first.evaluate((el) => el.getBoundingClientRect().top + el.getBoundingClientRect().height / 2);
  const top = (await scroll.boundingBox())!.y;
  await scrollPosting(scroll, await scroll.evaluate((el) => el.scrollTop) + reach - top);
  const tabs = (await panel.locator(".jd-tabs").boundingBox())!;
  const held = (await divider.boundingBox())!;
  expect(held.y, "under the tabs, not under the bar").toBeCloseTo(tabs.y + tabs.height, 0);
  await expect(divider).toBeInViewport();
  // It stands on the posting page's own ground, the cover's: the ground of
  // another surface shows as a band across the page.
  const grounds = await divider.evaluate((el) => {
    const of = (node: Element) => {
      const style = getComputedStyle(node);
      return { color: style.backgroundColor, image: style.backgroundImage };
    };
    return { divider: of(el), page: of(el.closest(".cover")!) };
  });
  expect(grounds.divider, "the divider stands on the page's own ground").toEqual(grounds.page);
});

/* With motion on, a month divider first painted while the posting is still
   coming in lands on the page's own pixels, then and after: an element that
   imitates the page's ground under an element in motion paints the wash
   against its own box, and the browser keeps that paint once the motion ends.
   The motion is slowed and the feed held until the posting is on screen, so
   the dividers are painted mid-entrance on any machine. */
test("a month divider painted while the posting comes in stands on the page's ground, during the entrance and after it", async ({ page, isMobile }) => {
  test.skip(isMobile, "the motion is slowed through Chromium's DevTools protocol");
  const now = Date.now();
  const items = [0, 20, 45, 75].map((days, n) => ({
    kind: "comment", id: 3000 + n, created_at: new Date(now - days * DAY).toISOString(), actor: "user", source: "app",
    body: `Note ${n}`, edited_at: null,
  }));
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await mockGet(page, "/api/applications/303/activity", async (route) => {
    await held;
    await route.fulfill({ json: { items } });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({ json: longPosting }));
  await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(now - 3 * DAY).toISOString() }),
  }) }));
  await mockGet(page, "/api/jobs/303/similar**", (route) => route.fulfill({ json: { scope: "cross", items: [] } }));
  const devtools = await page.context().newCDPSession(page);
  await devtools.send("Animation.enable");
  await devtools.send("Animation.setPlaybackRate", { playbackRate: 0.1 });

  await page.goto("/company/apple/job/303?tab=workspace");
  await page.locator(".cover").waitFor();
  release();
  const divider = detail(page).locator(".app-feed-divider").first();
  await divider.waitFor();
  // Nothing that imitates the page's ground has an ancestor in motion.
  const underMotion = await page.evaluate(() => {
    const moving = document.getAnimations().filter((animation) => {
      const effect = animation.effect as KeyframeEffect | null;
      return effect?.target != null && effect.pseudoElement == null
        && effect.getKeyframes().some((frame) => "transform" in frame || "opacity" in frame || "filter" in frame || "translate" in frame);
    }).map((animation) => (animation.effect as KeyframeEffect).target!);
    return [...document.querySelectorAll("*")]
      .filter((el) => getComputedStyle(el).backgroundAttachment.includes("fixed"))
      .filter((el) => moving.some((target) => target !== el && target.contains(el)))
      .map((el) => el.className.toString());
  });
  expect(underMotion, "no ground imitator is painted inside an element in motion").toEqual([]);
  expect(await groundStray(page, divider), "while the posting comes in").toBeLessThanOrEqual(2);

  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running").length), { timeout: 10_000 }).toBe(0);
  expect(await groundStray(page, divider), "once the motion has ended").toBeLessThanOrEqual(2);
});

test("a role in the pipeline opened from the Radar reads on its posting tab, and Back names the Radar", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: new Date(Date.now() - 2 * DAY).toISOString() }),
  }) }));
  await page.goto("/");
  await page.getByText("Staff Product Manager, API").click();
  const panel = detail(page);
  await expect(panel.getByRole("tab", { name: msg("role-job-detail-tab-posting") })).toHaveAttribute("aria-selected", "true");
  await expect(page).not.toHaveURL(/tab=/);
  await expect(panel.getByRole("button", { name: /in the list/i }), "the posting has no stepping").toHaveCount(0);
  const back = panel.getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-nav-radar") }) });
  await expect(back).toHaveText(msg("shell-nav-radar"));
  await back.click();
  await expect(panel).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
});

/* Opened from a list, a posting stays one posting: nothing in the bar steps
   to the rows around it, J and K do nothing on it, and Back returns to the
   list. */
test("a posting opened from the board has no way to step to another row, and Back returns to the board", async ({ page }) => {
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: twoJobList }));
  await page.goto("/");
  await page.getByText(jobFixture.title).click();
  const panel = detail(page);
  await expect(page).toHaveURL(/\/company\/[^/]+\/job\/101$/);
  await expect(panel.getByRole("heading", { level: 1, name: jobFixture.title })).toBeVisible();
  await expect(panel.getByRole("group", { name: /place in the list/i }), "no pager in the bar").toHaveCount(0);
  await expect(panel.getByRole("button", { name: /(next|previous) in the list/i })).toHaveCount(0);
  await expect(panel.locator(".jd-pager")).toHaveCount(0);

  await page.keyboard.press("j");
  await page.keyboard.press("k");
  await expect(page, "J and K stay on this posting").toHaveURL(/\/job\/101$/);
  await expect(panel.getByRole("heading", { level: 1, name: jobFixture.title })).toBeVisible();

  await panel.getByRole("button", { name: msg("role-job-detail-back-2") }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(panel).toHaveCount(0);
});

/* The read ends on the way on: two steps in the order they are done, Tailor
   your CV, then Apply on the employer's site. Each is a raised row whose whole
   area is its one control; neither is a filled button, so the bar's Apply
   stays the page's one primary. */
const TAILOR = msg("role-job-detail-next-tailor-title");
const APPLY_ON = msg("role-job-detail-next-apply-title", { company: "OpenAI" });

/** Serves a new tab a stand-in for the employer's page, so nothing leaves the
 *  test, and calls `seen` when the tab asks for it. */
async function standInEmployer(page: Page, seen: () => void = () => {}) {
  await page.context().route("https://example.test/**", (route) => {
    seen();
    return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>employer</title>" });
  });
}

/** The person's assistant as the engine reports it. */
async function assistant(page: Page, connected: boolean) {
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({ json: {
    ...agentAccessFixture, enabled: connected, allow_writes: true,
    apps: agentAccessFixture.apps.map((app) => (app.app === "claude-code" && connected ? { ...app, connection: "connected" } : app)),
  } }));
}

test("a posting ends on two numbered steps, Tailor your CV then Apply on the employer's site", async ({ page }) => {
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  const end = panel.locator(".jd-end");
  await expect(end.getByRole("heading", { name: msg("role-job-detail-next-kicker") })).toBeVisible();
  await expect(end).toContainText(msg("role-job-detail-next-saves"));
  const steps = end.getByRole("listitem");
  await expect(steps).toHaveCount(2);
  await expect(steps.nth(0).getByRole("button", { name: TAILOR })).toBeVisible();
  const apply = steps.nth(1).getByRole("link", { name: APPLY_ON });
  await expect(apply).toHaveAttribute("href", jobFixture.url);
  await expect(apply).toHaveAttribute("target", "_blank");
  // The step to take next is lit; neither is the page's primary.
  await expect(steps.nth(0)).toHaveAttribute("data-next", "");
  await expect(steps.nth(1)).not.toHaveAttribute("data-next", "");
  await expect(panel.locator(".ui-btn-primary")).toHaveCount(1);
  await expect(end.locator(".ui-btn-primary")).toHaveCount(0);
  // A ground and an edge at rest, not only under a pointer.
  const ground = await steps.nth(1).evaluate((row) => {
    const style = getComputedStyle(row);
    return { border: style.borderTopWidth, background: style.backgroundColor };
  });
  expect(ground.border).not.toBe("0px");
  expect(ground.background).not.toBe("rgba(0, 0, 0, 0)");
  const after = await end.evaluate((footer) => {
    const text = footer.previousElementSibling!.getBoundingClientRect();
    return { last: footer.parentElement!.lastElementChild === footer, gap: footer.getBoundingClientRect().top - text.bottom };
  });
  expect(after.last, "the read ends on it").toBe(true);
  expect(after.gap, "after the employer's text").toBeGreaterThanOrEqual(0);
});

test("Apply opens the employer's form at the click and saves the role behind it, from the bar and from the end", async ({ page }) => {
  let writes = 0;
  await mockApi(page, "PUT", "/api/jobs/101/favorite", (route) => {
    writes += 1;
    return route.fulfill({ json: { job_id: 101, is_favorite: true } });
  });
  let asked = 0;
  await standInEmployer(page, () => { asked += 1; });
  await page.goto("/company/openai/job/101");
  const panel = detail(page);

  // The end's step: a press on its go target, at the row's far end, is the step's.
  const step = panel.locator(".jd-end").getByRole("listitem").nth(1);
  await step.scrollIntoViewIfNeeded();
  const at = await step.evaluate((row) => {
    const own = row.getBoundingClientRect();
    const go = row.querySelector(".jd-next-go")!.getBoundingClientRect();
    return { x: go.left - own.left + go.width / 2, y: go.top - own.top + go.height / 2 };
  });
  const fromEnd = page.waitForEvent("popup");
  // A click on the row lands on the link's stretched target: the row is the step.
  await step.click({ position: at });
  const tab = await fromEnd;
  await tab.waitForURL(jobFixture.url);
  expect(asked).toBe(1);
  await expect.poll(() => writes, { message: "the role is saved" }).toBe(1);
  await expect(page, "the posting stays open here").toHaveURL(/\/job\/101$/);
  await expect(panel.locator(".jd-end")).not.toContainText(msg("role-job-detail-next-saves"));
  await tab.close();

  // Saved now: the bar's Apply opens the form without writing again.
  const fromBar = page.waitForEvent("popup");
  await panel.locator(".cover-bar").getByRole("link", { name: VIEW_APPLY }).click();
  await (await fromBar).close();
  expect(writes, "already saved: no second write").toBe(1);
});

test("with no assistant set up, Tailor CV offers to connect one instead of a sentence", async ({ page }) => {
  await assistant(page, false);
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true } }));
  await page.goto("/company/openai/job/101");
  await detail(page).locator(".jd-end").getByRole("button", { name: TAILOR }).click();
  const handOff = page.getByRole("dialog", { name: msg("role-job-detail-tailor-heading") });
  await expect(handOff.getByRole("link", { name: msg("role-job-detail-tailor-connect-link") })).toHaveAttribute("href", "/settings/intelligence#assistant-apps");
  await expect(handOff).not.toContainText("roleband");
  await expect(handOff.locator(".ui-copy-field")).toHaveCount(0);
});

test("when the engine cannot say whether an assistant is set up, Tailor CV offers both the sentence and the way to connect one", async ({ page }) => {
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({ status: 500, json: { detail: "down" } }));
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true } }));
  await page.goto("/company/openai/job/101");
  await detail(page).locator(".jd-end").getByRole("button", { name: TAILOR }).click();
  const handOff = page.getByRole("dialog", { name: msg("role-job-detail-tailor-heading") });
  const sentence = msg("role-job-detail-tailor-sentence", { id: 101, title: jobFixture.title, company: "OpenAI" });
  await expect(handOff.getByRole("button", { name: msg("shared-copy-text", { text: sentence }) })).toBeVisible();
  await expect(handOff.getByRole("link", { name: msg("role-job-detail-tailor-connect-link") })).toHaveAttribute("href", "/settings/intelligence#assistant-apps");
  await expect(handOff, "unknown is not 'none': the connect sentence stays out").not.toContainText(msg("role-job-detail-tailor-connect"));
});

test("an applied role ends on nothing, and the bar keeps only its tools", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  await expect(panel.locator(".jd-hero h1")).toHaveText(jobFixture.title);
  await expect(panel.locator(".jd-end"), "applied: nothing to suggest").toHaveCount(0);
  const bar = panel.locator(".cover-bar");
  await expect(bar.getByRole("link", { name: VIEW_APPLY })).toHaveCount(0);
  await expect(bar.getByRole("button", { name: /tailor/i })).toHaveCount(0);
  await expect(bar.getByRole("button", { name: "Compare", exact: true })).toBeVisible();
});

/* The bar holds the two tools and Apply, in the pipeline or not: Tailor CV is
   a step on the way to applying, offered at the end of the read. */
for (const inPipeline of [false, true]) {
  test(`the bar holds Compare, the star and Apply, and Tailor CV waits at the end: ${inPipeline ? "in the pipeline" : "off it"}`, async ({ page }) => {
    if (inPipeline) {
      await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true } }));
      await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
        application: applicationCardFixture({ stage: "researching", stage_since: new Date().toISOString() }),
      }) }));
    }
    await page.goto("/company/openai/job/101");
    const panel = detail(page);
    const bar = panel.locator(".cover-bar");
    await expect(bar.getByRole("link", { name: VIEW_APPLY })).toBeVisible();
    const star = inPipeline ? stageStar(msg("taxonomy-stage-researching")) : msg("jobs-save");
    await expect(bar.getByRole("button", { name: star, exact: true })).toBeVisible();
    await expect(bar.locator(".jd-bar-actions").getByRole("button")).toHaveCount(2);
    await expect(bar.getByRole("button", { name: /tailor/i })).toHaveCount(0);
    await expect(panel.locator(".jd-end").getByRole("button", { name: TAILOR })).toBeVisible();
  });
}

/* On a wide window the bar spans the window while the text stops at its width
   step: the bar's actions end on the text's right edge, and Back keeps the
   window's edge, so the title still rises into the bar on the heading's line. */
test("on a wide window the bar's actions end on the text's edge and Back keeps the window's", async ({ page }) => {
  await page.setViewportSize({ width: 2000, height: 1000 });
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  const apply = (await panel.locator(".cover-bar").getByRole("link", { name: VIEW_APPLY }).boundingBox())!;
  const textEnd = await panel.locator(".jd-container").evaluate((frame) =>
    frame.getBoundingClientRect().right - parseFloat(getComputedStyle(frame).paddingRight));
  expect(apply.x + apply.width, "Apply ends where the text ends").toBeCloseTo(textEnd, 0);
  const back = (await panel.getByRole("button", { name: new RegExp(`^${msg("role-job-detail-back-2")}`) }).first().boundingBox())!;
  expect(back.x, "Back stays at the window's edge").toBeLessThan(40);
});

/* A message on a posting belongs to the text it reports on: it ends where the
   bar's Apply ends, and never reaches out of the side column above it. A phone
   has one column and the nav at its foot, so the message spans it. */
test("a message on a posting ends where Apply ends, inside the side column, at every width", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true } }));
  const application = (stage: "saved" | "researching") => applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage, stage_since: new Date().toISOString() }),
  });
  let stage: "saved" | "researching" = "saved";
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: application(stage) }));
  await mockApi(page, "PUT", "/api/jobs/101/pursuit", (route) => {
    stage = "researching";
    return route.fulfill({ json: { pursuit: { ...appliedPursuit, stage }, move_id: 7 } });
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  await panel.getByRole("button", { name: stageStar(msg("taxonomy-stage-saved")), exact: true }).click();
  await page.getByRole("dialog", { name: STAGE_MENU }).getByRole("button", { name: new RegExp(`^${msg("taxonomy-stage-researching")}`) }).click();
  const said = page.getByRole("status").filter({ hasText: msg("applications-moved", { title: jobFixture.title, stage: msg("taxonomy-stage-researching") }) });
  await expect(said).toBeVisible();
  // A message that holds the keyboard does not time out; one under the pointer
  // would, once a change of the window moved it away.
  await said.getByRole("button", { name: msg("applications-move-undo") }).focus();

  const edges = async () => {
    const [message, apply, column] = await Promise.all([
      said.boundingBox(), panel.locator(".cover-bar").getByRole("link", { name: VIEW_APPLY }).boundingBox(), panel.locator(".jd-aside").boundingBox(),
    ]);
    return { pastApply: Math.round(message!.x + message!.width - apply!.x - apply!.width), beforeColumn: Math.max(0, Math.round(column!.x - message!.x)) };
  };
  for (const width of [1440, 1100, 1280, 1728, 2000, 2560]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(edges, `at ${width}`).toEqual({ pastApply: 0, beforeColumn: 0 });
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(async () => {
    const box = (await said.boundingBox())!;
    const [before, after] = [box.x, 390 - box.x - box.width];
    return before < 20 && Math.abs(before - after) <= 1;
  }, "a phone's message spans the screen, with the same room on both sides").toBe(true);

  // The place is the posting's: the next screen's messages have the corner again.
  await page.setViewportSize({ width: 2000, height: 900 });
  const fromCorner = () => page.locator(".ui-toast-host").evaluate((el) => getComputedStyle(el).right);
  await expect.poll(fromCorner).toBe("304px");
  await panel.getByRole("button", { name: new RegExp(`^${msg("role-job-detail-back-2")}`) }).first().click();
  await expect(panel).toBeHidden();
  await expect.poll(fromCorner).toBe("28px");
});

/** The roles the posting `id` lists under More like this: just `to`. */
async function mockSimilarTo(page: Page, id: number, to: object) {
  await mockGet(page, `/api/jobs/${id}/similar**`, (route) => route.fulfill({ json: {
    scope: new URL(route.request().url()).searchParams.get("scope"),
    items: [{ ...to, score: 0.9 }],
  } }));
}

/* Following a link to another posting turns the posting inside a cover that
   stays open. While the next one loads the one on show stays, for the eye only;
   the screen is never emptied to a loading line, the bar keeps its controls,
   and the new posting opens at its top. */
test("the next posting turns in place: one cover, no loading line, the old posting stays until the new one is ready", async ({ page }) => {
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: twoJobList }));
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await mockGet(page, "/api/jobs/202", async (route) => {
    await held;
    await route.fulfill({ json: { ...jobFixture2, description_text: "Second posting.\n\n".repeat(80) } });
  });
  await mockGet(page, "/api/jobs/101", (route) =>
    route.fulfill({ json: { ...jobFixture, description_text: "First posting.\n\n".repeat(80) } }));
  await mockSimilarTo(page, 101, jobFixture2);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByText(jobFixture.title).click();
  const panel = detail(page);
  const title = panel.locator(".jd-hero h1");
  await expect(title).toHaveText(jobFixture.title);

  const cover = panel.locator(".cover");
  const scroll = panel.locator(".cover-scroll");
  await cover.evaluate((el: HTMLElement) => { el.dataset.opened = "once"; });
  await page.evaluate(() => {
    const seen = window as unknown as { loadingLines: number };
    seen.loadingLines = 0;
    new MutationObserver(() => {
      if (document.querySelector(".cover .loading")) seen.loadingLines += 1;
    }).observe(document.body, { childList: true, subtree: true });
  });
  await scroll.evaluate((el) => { el.scrollTop = 500; });
  const apply = panel.getByRole("link", { name: VIEW_APPLY });
  await expect(apply).toHaveAttribute("href", jobFixture.url);

  const waiting = panel.locator(".jd-waiting");
  await expect(waiting, "nothing is on its way").toHaveCount(0);
  // Clicked where it stands: a pointer would first scroll the row into view,
  // and move the place the first posting is read to.
  await panel.locator(".similar-row").first().dispatchEvent("click");
  await expect(page).toHaveURL(/\/job\/202$/);
  await expect(title, "the posting on show stays").toHaveText(jobFixture.title);
  await expect(panel.locator(".jd-container"), "for the eye only").toHaveAttribute("inert", "");
  await expect(panel.locator(".jd-bar-actions"), "its controls take no input").toHaveAttribute("inert", "");
  expect(await scroll.evaluate((el) => el.scrollTop), "and stays where it was read to").toBe(500);
  // A wait past a quick load's moment shows a line along the bar's foot.
  expect(await waiting.evaluate((el) => getComputedStyle(el).animationDelay), "never for a quick load").toBe("0.2s");
  await expect.poll(() => waiting.evaluate((el) => getComputedStyle(el).opacity)).toBe("1");
  const bar = (await panel.locator(".cover-bar").boundingBox())!;
  const line = (await waiting.boundingBox())!;
  expect(line.width, "the bar's width").toBeCloseTo(bar.width, 0);
  expect(line.y + line.height, "at its foot").toBeCloseTo(bar.y + bar.height, 0);

  release();
  await expect(title).toHaveText(jobFixture2.title, FIRST_TURN);
  await expect(waiting, "gone once the posting has come").toHaveCount(0);
  await expect(panel.locator(".jd-container")).not.toHaveAttribute("inert", "");
  await expect(panel.getByRole("link", { name: VIEW_APPLY })).toHaveAttribute("href", jobFixture2.url);
  await expect.poll(() => scroll.evaluate((el) => el.scrollTop), { message: "the new posting opens at its top" }).toBe(0);
  await expect(cover, "the same cover, never opened again").toHaveAttribute("data-opened", "once");
  expect(await page.evaluate(() => (window as unknown as { loadingLines: number }).loadingLines)).toBe(0);
  // The turn leaves nothing behind it: a name left on the reading area would cancel the next one.
  await expect(page.locator("html")).not.toHaveAttribute("data-posting-turn");
  await expect.poll(() => scroll.evaluate((el: HTMLElement) => el.style.getPropertyValue("view-transition-name"))).toBe("");
});

/* The turn itself, where the browser has view transitions: the reading area
   alone is drawn apart, the new posting rises in, and
   under reduced motion the posting changes with no motion at all. */
test("a link to another posting turns the reading area; reduced motion turns nothing", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "the Docker WebKit is slow over its first turn, and the app gives it no second");
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: twoJobList }));
  await mockSimilarTo(page, 101, jobFixture2);
  await mockSimilarTo(page, 202, jobFixture);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByText(jobFixture.title).click();
  const panel = detail(page);
  const title = panel.locator(".jd-hero h1");
  await expect(title).toHaveText(jobFixture.title);

  // Long enough to be read while it runs.
  await page.addStyleTag({ content: "::view-transition-new(posting) { animation-duration: 20s !important; }" });
  const turning = () => page.evaluate(() => {
    const running = document.getAnimations().filter((one) => {
      const effect = one.effect as KeyframeEffect | null;
      return effect?.pseudoElement?.startsWith("::view-transition") ?? false;
    });
    const named = (name: string) => running.some((one) => (one.effect as KeyframeEffect).pseudoElement === name);
    return {
      way: document.documentElement.dataset.postingTurn ?? null,
      readingArea: named("::view-transition-new(posting)"),
      names: [...document.querySelectorAll<HTMLElement>("*")].filter((el) => el.style.getPropertyValue("view-transition-name")).map((el) => el.className),
    };
  });
  const finish = () => page.evaluate(() => document.getAnimations().forEach((one) => one.finish()));

  const follow = () => panel.locator(".similar-row").first().click();
  await follow();
  await expect.poll(turning).toEqual({ way: "open", readingArea: true, names: ["cover-scroll"] });
  await expect(title, "the new posting is what comes in").toHaveText(jobFixture2.title);
  await finish();
  await expect.poll(turning).toEqual({ way: null, readingArea: false, names: [] });

  await follow();
  await expect.poll(turning).toEqual({ way: "open", readingArea: true, names: ["cover-scroll"] });
  await finish();
  await expect(title).toHaveText(jobFixture.title);
  await expect.poll(turning).toEqual({ way: null, readingArea: false, names: [] });

  await page.emulateMedia({ reducedMotion: "reduce" });
  await follow();
  await expect(title).toHaveText(jobFixture2.title);
  expect(await turning(), "no turn was started").toEqual({ way: null, readingArea: false, names: [] });
});

/* A posting that is the page itself (reached by its link) has nothing under
   it: a link on it turns the page to the next posting in the same cover, and
   Back, by the bar or the browser, returns to the first where it was left. */
test("from a posting reached by its link, a similar role takes its place in the same cover, and Back returns to it", async ({ page }) => {
  await mockGet(page, "/api/jobs/101", (route) =>
    route.fulfill({ json: { ...jobFixture, description_text: "First posting.\n\n".repeat(80) } }));
  await mockGet(page, "/api/jobs/101/similar**", (route) => route.fulfill({ json: {
    scope: new URL(route.request().url()).searchParams.get("scope"),
    items: [{ ...jobFixture2, score: 0.9 }],
  } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/company/openai/job/101");
  const panel = detail(page);
  const title = panel.locator(".jd-hero h1");
  await expect(title).toHaveText(jobFixture.title);
  const cover = page.locator(".cover");
  const scroll = page.locator(".cover-scroll");
  await cover.evaluate((el: HTMLElement) => { el.dataset.opened = "once"; });
  await scroll.evaluate((el) => { el.scrollTop = 400; });

  // Clicked where it stands: a pointer would first scroll the row into view,
  // and move the place the first posting is left at.
  await panel.locator(".similar-row").first().dispatchEvent("click");
  await expect(page).toHaveURL(/\/company\/[^/]+\/job\/202$/);
  await expect(title).toHaveText(jobFixture2.title, FIRST_TURN);
  // Still the page, in the cover it opened in: nothing was stacked on it.
  await expect(page.getByRole("main", { name: /^Role:/ })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator(".cover")).toHaveCount(1);
  await expect(cover).toHaveAttribute("data-opened", "once");
  await expect.poll(() => scroll.evaluate((el) => el.scrollTop), { message: "the new posting opens at its top" }).toBe(0);

  // The bar's Back is the first posting, not the board, and where it was left.
  await panel.getByRole("button", { name: msg("role-job-detail-back-2") }).click();
  await expect(page).toHaveURL(/\/company\/[^/]+\/job\/101$/);
  await expect(title).toHaveText(jobFixture.title, FIRST_TURN);
  await expect.poll(() => scroll.evaluate((el) => el.scrollTop), { message: "where the first posting was left" }).toBe(400);
  await expect(cover).toHaveAttribute("data-opened", "once");

  // From there Back has no posting behind it: the board.
  await panel.getByRole("button", { name: msg("role-job-detail-back-2") }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("a posting opened by its link has no pager", async ({ page }) => {
  await page.goto("/company/openai/job/101");
  await expect(detail(page).getByRole("heading", { level: 1 })).toBeVisible();
  await expect(detail(page).getByRole("group", { name: /place in the list/i })).toHaveCount(0);
  await expect(detail(page).locator(".jd-pager")).toHaveCount(0);
});

/* More like this folds to its heading, for a column of the role's own facts.
   The choice is kept with the person's settings, and holds for the next
   posting opened. */
test("More like this folds to its heading, and the next posting opens folded", async ({ page }) => {
  const { column } = await openLongPosting(page, { width: 1440, height: 1000 });
  const panel = detail(page);
  const fold = column.getByRole("button", { name: msg("role-job-detail-more-like-this") });
  await expect(fold).toHaveAttribute("aria-expanded", "true");
  const open = (await column.boundingBox())!;
  const target = (await fold.boundingBox())!;
  expect(target.width, "the whole heading line").toBeCloseTo(open.width, 0);
  // It paints no box of its own, at rest or under a pointer.
  await fold.hover();
  expect(await fold.evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).borderTopWidth])).toEqual(["rgba(0, 0, 0, 0)", "0px"]);
  // The pointer target reaches past the words' own line, above and below.
  await page.mouse.click(open.x + 4, target.y - 6);
  await expect(fold).toHaveAttribute("aria-expanded", "false");
  await page.mouse.click(open.x + 4, target.y + target.height + 6);
  await expect(fold).toHaveAttribute("aria-expanded", "true");
  const chevron = (await fold.locator("svg").boundingBox())!;
  expect(chevron.x + chevron.width, "the chevron at the line's end").toBeCloseTo(open.x + open.width, 0);
  // The empty stretch between the words and the chevron folds it too.
  await page.mouse.click(open.x + open.width / 2, target.y + target.height / 2);
  await expect(fold).toHaveAttribute("aria-expanded", "false");
  await page.mouse.click(open.x + open.width / 2, target.y + target.height / 2);
  await expect(fold).toHaveAttribute("aria-expanded", "true");

  await fold.focus();
  await page.keyboard.press("Enter");
  await expect(fold).toHaveAttribute("aria-expanded", "false");
  await expect(fold).toBeFocused();
  await expect(panel.locator(".similar-row").first()).toBeHidden();
  await expect(panel.locator(".similar-label").first()).toBeHidden();
  await page.keyboard.press("Tab");
  expect(await page.evaluate(() => !!document.activeElement?.closest(".similar-fold")), "folded rows take no focus").toBe(false);
  await fold.focus();
  await expect(fold).toBeVisible();
  expect((await column.boundingBox())!.height, "shorter by its rows").toBeLessThan(open.height - 100);
  // The rest of the column is as it was.
  await expect(column.locator("dl.kv").first()).toBeVisible();

  await page.reload();
  await expect(panel.getByRole("heading", { name: "Responsibilities" })).toBeVisible();
  const again = panel.locator(".jd-aside").getByRole("button", { name: msg("role-job-detail-more-like-this") });
  await expect(again).toHaveAttribute("aria-expanded", "false");
  await expect(panel.locator(".similar-row").first()).toBeHidden();

  await again.click();
  await expect(again).toHaveAttribute("aria-expanded", "true");
  await expect(panel.locator(".similar-row").first()).toBeVisible();
  await expect(panel.locator(".similar-row")).toHaveCount(4);
});

/* More like this is for choosing where to go next: open at the top of a
   posting, folded while it is read, open again back at the top. Opened while
   reading it stays open, and none of that changes the choice the person keeps. */
test("More like this folds while the posting is read and opens again at the top", async ({ page }) => {
  const saved = await viewChoices(page);
  const { column, scroll } = await openLongPosting(page, { width: 1440, height: 1000 });
  const fold = column.getByRole("button", { name: msg("role-job-detail-more-like-this") });
  const rows = column.locator(".similar-row");
  const open = (await column.boundingBox())!.height;
  await expect(rows.first()).toBeVisible();

  await scrollPosting(scroll, 1500);
  await expect(fold).toHaveAttribute("aria-expanded", "false");
  await expect(rows.first()).toBeHidden();
  await expect(fold).toBeVisible();
  await expect.poll(async () => (await column.boundingBox())!.height, "shorter by its rows").toBeLessThan(open - 100);
  // The text did not move when the column changed.
  expect(await scroll.evaluate((el) => el.scrollTop)).toBe(1500);

  // Opened while reading, it stays open down the page.
  await fold.click();
  await expect(rows.first()).toBeVisible();
  await scrollPosting(scroll, 2200);
  await expect(fold).toHaveAttribute("aria-expanded", "true");
  await fold.click();
  await expect(rows.first()).toBeHidden();

  await scrollPosting(scroll, 0);
  await expect(fold).toHaveAttribute("aria-expanded", "true");
  await expect(rows.first()).toBeVisible();
  // Folding by the scroll is not the person's choice: the next visit opens it.
  expect(saved).not.toHaveProperty("posting.similar-folded");
});

test("in one column the side column follows the description and scrolls with the page", async ({ page }) => {
  const { column, scroll } = await openLongPosting(page, { width: 800, height: 900 });
  const text = (await detail(page).locator(".jd-sections").boundingBox())!;
  const below = (await column.boundingBox())!;
  expect(below.y, "under the description").toBeGreaterThanOrEqual(text.y + text.height);
  expect(await column.evaluate((el) => getComputedStyle(el).position)).toBe("static");
  await scroll.evaluate((el) => { el.scrollTop = 600; });
  expect((await column.boundingBox())!.y, "moves with the page").toBeCloseTo(below.y - 600, 0);
});

/* The form states its own size (15% larger than the screen, plain on a phone):
   opened from a posting, it is the size it is in the pipeline. */
for (const [name, size, zoom] of [["a laptop", { width: 1440, height: 900 }, 1.15], ["a phone", { width: 375, height: 812 }, 1]] as const) {
  test(`the interview form opened from a posting is the pipeline's size on ${name}`, async ({ page }) => {
    await page.setViewportSize(size);
    await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
    await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture() }));
    await page.goto("/company/openai/job/101");
    await detail(page).getByRole("button", { name: STAGE_APPLIED }).click();
    await page.getByRole("dialog", { name: STAGE_MENU })
      .getByRole("button", { name: new RegExp(msg("taxonomy-stage-interviewing")) }).click();
    const form = page.getByRole("dialog", { name: msg("applications-interview-title") });
    await expect(form).toBeVisible();
    await expect.poll(() => form.evaluate((el) => el.getAnimations().every((one) => one.playState === "finished"))).toBe(true);
    const drawn = await form.evaluate((el: HTMLElement) => el.getBoundingClientRect().width / el.offsetWidth);
    expect(drawn).toBeCloseTo(zoom, 2);
  });
}

test("moving to Interviewing from the posting asks for the interview first, over the cover", async ({ page }) => {
  const writes: unknown[] = [];
  await mockApi(page, "PUT", "/api/jobs/101/pursuit", (route) => {
    writes.push(route.request().postDataJSON());
    return route.fulfill({ json: { pursuit: { ...appliedPursuit, stage: "interviewing" } } });
  });
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, is_favorite: true, pursuit: appliedPursuit } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture() }));
  await page.goto("/company/openai/job/101");
  const panel = detail(page);

  await panel.getByRole("button", { name: STAGE_APPLIED }).click();
  await page.getByRole("dialog", { name: STAGE_MENU }).getByRole("button", { name: new RegExp(msg("taxonomy-stage-interviewing")) }).click();
  const form = page.getByRole("dialog", { name: msg("applications-interview-title") });
  await expect(form).toBeVisible();
  await expectOnTop(form.getByRole("heading", { name: msg("applications-interview-title") }), "the interview form");
  expect(writes, "no move before the interview's date").toEqual([]);
  await form.getByRole("button", { name: msg("applications-interview-cancel") }).click();
  await expect(form).toHaveCount(0);
  await expect(panel.getByRole("button", { name: STAGE_APPLIED })).toBeVisible();
  expect(writes).toEqual([]);
});

/* A Details row is shown when the posting states the fact. A posting that
   names no team, or only its employer's own name, and does not say where the
   work happens has neither row: an empty row reads as a missing fact. */
test("Details shows the team and the workplace only when the posting states them", async ({ page }) => {
  let stated: Record<string, unknown> = {};
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, ...stated } }));
  const terms = () => detail(page).locator(".jd-aside dl.kv dt").allTextContents();
  const [team, workplace, listed, status] = [
    msg("role-job-detail-team"), msg("role-job-detail-workplace"), msg("role-listing-age-listed-for"), msg("role-job-detail-status"),
  ];

  await page.goto("/company/openai/job/101");
  const details = detail(page).locator(".jd-aside dl.kv");
  await expect(details.getByText("API", { exact: true })).toBeVisible();
  await expect(details.getByText(msg("taxonomy-workplace-hybrid"), { exact: true })).toBeVisible();
  expect(await terms()).toEqual([team, workplace, listed, status]);

  // The employer's own name in the team field, and no workplace stated.
  stated = { team: "OpenAI", department: null, workplace_type: "unknown" };
  await page.reload();
  await expect(details.getByText(listed, { exact: true })).toBeVisible();
  expect(await terms(), "the age and the status are always said").toEqual([listed, status]);
  await expect(details.getByText("—")).toHaveCount(0);

  // A department stands in for a missing team.
  stated = { team: null, department: "Product", workplace_type: "remote" };
  await page.reload();
  await expect(details.getByText("Product", { exact: true })).toBeVisible();
  await expect(details.getByText(msg("taxonomy-workplace-remote"), { exact: true })).toBeVisible();
  expect(await terms()).toEqual([team, workplace, listed, status]);

  // A posting that contradicts itself says so, where the answer would be.
  stated = { team: null, department: "Product", workplace_type: "unclear" };
  await page.reload();
  await expect(details.getByText(msg("taxonomy-workplace-unclear"), { exact: true })).toBeVisible();
  expect(await terms()).toEqual([team, workplace, listed, status]);
});

/* What applying asks, read from the posting's own page. Absent until
   read: a form we never read is not a form that asks nothing. */
test("Details says what applying asks once the posting page has been read", async ({ page }) => {
  await page.goto("/company/openai/job/101");
  await expect(detail(page).getByRole("heading", { name: jobFixture.title })).toBeVisible();
  await expect(detail(page).locator("dl.kv").getByText("To apply", { exact: true })).toHaveCount(0);

  await page.route("/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture,
    application_form: { required: 9, written: 1, choices: 8, asks_expected_pay: true, read_at: "2026-09-28T12:00:00Z" },
  } }));
  await page.reload();
  const details = detail(page).locator("dl.kv");
  await expect(details.getByText("To apply", { exact: true })).toBeVisible();
  const asks = [
    msg("role-apply-ask-questions", { count: 9 }),
    msg("role-apply-ask-written-answers", { count: 1 }),
    msg("role-apply-ask-asks-your-expected-pay"),
  ].join(", ");
  await expect(details.getByText(asks, { exact: true })).toBeVisible();
});

/* Opening a posting whose form is unread asks for it once,
   after the page is shown, and the row appears when the answer arrives. A
   posting the server marks unreadable is never asked about. */
test("opening an unread posting reads what applying asks, once", async ({ page }) => {
  const reads: string[] = [];
  const form = { required: 5, written: 1, choices: 2, asks_expected_pay: false, read_at: "2026-09-29T09:00:00Z" };
  let stored = false;
  await page.route("/api/jobs/101/posting-page", (route) => {
    reads.push(route.request().method());
    stored = true;
    return route.fulfill({ json: { outcome: "read", application_form: form } });
  });
  // As the server answers: unread until the read, then the form and no flag.
  // The detail is read again after a read, since the page may state pay:
  // twice in all, counted as answered (dev StrictMode re-issues the first).
  const detailReads = watchReads(page, "GET", "/api/jobs/101");
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: stored
    ? { ...jobFixture, application_form: form, application_form_readable: false }
    : { ...jobFixture, application_form: null, application_form_readable: true } }));
  await page.goto("/company/openai/job/101");
  const details = detail(page).locator("dl.kv");
  await expect(details.getByText("5 questions, 1 written answer", { exact: true })).toBeVisible();
  await expect.poll(() => detailReads.answered).toBe(2);
  expect(reads).toEqual(["POST"]);

  // A posting the server marks unreadable is never asked about. Absence is
  // asserted once the page has gone quiet, not at first paint, when the
  // effect that would ask may not have run yet.
  await page.unroute("/api/jobs/101");
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture, application_form: null, application_form_readable: false,
  } }));
  await page.reload();
  await expect(detail(page).getByRole("heading", { name: jobFixture.title })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(details.getByText("To apply", { exact: true })).toHaveCount(0);
  expect(reads).toEqual(["POST"]);
});

/* A posting that opened with no text reads it from the employer's site after
   the page is shown. Meanwhile the Description section says so under a
   running line, never "No description"; the text lands where the line stood. */
const NO_TEXT = { ...jobFixture, description_text: null, description_sections: [], description_readable: true };
const READ_TEXT = {
  description_text: "Shape the API platform with the teams that build on it.",
  description_sections: [{ key: "summary", title: "About the role", content: "Shape the API platform with the teams that build on it." }],
};

test("a posting that opened with no text reads it once, says so meanwhile, then shows it", async ({ page }) => {
  let release!: () => void;
  const answered = new Promise<void>((resolve) => { release = resolve; });
  let stored = false;
  const textReads = watchReads(page, "POST", "/api/jobs/101/description");
  await mockApi(page, "POST", "/api/jobs/101/description", async (route) => {
    await answered;
    stored = true;
    return route.fulfill({ json: { outcome: "read", ...READ_TEXT } });
  });
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: stored
    ? { ...jobFixture, ...READ_TEXT, description_readable: false }
    : NO_TEXT }));
  await page.goto("/company/openai/job/101");

  const panel = detail(page);
  const reading = panel.getByRole("status").filter({ hasText: msg("role-job-description-reading", { company: "OpenAI" }) });
  await expect(reading).toBeVisible();
  await expect(reading.getByRole("progressbar", { name: msg("role-job-description-reading-progress") })).toBeVisible();
  await expect(panel.getByText(msg("role-job-description-no-description-captured"))).toHaveCount(0);

  release();
  await expect(panel.getByRole("heading", { name: "About the role" })).toBeVisible();
  await expect(panel.getByText(READ_TEXT.description_text)).toBeVisible();
  await expect(reading).toHaveCount(0);
  // The region that said "reading" says the text came, out of sight.
  await expect(panel.getByRole("status").filter({ hasText: msg("role-job-description-arrived", { company: "OpenAI" }) })).toHaveCount(1);
  expect(textReads.started).toBe(1);
});

/* Text that came in keeps its headings' ground on the page's pixels: once it
   has come in, nothing between a heading and the cover is a transformed box,
   which would pin the held heading's wash to that box instead of the window. */
test("text that came in leaves its headings' ground pinned to the window", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  let stored = false;
  await mockApi(page, "POST", "/api/jobs/101/description", (route) => {
    stored = true;
    return route.fulfill({ json: { outcome: "read", ...READ_TEXT } });
  });
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: stored
    ? { ...jobFixture, ...READ_TEXT, description_readable: false }
    : NO_TEXT }));
  await page.goto("/company/openai/job/101");

  const heading = detail(page).getByRole("heading", { name: "About the role" });
  await expect(heading).toBeVisible();
  await expect(detail(page).locator(".jd-sections")).toHaveClass(/jd-arrived/);
  const boxes = await heading.evaluate(async (el) => {
    // It came in: the arrival applies, and once it has run it is over.
    const text = el.closest(".jd-sections")!;
    if (getComputedStyle(text).animationName !== "jd-text-arrives") return ["no arrival applies"];
    await Promise.all(text.getAnimations().map((animation) => animation.finished));
    const out: string[] = [];
    for (let at = el.parentElement; at && !at.classList.contains("cover"); at = at.parentElement) {
      const style = getComputedStyle(at);
      if (style.transform !== "none" || style.filter !== "none") out.push(`${at.className}: ${style.transform} ${style.filter}`);
    }
    return out;
  });
  expect(boxes, "no transformed or filtered box between the heading and the cover").toEqual([]);
});

test("a slow site is said with the posting; a failed read offers Try again, which asks again", async ({ page }) => {
  await page.clock.install();
  const asked: string[] = [];
  let answer: "hold" | "failed" | "read" = "hold";
  await mockApi(page, "POST", "/api/jobs/101/description**", async (route) => {
    asked.push(new URL(route.request().url()).search);
    while (answer === "hold") await new Promise((resolve) => setTimeout(resolve, 50));
    return route.fulfill({ json: answer === "read" ? { outcome: "read", ...READ_TEXT } : { outcome: "failed", description_text: null, description_sections: [] } });
  });
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: answer === "read"
    ? { ...jobFixture, ...READ_TEXT, description_readable: false }
    : NO_TEXT }));
  await page.goto("/company/openai/job/101");

  const panel = detail(page);
  const slow = panel.getByRole("status").filter({ hasText: msg("role-job-description-reading-slow", { company: "OpenAI" }) });
  const failed = panel.getByRole("status").filter({ hasText: msg("role-job-description-read-failed", { company: "OpenAI" }) });
  const posting = panel.getByRole("link", { name: msg("role-job-description-open-posting", { company: "OpenAI" }) });
  await expect(panel.getByRole("status").filter({ hasText: msg("role-job-description-reading", { company: "OpenAI" }) })).toBeVisible();
  await expect(posting).toHaveCount(0);

  await page.clock.runFor(7_000);
  await expect(slow).toBeVisible();
  await expect(posting).toHaveAttribute("href", jobFixture.url);
  await expect(posting).toHaveAttribute("target", "_blank");

  answer = "failed";
  await expect(failed).toBeVisible();
  await expect(failed.getByRole("progressbar")).toHaveCount(0);
  await expect(posting).toBeVisible();

  answer = "read";
  await panel.getByRole("button", { name: msg("common-try-again") }).click();
  await expect(panel.getByText(READ_TEXT.description_text)).toBeVisible();
  expect(asked).toEqual(["", "?retry=true"]);
});

test("a posting nothing can read says it has no description and asks for none", async ({ page }) => {
  const textReads = watchReads(page, "POST", "/api/jobs/101/description");
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...NO_TEXT, description_readable: false } }));
  await page.goto("/company/openai/job/101");

  const panel = detail(page);
  await expect(panel.getByText(msg("role-job-description-no-description-captured"))).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(panel.getByRole("progressbar")).toHaveCount(0);
  expect(textReads.started).toBe(0);
});

/* One age in Details, with where it counts from, in place of separate Posted,
   First seen and Listed for; the history opens on demand, is read once, and
   marks the start. */
test("Details says one age with its basis, and the history opens on demand", async ({ page }) => {
  const reads = watchReads(page, "GET", "/api/jobs/101/history");
  const event = { from_at: null, to_at: null, field: null, count: null, job_id: null, req_id: null, title: null, until: null, link: null };
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture, listed_since: "2026-04-12T00:00:00Z", listed_days: 170, listed_basis: "employer",
  } }));
  await page.route("/api/jobs/101/history", (route) => route.fulfill({ json: {
    headline: { since: "2026-04-12T00:00:00Z", days: 170, basis: "employer" },
    role: null,
    events: [
      { ...event, at: "2026-04-12T00:00:00Z", kind: "employer_published" },
      { ...event, at: "2026-07-23T00:00:00Z", kind: "first_seen" },
      { ...event, at: "2026-09-02T00:00:00Z", kind: "redated", from_at: "2026-04-12T00:00:00Z", to_at: "2026-09-02T00:00:00Z" },
    ],
    unconfirmed: [],
  } }));
  await page.goto("/company/openai/job/101");
  const details = detail(page).locator("dl.kv");
  await expect(details.getByText("170 days", { exact: true })).toBeVisible();
  await expect(details.getByText(/the employer's date|^since /)).toHaveCount(0);
  for (const gone of ["Posted", "First seen"]) await expect(details.getByText(gone, { exact: true })).toHaveCount(0);
  expect(reads.started).toBe(0);

  await details.getByRole("button", { name: msg("role-listing-age-listing-history") }).click();
  const panel = page.getByRole("dialog", { name: "Posting history" });
  const events = panel.getByRole("list", { name: "Events" });
  await expect(events).toContainText(`${msg("role-listing-age-published-by-the-employer")} · ${msg("role-listing-age-the-start")}`);
  await expect(events).toContainText(/Employer changed its date to .* · not counted from here/);
  await expect.poll(() => reads.answered).toBe(1);
});

/* The history opens in the side column it belongs to, edge to edge with it:
   under its button where it fits, above it where it does not, and on screen
   either way; it may cover what follows. */
async function openListingHistory(page: Page) {
  const event = { from_at: null, to_at: null, field: null, count: null, job_id: null, req_id: null, title: null, until: null, link: null };
  await page.route("/api/jobs/101/history", (route) => route.fulfill({ json: {
    headline: { since: "2026-10-24T00:00:00Z", days: 9, basis: "sighting" },
    role: null,
    events: [
      { ...event, at: "2026-10-24T00:00:00Z", kind: "first_seen" },
      { ...event, at: "2026-11-02T00:00:00Z", kind: "last_seen" },
    ],
    unconfirmed: [],
  } }));
  await page.goto("/company/openai/job/101");
  const cover = detail(page);
  const button = cover.locator("dl.kv").getByRole("button", { name: msg("role-listing-age-listing-history") });
  await button.click();
  const dialog = page.getByRole("dialog", { name: "Posting history" });
  await expect(dialog.getByRole("list", { name: "Events" })).toBeVisible();
  const panel = dialog.locator(".ui-popover-inner");
  // The pop-in scales the panel; measure where it settles.
  await panel.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)));
  return {
    panel,
    column: (await cover.locator(".jd-aside").boundingBox())!,
    opener: (await button.boundingBox())!,
  };
}

const bottomOf = async (panel: Locator) => {
  const box = (await panel.boundingBox())!;
  return box.y + box.height;
};

test("the listing history opens across the side column, under its button", async ({ page, isMobile }) => {
  test.skip(isMobile, "a phone's History button sits at the screen's bottom edge; the next test covers it");
  const { panel, column, opener } = await openListingHistory(page);
  await expect.poll(async () => (await panel.boundingBox())!.y).toBeGreaterThan(opener.y + opener.height);
  const box = (await panel.boundingBox())!;
  expect(Math.abs(box.x - column.x), "left edge on the column's").toBeLessThanOrEqual(1);
  expect(Math.abs(box.x + box.width - (column.x + column.width)), "right edge on the column's").toBeLessThanOrEqual(1);
  expect(box.y + box.height, "on screen").toBeLessThanOrEqual(page.viewportSize()!.height);
});

/* The job page scrolls only a little on a phone, so its History button sits
   at the screen's bottom edge with no room for the history under it. */
test("on a phone the listing history opens above its button, on screen", async ({ page, isMobile }) => {
  test.skip(!isMobile, "phone-height layout");
  const { panel, column, opener } = await openListingHistory(page);
  await expect.poll(() => bottomOf(panel), { message: "the history never covers its button" }).toBeLessThanOrEqual(opener.y);
  const box = (await panel.boundingBox())!;
  expect(opener.y + opener.height + box.height, "no room under the button").toBeGreaterThan(page.viewportSize()!.height);
  expect(Math.abs(box.x - column.x), "left edge on the column's").toBeLessThanOrEqual(1);
  expect(Math.abs(box.x + box.width - (column.x + column.width)), "right edge on the column's").toBeLessThanOrEqual(1);
  expect(box.y, "on screen").toBeGreaterThanOrEqual(0);
});

/* A posting showing two of three standing signs says which, and
   states its own limit. One sign, or none, says nothing at all. The
   screen states ONE age, in Details, from the employer's earlier date; the
   standing section names the sign without repeating the figure. */
test("a posting with two standing signs names them, and one without says nothing", async ({ page }) => {
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture,
    days_open: 62,
    listed_since: "2026-04-30T00:00:00Z",
    listed_days: 150,
    posting_reality: {
      level: "possible", met: ["long_open", "relisted"], criteria_total: 3, listings: 3,
    },
  } }));
  await page.goto("/company/openai/job/101");
  const standing = detail(page).getByRole("region", { name: "May be an always-open posting" });
  await expect(standing).toBeVisible();
  await expect(standing).toContainText("Listed for a long time");
  const details = detail(page).locator("dl.kv");
  await expect(details.getByText("Listed for", { exact: true })).toBeVisible();
  await expect(details.getByText("150 days", { exact: true })).toBeVisible();
  await expect(detail(page).getByText("Days open")).toHaveCount(0);
  await expect(detail(page).getByText("62 days")).toHaveCount(0);
  await expect(standing).toContainText("Reposted 3 times");
  await expect(standing).toContainText("2 of 3 signs");

  await page.unroute("/api/jobs/101");
  await page.route("/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture,
    posting_reality: {
      level: "none", met: ["long_open"], criteria_total: 3, listings: 1,
    },
  } }));
  await page.reload();
  await expect(detail(page).getByRole("heading", { name: jobFixture.title })).toBeVisible();
  await expect(detail(page).getByRole("region", { name: "May be an always-open posting" })).toHaveCount(0);
});


/* Opened from a list, the detail covers a page that stays MOUNTED underneath.
   As a bare <section> (no dialog role, no aria-modal, no focus capture, no
   trap, no restore, no scroll lock) a keyboard user lands on the covered row,
   tabs through every control of a page they cannot see to reach "Apply", and gets
   nothing back on close. Reached by a direct link
   there is nothing underneath, and it must NOT claim to be a dialog. */
test("opened over a list, the detail is a modal dialog that owns focus", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto("/");
  const row = page.getByRole("article").first();
  await row.getByRole("heading").click();

  const dialog = page.getByRole("dialog", { name: /^Role:/ });
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveAttribute("aria-modal", "true");

  // The page behind is locked, so the cover does not scroll a list nobody sees.
  await expect(page.locator("body")).toHaveCSS("overflow", "hidden");

  // Focus moved INTO the cover, and stays there however long you tab.
  await expect(dialog.getByRole("link", { name: "Apply", exact: true })).toBeVisible();
  for (let i = 0; i < 40; i += 1) {
    await page.keyboard.press("Tab");
    // WebKit's Tab skips buttons and can step out; the overlay brings focus
    // back one task later (ui/Overlay, which covers use), so
    // focus is judged once that task has run, as palette.spec does.
    await page.evaluate(() => new Promise<void>((resolve) => setTimeout(resolve, 0)));
    const inside = await dialog.evaluate((el) => el.contains(document.activeElement));
    expect(inside, `focus left the dialog after ${i + 1} tabs`).toBe(true);
  }

  // And it comes back to the row that opened it.
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  const restored = await row.evaluate((el) => el.contains(document.activeElement));
  expect(restored, "focus was not restored to the opening row").toBe(true);
});

test("reached by a direct link, the detail is the page, not a dialog", async ({ page }) => {
  await page.goto("/company/google/job/101");
  // The page's one main landmark (a cover reached by URL IS the page).
  await expect(page.getByRole("main", { name: /^Role:/ })).toBeVisible();
  await expect(page.getByRole("main")).toHaveCount(1);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // Nothing is covered, so nothing is locked.
  await expect(page.locator("body")).not.toHaveCSS("overflow", "hidden");
});

/* Similar positions: two categories, two rows each, visibly two blocks.
   More rows, at body size under small labels, read as one wall. Each
   category's caption is quieter than the section's kicker above it. The
   source is answered with FIVE per scope on purpose: the cap must hold on
   the page even when the request's `limit` is ignored. */
test("similar positions show at most two per category, fetched as two, and the categories are set apart", async ({ page }) => {
  const similar = (scope: string) =>
    Array.from({ length: 5 }, (_, i) => ({
      ...jobFixture,
      id: (scope === "within" ? 900 : 950) + i,
      company: scope === "within" ? "openai" : "anthropic",
      title: `${scope === "within" ? "Same" : "Other"} similar role ${i + 1}`,
      score: 0.9 - i * 0.05,
    }));
  const requested: string[] = [];
  await page.route("/api/jobs/101/similar**", (route) => {
    const url = new URL(route.request().url());
    requested.push(url.search);
    return route.fulfill({ json: { scope: url.searchParams.get("scope"), items: similar(url.searchParams.get("scope")!) } });
  });

  await page.goto("/job/101");
  const panel = detail(page);
  const groups = panel.locator(".similar-group");
  await expect(groups).toHaveCount(2);
  await expect(groups.nth(0)).toContainText("Other companies");
  await expect(groups.nth(1)).toContainText("Same company · OpenAI");
  await expect(groups.nth(0).locator(".similar-row")).toHaveCount(2);
  await expect(groups.nth(1).locator(".similar-row")).toHaveCount(2);
  await expect(panel.getByText("Other similar role 3")).toHaveCount(0);
  await expect(panel.getByText("Same similar role 3")).toHaveCount(0);

  // Fetched as two, per scope: nothing is requested only to be hidden.
  // (The COUNT of requests is not asserted: dev StrictMode doubles every
  // mount, so the same pair is issued more than once there.)
  expect(requested.length).toBeGreaterThanOrEqual(2);
  for (const scope of ["within", "cross"]) expect(requested).toContain(`?scope=${scope}&limit=2`);
  for (const query of requested) expect(query).toMatch(/(\?|&)limit=2(&|$)/);

  // Set apart on the page, not only in the DOM: the second category opens
  // with a hairline (the first stands under the section's own), and a
  // category's head and its rows are on different type steps, with the rows
  // stepped below the body size of the prose.
  const metrics = await groups.nth(1).evaluate((group) => {
    const px = (el: Element | null, prop: string) => parseFloat(getComputedStyle(el!).getPropertyValue(prop));
    const head = group.querySelector(".similar-label");
    return {
      hairline: px(group, "border-top-width"),
      head: px(head, "font-size"),
      headCase: getComputedStyle(head!).textTransform,
      headWeight: px(head, "font-weight"),
      row: px(group.querySelector(".mj-title"), "font-size"),
      rowWeight: px(group.querySelector(".mj-title"), "font-weight"),
      body: parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--app-type-body")),
    };
  });
  expect(metrics.hairline).toBeGreaterThan(0);
  expect(metrics.head).not.toBe(metrics.row);
  expect(metrics.row).toBeLessThan(metrics.body);
  // The caption never outranks what it captions, nor the kicker over it.
  expect(metrics.head).toBeLessThan(metrics.row);
  expect(metrics.headWeight).toBeLessThan(metrics.rowWeight);
  expect(metrics.headCase).toBe("none");
  expect(await groups.nth(0).evaluate((group) => parseFloat(getComputedStyle(group).borderTopWidth)),
    "one line between the section's kicker and its first category, not two").toBe(0);
});

/* The eyebrow modifier's cascade.
 *
 * `.req-eyebrow` changes ONE property of the shared `.eyebrow` recipe: it is a
 * single-declaration modifier worn beside the shared class, which means it
 * wins on SOURCE ORDER at equal specificity, and
 * source order here spans two sheets: `.eyebrow` is in the always-loaded
 * `design/surfaces.css`, `.req-eyebrow` arrives in the job-detail route chunk.
 * That is precisely the shape not to reason about
 * ("specificity is relative, so relocating one silently inverts it"), so it is
 * measured in a browser instead: the eyebrow must paint the ACTION ink, and
 * must not have fallen back to the shared faint.
 */
test("the requirements eyebrow keeps its ink after folding into the shared recipe", async ({ page }) => {
  test.skip(true, "The role requirements panel is off the posting while its worth there is decided (JobDetail SHOW_REQUIREMENTS).");
  // The board harness's job carries no requirements, so the panel that owns
  // this eyebrow never mounts. Give it one.
  await page.route("/api/jobs/101", (route) =>
    route.fulfill({
      json: {
        ...jobFixture,
        requirements: {
          state: "ready",
          extractor_version: "test",
          qualifications: [],
          required_years: null,
          skills: [
            {
              concept_id: 1,
              slug: "python",
              facet: "technology",
              category: "Languages",
              importance_band: "core",
              importance_score: 1,
              confidence: "high",
              modality: "required",
              evidence: [],
            },
          ],
        },
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("article").first().click();

  const eyebrow = page.getByText("Role requirements", { exact: true });
  await expect(eyebrow).toBeVisible();
  // It wears both: the shared recipe and the one-property modifier.
  await expect(eyebrow).toHaveClass(/(^|\s)eyebrow(\s|$)/);
  await expect(eyebrow).toHaveClass(/(^|\s)req-eyebrow(\s|$)/);

  const paint = await eyebrow.evaluate((el) => {
    const s = getComputedStyle(el);
    const root = getComputedStyle(document.documentElement);
    const probe = (token: string) => {
      const d = document.createElement("span");
      d.style.color = `var(${token})`;
      document.body.append(d);
      const v = getComputedStyle(d).color;
      d.remove();
      return v;
    };
    return {
      color: s.color,
      action: probe("--app-action-text"),
      faint: probe("--app-text-faint"),
      transform: s.textTransform,
      family: s.fontFamily,
      rootOk: Boolean(root),
    };
  });

  // The modifier won: action ink, not the shared faint it would inherit if the
  // cascade had gone the other way.
  expect(paint.color).toBe(paint.action);
  expect(paint.color).not.toBe(paint.faint);
  // And the shared recipe is still doing its half of the job.
  expect(paint.transform).toBe("uppercase");
  expect(paint.family).toMatch(/Plex Mono/i);
});

/* Picking for comparison while reading. With only Back, the star and "View &
   apply" on the cover, and the twin deck as the only compare entry, a reader
   who decides while reading has to close, find the row again and hit its
   icon. The selection is server state, so
   a pick made here is still standing when the cover closes — and the beacon
   that would say so does not raise until the second role, which is why the
   cover states the waiting half itself. */

test("a role is picked for comparison while reading it, and the pick is still standing on return", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Staff Product Manager, API").click();

  const panel = detail(page);
  const toggle = panel.getByRole("button", { name: "Compare", exact: true });
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  // Nothing is claimed about a selection that does not exist yet.
  await expect(panel.getByText(/in compare/i)).toHaveCount(0);

  await toggle.click();
  await expect(panel.getByRole("button", { name: "In compare", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  // The waiting half, said where the gesture was made — and no promise of a
  // comparison that cannot be read yet.
  await expect(panel.getByText("1 in compare · pick one more")).toBeVisible();
  await expect(panel.getByRole("button", { name: /Compare 1 position/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(/\/$/);

  // Back on the board the role is already selected, waiting for its other half.
  const first = page.getByRole("article").filter({ hasText: "Staff Product Manager, API" });
  await expect(first.getByRole("button", { name: msg("jobs-compare") })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("button", { name: /in compare/ })).toHaveCount(0);

  // The second role raises the beacon, exactly as if both had been picked here.
  const second = page.getByRole("article").filter({ hasText: "Principal Engineer, Platform" });
  await second.getByRole("button", { name: msg("jobs-compare") }).click();
  await expect(page.getByRole("button", { name: "2 in compare. Compare 2 roles" })).toBeVisible();
});

test("the second role picked while reading offers the comparison from the cover", async ({ page }) => {
  await page.goto("/");
  const first = page.getByRole("article").filter({ hasText: "Staff Product Manager, API" });
  await first.getByRole("button", { name: msg("jobs-compare") }).click();

  await page.getByText("Principal Engineer, Platform").click();
  const panel = detail(page);
  // The standing selection is stated even for a role that is not in it.
  await expect(panel.getByText("1 in compare · pick one more")).toBeVisible();

  await panel.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(panel.getByRole("button", { name: "In compare", exact: true })).toBeVisible();
  await expect(panel.getByText("1 in compare · pick one more")).toHaveCount(0);

  const onward = panel.getByRole("button", { name: "Compare 2 roles" });
  await expect(onward).toBeVisible();
  await onward.click();
  await expect(page).toHaveURL(/\/compare$/);
  await expect(comparison(page)).toContainText("Comparing 2 roles");
});

test("the pick survives a reload of the cover itself", async ({ page }) => {
  // The gesture writes through to the store, not to the tab: a selection held
  // only in memory is lost on reload, and a cover reached by a direct link is
  // the case that would lose it silently.
  await page.goto("/job/202");
  const panel = detail(page);
  await panel.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(panel.getByRole("button", { name: "In compare", exact: true })).toBeVisible();

  await page.reload();
  await expect(detail(page).getByRole("button", { name: "In compare", exact: true })).toBeVisible();
});

/* The cover's other occupant, on its failure path. A save that the
   server refuses rolls the star back and says so in a toast. Opened over a
   list, a toast rendered UNDER the cover would leave the star dark again with
   nothing on screen saying why. Both halves, as on the comparison: painted where it sits
   and reachable by a pointer there, and on the cover's Tab ring.

   The helper returns once the failure is ON SCREEN. The notice exists only
   after the server answers, and the cover reads its Tab ring at the keypress,
   so a Shift+Tab pressed before the notice arrives rightly goes round the
   cover alone, and the Tab-ring test would race it. The refusal also arrives a beat after the click, as a real
   server's does, so a helper that stops waiting fails every run, not some.
   */
async function openFailingSave(page: import("./fixtures").Page) {
  await page.route("/api/jobs/*/favorite", async (route) => {
    await new Promise((settle) => setTimeout(settle, 250));
    await route.fulfill({ status: 500, json: { detail: "unavailable" } });
  });
  await page.goto("/");
  await page.getByRole("article").first().getByRole("heading").click();
  const cover = page.getByRole("dialog", { name: /^Role:/ });
  await expect(cover).toHaveAttribute("aria-modal", "true");
  await expect.poll(() => strangersOver(cover)).toEqual([]);
  await cover.getByRole("button", { name: "Save", exact: true }).click();
  const toast = page.getByRole("status").filter({ hasText: "Couldn't save this role" });
  const close = toast.getByRole("button", { name: "Dismiss" });
  await expect(close).toBeVisible();
  return { cover, toast, close };
}

test("a failed save inside the cover is painted on top, and a pointer there clears it", async ({ page }) => {
  const { toast, close } = await openFailingSave(page);
  await expectOnTop(toast.getByText("Couldn't save this role"), "the failure notice");
  await expectOnTop(close, "its Dismiss");
  await pointAndClick(page, close);
  await expect(toast).toHaveCount(0);
});

test("a failed save inside the cover is on the cover's Tab ring", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Tab order is a keyboard flow; a phone has no Tab key.");
  const { cover, toast, close } = await openFailingSave(page);
  await cover.getByRole("button", { name: "Back" }).focus();
  await page.keyboard.press("Shift+Tab");
  await expect(close).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(toast).toHaveCount(0);
});

/* A role RoleBand has dropped (removed after it stopped being listed) is
   said as that, with no Try again that cannot help; any other failure keeps
   Try again. Neither names the API or the service. */
test("a role that is gone says so, and a failed load offers Try again in the person's words", async ({ page }) => {
  await page.route("/api/jobs/9999", (route) => route.fulfill({ status: 404, json: { detail: "job not found" } }));
  await page.goto("/job/9999");
  const gone = page.getByRole("alert");
  await expect(gone).toContainText("Couldn't load this role");
  await expect(gone).toContainText("This role no longer exists.");
  await expect(gone.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await expect(page.getByText(/API|service/)).toHaveCount(0);

  await page.route("/api/jobs/9998", (route) => route.fulfill({ status: 500, json: { detail: "boom" } }));
  await page.goto("/job/9998");
  const failed = page.getByRole("alert");
  await expect(failed).toContainText("Couldn't get it just now.");
  await expect(failed.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(page.getByText(/API|service/)).toHaveCount(0);
});

/** A pointer click at the middle of what `target` covers. */
async function clickCentre(page: Page, target: Locator) {
  const box = (await target.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
}

/* The Workspace's activity, as a feed of three months with runs of changes. */
async function openActivityFeed(page: Page, size = { width: 1440, height: 900 }) {
  const now = new Date(2026, 11, 1, 12, 0).getTime();
  await page.clock.setFixedTime(now);
  const event = (id: number, ago: number, change: Record<string, unknown>) => ({
    kind: "event", id, created_at: new Date(now - ago).toISOString(), actor: "user", source: "app",
    event_type: "updated", from_stage: "interviewing", to_stage: "interviewing", changed: ["priority"], ...change,
  });
  const comment = (id: number, ago: number, body: string) => ({
    kind: "comment", id, created_at: new Date(now - ago).toISOString(), actor: "user", source: "app", body, edited_at: null,
  });
  const items = [
    ...[1, 2, 3, 4, 5].map((id) => event(id, id * 60_000, {})),
    comment(1, 14 * DAY, "Final loop next week."),
    event(6, 21 * DAY, { from_stage: "applied", changed: ["stage"] }),
    event(9, 22 * DAY, {}),
    comment(2, 40 * DAY, "Recruiter screen went well."),
    event(7, 50 * DAY, { from_stage: "saved", to_stage: "applied", changed: ["stage"] }),
    event(8, 52 * DAY, { event_type: "created", from_stage: null, to_stage: "saved", changed: [] }),
  ];
  const opened = await openWorkspace(page, { items, size });
  return { ...opened, feed: opened.panel.getByRole("region", { name: msg("applications-feed-title") }) };
}

/* A month's divider is its rule: the month's first entry draws no line of
   its own under it, while the entries after it keep theirs, so a month opens
   on one line. */
test("a month opens on one line: its divider's rule, and entries ruled from each other", async ({ page }) => {
  const { feed } = await openActivityFeed(page);
  const months = feed.locator(".app-feed-month");
  await expect(months).toHaveCount(3);
  for (const month of await months.all()) {
    await expect(month.locator(".app-feed-divider")).toBeVisible();
    const tops = await month.locator(":scope > .app-feed-list > *").evaluateAll((rows) => rows.map((row) => getComputedStyle(row).borderTopWidth));
    expect(tops[0], "the first entry under a divider draws no line").toBe("0px");
    for (const top of tops.slice(1)) expect(top, "the entries after it keep their line").toBe("1px");
  }
});

/* The whole line of a run opens it, its day and chevron included, and folds
   it again; the keyboard opens it from the button once, not open and shut. */
test("a run opens and folds from anywhere on its line, and once from the keyboard", async ({ page }) => {
  const { feed } = await openActivityFeed(page);
  const fold = feed.locator(".app-event-fold").first();
  const toggle = fold.getByRole("button");
  const changes = feed.locator(".app-event-changes").first();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(changes).toBeHidden();
  // By the pointer, as a person clicks: the day and the chevron are covered
  // by the line's one control, which a locator click would refuse.
  await clickCentre(page, fold.locator("time"));
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(changes.locator(".app-event")).toHaveCount(5);
  await clickCentre(page, fold.locator("svg").last());
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(changes).toBeHidden();
  // Its mark at the line's start, and the line's own top edge.
  await clickCentre(page, fold.locator("svg").first());
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  const line = (await fold.boundingBox())!;
  await page.mouse.click(line.x + line.width / 2, line.y + 2);
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Space");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
});

/* Opening a run grows the page downward only. At the page's end the side
   column stands where the end lets it; a page that grows under it must not
   free it to drop, nor move the line the person opened. The window is sized
   so the column fits it with less room to spare than the page's foot. */
test("opening a run at the page's end moves neither its line nor the side column, frame by frame", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const { feed, scroll, column } = await openActivityFeed(page);
  const room = await scroll.evaluate((box) => {
    const aside = box.querySelector<HTMLElement>(".jd-aside")!;
    box.scrollTop = 0;
    return { tall: aside.getBoundingClientRect().height, stop: parseFloat(getComputedStyle(aside).top), box: box.clientHeight };
  });
  const height = 900 - room.box + Math.ceil(room.tall + room.stop + 40);
  await page.setViewportSize({ width: 1440, height });
  await scroll.evaluate((box) => { box.scrollTop = box.scrollHeight; });
  await page.waitForTimeout(300);
  const fold = feed.locator(".app-event-fold").last();
  await expect(fold).toBeInViewport();
  await expect.poll(() => column.evaluate((el) => Math.round(el.getBoundingClientRect().bottom)),
    "at the end the column stands lifted by the page's foot").toBeLessThan(height);
  await fold.evaluate((row) => {
    const aside = document.querySelector(".jd-aside")!;
    const samples: number[][] = [];
    (window as unknown as { samples: number[][] }).samples = samples;
    const t0 = performance.now();
    const tick = () => {
      samples.push([Math.round(performance.now() - t0), row.getBoundingClientRect().top, aside.getBoundingClientRect().top]);
      if (performance.now() - t0 < 800) requestAnimationFrame(tick);
    };
    // The first sample is taken now, before the click, so it is the baseline.
    tick();
  });
  await clickCentre(page, fold.locator("time"));
  await expect(fold.getByRole("button")).toHaveAttribute("aria-expanded", "true");
  await page.waitForTimeout(900);
  const samples = await page.evaluate(() => (window as unknown as { samples: number[][] }).samples);
  const [, row0, aside0] = samples[0];
  const moved = samples.filter(([, row, aside]) => Math.abs(row - row0) > 0.5 || Math.abs(aside - aside0) > 0.5);
  expect(moved.slice(0, 5).map(([t, row, aside]) => `${t}ms: line ${row.toFixed(1)} (was ${row0.toFixed(1)}), column ${aside.toFixed(1)} (was ${aside0.toFixed(1)})`),
    "nothing the person sees moves but the run opening below its line").toEqual([]);
});

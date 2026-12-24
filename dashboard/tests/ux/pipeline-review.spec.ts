import { expect, mockGet, test, type Page } from "./fixtures";
import { applicationCardFixture, funnelFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { expectOnTop, pointAndClick } from "./paint";
import { installEveryRoute } from "./routesHarness";

/* The person's own record read back: Insights' Pipeline tab counts how far
   the applications got, a skipped stage kept at zero, and the Pipeline's
   This week lists what moved, what waited and what is due, each row opening
   its application over the view. Both read decision 0054's record; the
   backend's tests hold the counts, these the screens. */

/* The name of each stage the funnel lists, in its order. */
const STAGES = [
  msg("taxonomy-stage-saved"), msg("taxonomy-stage-researching"), msg("taxonomy-stage-networking"),
  msg("taxonomy-stage-applied"), msg("taxonomy-stage-interviewing"), msg("taxonomy-stage-offer"),
  msg("taxonomy-stage-accepted"), msg("taxonomy-stage-declined"), msg("taxonomy-stage-withdrawn"),
  msg("taxonomy-stage-rejected"), msg("taxonomy-stage-role-closed"),
];

const FUNNEL = funnelFixture(3, {
  saved: { reached: 3, here_now: 0, time_in_stage: { median_days: 1.5, measured: 3 } },
  researching: { reached: 2, time_in_stage: { median_days: 4, measured: 2 } },
  applied: { reached: 3, here_now: 1, time_in_stage: { median_days: 12, measured: 2 } },
  interviewing: { reached: 2, here_now: 1, stopped: [{ ending: "rejected", count: 1 }] },
  rejected: { reached: 1, here_now: 1 },
});

const row = (page: Page, stage: string) => page.locator(`tr[data-stage="${stage}"]`);

test.beforeEach(async ({ page }) => {
  await installEveryRoute(page);
});

test("the funnel lists every stage, keeps the one nobody reached at zero, and says where applications ended", async ({ page }) => {
  await mockGet(page, "/api/applications/funnel", (route) => route.fulfill({ json: FUNNEL }));

  // Reached from another of Insights' tabs, by a pointer on the tab itself.
  await page.goto("/statistics/overview");
  const pipeline = page.getByRole("tab", { name: msg("shell-tab-insights-pipeline") });
  // A phone's tab strip scrolls: the last tab is brought into it first.
  await pipeline.scrollIntoViewIfNeeded();
  await expectOnTop(pipeline, "the Pipeline tab");
  await pointAndClick(page, pipeline);
  await expect(page).toHaveURL(/\/statistics\/pipeline$/);
  await expect(pipeline).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText(msg("insights-funnel-applications", { count: 3 }));
  const table = page.getByRole("table");
  await expect(table.locator("tr[data-stage]")).toHaveCount(STAGES.length);
  await expect(table.locator("tr[data-stage]").getByRole("rowheader")).toHaveText(STAGES);
  await expect(table.getByRole("rowheader", { name: msg("insights-funnel-endings") })).toBeVisible();

  // Networking: no application went there, and the row says so in place.
  const networking = row(page, "networking");
  await expect(networking).toBeVisible();
  await expect(networking.getByRole("cell")).toHaveText(["0", "0", msg("insights-funnel-time-none"), ""]);
  await expect(networking.locator(".bar-fill")).toHaveAttribute("style", /width: 0%/);

  await expect(row(page, "applied").getByRole("cell").nth(2)).toContainText(msg("insights-funnel-days", { days: 12 }));
  await expect(row(page, "interviewing").getByRole("listitem")).toHaveText(
    msg("insights-funnel-stopped-item", { ending: msg("taxonomy-stage-rejected"), count: 1 }),
  );
  // The person's own pipeline: the radar's scope and window do not apply.
  await expect(page.getByRole("group", { name: msg("insights-common-companies") })).toHaveCount(0);
  await expect(page.getByRole("group", { name: msg("insights-statistics-view-window") })).toHaveCount(0);
});

test("an empty pipeline says so and leads to the radar", async ({ page }) => {
  await page.goto("/statistics/pipeline");

  await expect(page.getByText(msg("insights-funnel-empty"))).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.getByRole("link", { name: msg("insights-funnel-open-radar") }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("This week lists what moved, what waited and what is due, and a row opens its role over the view", async ({ page }) => {
  // At Applied on the board, as its move this week left it: a role past
  // Considering opens on its Workspace.
  const card = applicationCardFixture({ pursuit_id: 10, stage: "applied" });
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));
  const now = Date.now();
  const day = 86_400_000;
  const role = { job_id: card.job_id, company: card.company, title: card.title };
  await mockGet(page, "/api/applications/week**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: {
      start: params.get("start"), end: params.get("end"),
      moved: [{ ...role, from_stage: "saved", to_stage: "applied", at: new Date(now - 2 * day).toISOString(), actor: "agent" }],
      still: [],
      due: [{ kind: "step", ...role, at: new Date(now - day).toISOString(), step_id: 9, text: "Email the recruiter",
        step_kind: null }],
    } });
  });

  await page.goto("/pipeline/week");

  await expect(page.getByRole("tab", { name: msg("shell-tab-pipeline-week") })).toHaveAttribute("aria-selected", "true");
  const moved = page.getByRole("region", { name: msg("applications-week-moved") });
  await expect(page.getByRole("list", { name: msg("applications-week-entered-label") })).toHaveText(
    msg("applications-week-entered", { stage: msg("taxonomy-stage-applied"), count: 1 }),
  );
  await expect(moved.locator(".app-week-name")).toHaveText(
    msg("applications-week-move", { from: msg("taxonomy-stage-saved"), to: msg("taxonomy-stage-applied") })
      + msg("applications-week-by-assistant"),
  );
  // Nothing waited, so that section is not drawn.
  await expect(page.getByRole("region", { name: msg("applications-week-still") })).toHaveCount(0);
  const due = page.getByRole("region", { name: msg("applications-week-due") });
  await expect(due.getByRole("listitem")).toContainText("Email the recruiter");
  await expect(due.getByRole("listitem")).toContainText(msg("applications-week-due-overdue"));

  await moved.getByRole("link", { name: new RegExp(card.title) }).click();
  await expect(page).toHaveURL(/tab=workspace/);
  await expect(page.getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-week") }) }))
    .toBeVisible();
});

test("a week with nothing in it is one line under its dates, filtered or not", async ({ page }) => {
  await mockGet(page, "/api/applications", (route) =>
    route.fulfill({ json: { applications: [applicationCardFixture({ pursuit_id: 10, stage: "saved" })] } }));
  await mockGet(page, "/api/applications/week**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: { start: params.get("start"), end: params.get("end"), moved: [], still: [], due: [] } });
  });

  const applied = page.getByRole("button", {
    name: msg("applications-week-entered", { stage: msg("taxonomy-stage-applied"), count: 0 }),
  });
  for (const query of ["", "?only=applied", "?only=applied&show=highlight"]) {
    await page.goto(`/pipeline/week${query}`);

    await expect(page.getByText(msg("applications-week-none"))).toBeVisible();
    await expect(page.locator(".app-week").getByRole("heading")).toHaveCount(1);
    await expect(page.getByText(msg("applications-no-matches"))).toHaveCount(0);
    // A stage that is on keeps its count, the way to take it off.
    if (query === "") {
      await expect(applied).toHaveCount(0);
    } else {
      await expect(applied).toHaveAttribute("aria-pressed", "true");
      await expect(applied.locator("svg")).toBeVisible();
    }
  }
});

test("This week's counts are its stage filters: a pressed count narrows the week where it stands, wears its ×, and a second press puts it back", async ({ page }) => {
  const cards = [
    applicationCardFixture({ job_id: 1, pursuit_id: 10, stage: "applied", company: "stripe", title: "Principal PM" }),
    applicationCardFixture({ job_id: 2, pursuit_id: 20, stage: "interviewing", company: "openai", title: "Staff PM" }),
  ];
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: cards } }));
  const now = Date.now();
  const day = 86_400_000;
  const [stripe, openai] = cards.map(({ job_id, company, title }) => ({ job_id, company, title }));
  await mockGet(page, "/api/applications/week**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: {
      start: params.get("start"), end: params.get("end"),
      moved: [
        { ...openai, from_stage: "applied", to_stage: "interviewing", at: new Date(now - day).toISOString(), actor: "user" },
        { ...stripe, from_stage: "saved", to_stage: "applied", at: new Date(now - 2 * day).toISOString(), actor: "user" },
        { ...openai, from_stage: "saved", to_stage: "applied", at: new Date(now - 3 * day).toISOString(), actor: "user" },
      ],
      still: [],
      due: [{ kind: "step", ...stripe, at: new Date(now - day).toISOString(), step_id: 9, text: "Email the recruiter",
        step_kind: null }],
    } });
  });

  const applied = page.getByRole("button", {
    name: msg("applications-week-entered", { stage: msg("taxonomy-stage-applied"), count: 2 }),
  });
  const moved = page.getByRole("region", { name: msg("applications-week-moved") });
  const due = page.getByRole("region", { name: msg("applications-week-due") });
  const span = page.locator(".app-week-span");
  const filters = page.getByRole("button", { name: msg("shared-filters-count", { count: 1 }) });
  const reset = page.getByRole("button", { name: msg("applications-filter-reset") });
  const top = async (locator: typeof span) => (await locator.boundingBox())!.y;

  // A wide row, and one short enough that the search gives up width.
  for (const width of [1440, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/pipeline/week");
    await expect(applied).toHaveAttribute("aria-pressed", "false");
    await expect(moved.locator(".app-week-item")).toHaveCount(3);
    const before = await top(span);

    await applied.click();

    await expect(page).toHaveURL(/\/pipeline\/week\?only=applied$/);
    await expect(applied).toHaveAttribute("aria-pressed", "true");
    await expect(moved.locator(".app-week-item")).toHaveCount(2);
    await expect(moved.locator(".app-week-lit")).toHaveText([msg("taxonomy-stage-applied"), msg("taxonomy-stage-applied")]);
    await expect(due).toHaveCount(0);
    await expect(filters).toBeVisible();
    // The pressed count is the filter's one mark: it wears the ×, no chip
    // repeats it, and nothing opens a line, so the week stays where it was.
    await expect(applied.locator("svg")).toBeVisible();
    await expect(page.getByRole("button", {
      name: msg("applications-filter-remove", { filter: msg("taxonomy-stage-applied") }),
    })).toHaveCount(0);
    expect(await top(span), `${width}px`).toBe(before);
    // The ways out stand in the tools' row, beside the search.
    const [resetBox, filtersBox] = [(await reset.boundingBox())!, (await filters.boundingBox())!];
    expect(resetBox.y + resetBox.height / 2, `${width}px`).toBeCloseTo(filtersBox.y + filtersBox.height / 2, 0);

    await applied.click();

    await expect(page).toHaveURL(/\/pipeline\/week$/);
    await expect(applied).toHaveAttribute("aria-pressed", "false");
    await expect(applied.locator("svg")).toHaveCount(0);
    await expect(moved.locator(".app-week-item")).toHaveCount(3);
    await expect(due.getByRole("listitem")).toContainText("Email the recruiter");

    // Reset all, standing in the row, takes the pressed count off as well.
    await applied.click();
    await expect(applied).toHaveAttribute("aria-pressed", "true");
    await expectOnTop(reset, `Reset all at ${width}px`);
    await pointAndClick(page, reset);

    await expect(page).toHaveURL(/\/pipeline\/week$/);
    await expect(applied).toHaveAttribute("aria-pressed", "false");
    await expect(moved.locator(".app-week-item")).toHaveCount(3);
  }
});

test("on This week a due kind is picked in Filters alone, so it keeps its chip, and the chip takes it off", async ({ page }) => {
  const cards = [applicationCardFixture({ job_id: 1, pursuit_id: 10, stage: "applied", company: "stripe", title: "Principal PM" })];
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: cards } }));
  const now = Date.now();
  const day = 86_400_000;
  const stripe = { job_id: 1, company: "stripe", title: "Principal PM" };
  await mockGet(page, "/api/applications/week**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: {
      start: params.get("start"), end: params.get("end"),
      moved: [{ ...stripe, from_stage: "saved", to_stage: "applied", at: new Date(now - day).toISOString(), actor: "user" }],
      still: [],
      due: [{ kind: "step", ...stripe, at: new Date(now - 2 * day).toISOString(), step_id: 9, text: "Email the recruiter",
        step_kind: null }],
    } });
  });

  await page.goto("/pipeline/week?only=applied,overdue");
  const overdue = page.getByRole("button", {
    name: msg("applications-filter-remove", { filter: msg("applications-quick-overdue") }),
  });
  await expect(overdue).toBeVisible();
  await expect(page.getByRole("button", {
    name: msg("applications-filter-remove", { filter: msg("taxonomy-stage-applied") }),
  })).toHaveCount(0);

  await overdue.click();

  await expect(page).toHaveURL(/\/pipeline\/week\?only=applied$/);
  await expect(overdue).toHaveCount(0);
  await expect(page.getByRole("button", {
    name: msg("applications-week-entered", { stage: msg("taxonomy-stage-applied"), count: 1 }),
  })).toHaveAttribute("aria-pressed", "true");
});


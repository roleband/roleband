import samples from "../../src/api/notification-samples.json" with { type: "json" };
import {
  agentAccessFixture, applicationCardFixture, funnelFixture, jobListFixture, notificationsFixture, pluginAdoptingFixture, pluginDetailFixture, pluginFixture, pluginLapsedFixture,
  pluginRunContinuingFixture, pluginRunErroredFixture, pluginRunStoppedFixture, pluginsFixture, statusFixture, toldItemFixture, usageStateFixture,
} from "../../src/test/fixtures";
import { expect, mockGet, test, type Page } from "./fixtures";
import { installBoardRoutes, installJobDetailRoutes, twoJobList } from "./boardHarness";
import { bootPseudo, unbracketed } from "./pseudoScan";
import { installEveryRoute } from "./routesHarness";
import { installSettingsRoutes, syncScheduleUnderway } from "./settingsHarness";
import { healthyState } from "./topPicksHarness";

/* Every screen in its populated state says only the catalog's words.
 * `copy-locale.spec.ts` sweeps the rail after a live switch, over
 * the thin fixtures every route can share; this boots each screen straight into
 * the pseudo locale over the fixtures its own specs use: a Board of roles, a
 * role's detail, each Settings page, a feed of notifications. A plain word here
 * is copy the catalog does not hold, or third-party text not marked as such. */

/** The server's samples as a page of the feed. */
const sampleFeed = {
  ...notificationsFixture,
  total: samples.length,
  limit: samples.length,
  items: samples.map((sample, i) => ({
    id: i + 1, created_at: "2026-09-28T12:00:00Z", priority: "normal", category: "coverage",
    title: sample.title, body: sample.body, job_id: null, company: null, run_id: null,
    source_type: "sample", read_at: null, dismissed_at: null, meta: { say: sample.say },
  })),
};

const SCREENS: { path: string; install: (page: Page) => Promise<void> }[] = [
  // Ranked rows name their world as a slug the catalog names.
  { path: "/", install: async (page) => {
    await installBoardRoutes(page);
    const ranked = { ...twoJobList, ranked_by: "intent", items: twoJobList.items.map((job) => ({ ...job, why_world: "ai_ml" })) };
    await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: ranked }));
  } },
  { path: "/job/101", install: async (page) => { await installSettingsRoutes(page); await installJobDetailRoutes(page); } },
  // A feed of every wording branch the server has, as it stores them.
  { path: "/notifications", install: async (page) => {
    await installSettingsRoutes(page);
    await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: sampleFeed }));
  } },
  // Every place's row: its drawing, its two sentences and its switch.
  { path: "/features", install: installBoardRoutes },
  // The person's own funnel: every stage, a typical time, an ending.
  { path: "/statistics/pipeline", install: async (page) => {
    await installEveryRoute(page);
    await mockGet(page, "/api/applications/funnel", (route) => route.fulfill({ json: funnelFixture(2, {
      saved: { reached: 2, time_in_stage: { median_days: 1.5, measured: 2 } },
      applied: { reached: 2, here_now: 1, time_in_stage: { median_days: 6, measured: 1 } },
      interviewing: { reached: 1, stopped: [{ ending: "rejected", count: 1 }] },
      rejected: { reached: 1, here_now: 1 },
    }) }));
  } },
  // This week with a row in each list: a move an assistant made, a role
  // that waited, an overdue step and a round.
  { path: "/pipeline/week", install: async (page) => {
    await installEveryRoute(page);
    const card = applicationCardFixture({ stage: "applied" });
    const role = { job_id: card.job_id, company: card.company, title: card.title };
    const at = new Date(Date.now() - 86_400_000).toISOString();
    await mockGet(page, "/api/applications/week**", (route) => {
      const params = new URL(route.request().url()).searchParams;
      return route.fulfill({ json: {
        start: params.get("start"), end: params.get("end"),
        moved: [{ ...role, from_stage: "saved", to_stage: "applied", at, actor: "agent" }],
        still: [{ ...role, stage: "applied", since: "2026-11-01T09:00:00Z" }],
        due: [
          { kind: "step", ...role, at, step_id: 9, text: "Email the recruiter", step_kind: null },
          { kind: "interview", ...role, at, interview_id: 3, text: "Panel", all_day: true },
        ],
      } });
    });
  } },
  ...["companies", "intelligence", "schedule", "language", "recipes", "retention", "scope", "roles", "privacy",
    "plugins"].map(
    (tab) => ({ path: `/settings/${tab}`, install: installSettingsRoutes }),
  ),
];

test("the pseudo scan cannot be bypassed by a bracket, an arbitrary exemption or non-Latin text", async ({page}) => {
  await page.setContent('<main><p>⟦ĥéļļö⟧ plain suffix</p><p data-copy="anything">Hidden literal</p><p>未提取文本</p><p title="Repeating literal">Repeating literal</p><p data-copy="content" translate="no">Stripe</p><p>⟦ĥéļļö⟧</p></main>');
  expect(await unbracketed(page)).toEqual(["⟦ĥéļļö⟧ plain suffix","Hidden literal","未提取文本","Repeating literal","title=Repeating literal"]);
});

for (const { path, install } of SCREENS) {
  test(`${path} says only the catalog's words, and marks what RoleBand did not write`, async ({ page }) => {
    await bootPseudo(page);
    await install(page);
    await page.goto(path);
    await expect(page.locator("h1").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    // Proof of life: the pseudo locale is active, so an empty list means something.
    await expect(page.locator("main").getByText(/⟦/).first()).toBeVisible();
    expect(await unbracketed(page, "main, [role='dialog']"), `${path}: plain text`).toEqual([]);
  });
}

// The Board through the first scan: an empty board a third of the way in
// (its link to Profile), a list with the scan's line and its end note, and an
// empty board once every company is read.
test("the Board during and after the first scan says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installBoardRoutes(page);
  await mockGet(page, "/api/companies/directory/status", (route) => route.fulfill({ json: {
    size: 4_200, following: false, since: null, checked: 0, to_check: 4_123, with_roles: 0, waiting_for_power: false,
  } }));
  const scan = (ever_read: number, running: boolean) => ({
    ...statusFixture, running, last_run_started_at: new Date(Date.now() - 4 * 60_000).toISOString(),
    jobs: [], scheduler: { ...statusFixture.scheduler, required: 150, ever_read },
  });
  const empty = { ...jobListFixture, items: [], total: 0 };
  for (const [status, list, name] of [
    [scan(50, true), empty, "empty, a third read"],
    [scan(12, true), twoJobList, "a list mid-scan"],
    [scan(150, false), empty, "empty, every company read"],
  ] as const) {
    await page.unroute("/api/status");
    await page.unroute("/api/jobs?**");
    await mockGet(page, "/api/status", (route) => route.fulfill({ json: status }));
    await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: list }));
    await page.goto("/");
    await expect(page.locator(".board-first-scan, .board-first-scan-line, .board-content .empty").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await unbracketed(page, "main"), `/ ${name}`).toEqual([]);
  }
});

// Settings > Schedule partway through: a scan running, a full scan whose
// length is a guess, and that full scan's inspector.
test("a running scan, a guessed length and a scan's inspector say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await mockGet(page, "/api/schedule?**", (route) => route.fulfill({ json: syncScheduleUnderway }));
  await page.goto("/settings/schedule");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  // The running scan's row says its time in the catalog's words.
  await expect(page.locator(".schedule-upcoming-row time").first()).toContainText("⟦");
  expect(await unbracketed(page, "main"), "/settings/schedule with a scan running").toEqual([]);

  await page.getByRole("main").locator("button.plan-handle.reconcile").press("Enter");
  const inspector = page.getByRole("dialog");
  await expect(inspector).toBeVisible();
  await expect(inspector.getByText(/⟦/).first()).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "a full scan's inspector").toEqual([]);
});

// Settings > AI with choices held back: the card's last line names each kind,
// and the gears lay every category and kind of change out as a grid, for all
// apps and for one.
test("assistant apps with choices held back, and what apps get, say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({ json: {
    ...agentAccessFixture,
    enabled: true,
    allow_writes: true,
    categories: { ...agentAccessFixture.categories, offer: "not_shared", candidate: "local_only" },
    groups: { ...agentAccessFixture.groups, tuning_radar: "off" },
    apps: agentAccessFixture.apps.map((app) => app.app === "codex"
      ? { ...app, categories: { ...app.categories, public_posting: "not_shared" }, groups: { ...app.groups, keeping_findings: "off" } }
      : app),
  } }));
  await page.goto("/settings/intelligence");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  const held = page.locator(".intel-access-held");
  await expect(held.locator(":scope > span")).toHaveCount(2);
  expect(await unbracketed(page, "main"), "/settings/intelligence with choices held back").toEqual([]);

  // Every name here is pseudo-localised, so each gear is found by what it governs.
  await page.locator(".intel-access-gate .intel-gear").click();
  const all = page.getByRole("dialog");
  await expect(all.getByRole("radio")).toHaveCount(23);
  expect(await unbracketed(page, "[role='dialog']"), "What all apps get").toEqual([]);
  await page.keyboard.press("Escape");
  await expect(all).toBeHidden();

  await page.locator(".intel-tile[data-app='codex'] .intel-gear").click();
  const app = page.getByRole("dialog");
  await expect(app.locator(".intel-access-lock")).toHaveCount(3);
  // Postings are held back from Codex app alone: this is its dialog, not another app's.
  await expect(app.locator("input[name='access-public_posting']").nth(1)).toBeChecked();
  expect(await unbracketed(page, "[role='dialog']"), "What Codex app gets").toEqual([]);
});

// What the person looks for and the schedule are the assistant's words, marked as such.
test("the Top picks load failure, card, Remove question and scope dialog say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  let available = false;
  await mockGet(page, "/api/picks/state", (route) => available
    ? route.fulfill({ json: healthyState({
      health: "late", waiting: 40, schedule: "daily 09:30 and 17:30", brief_summary: "Staff level and above, remote in the EU.",
    }) })
    : route.fulfill({ status: 503, json: {} }));
  await page.goto("/settings/intelligence");
  const failure = page.getByRole("alert").filter({ has: page.getByRole("button", { name: /⟦/ }) });
  await expect(failure.getByRole("heading")).toHaveText(/⟦/);
  expect(await unbracketed(page, "[role='alert']"), "the Top picks load failure").toEqual([]);

  available = true;
  await failure.getByRole("button").click();
  const card = page.locator("[data-testid='top-picks-card']");
  await expect(card.getByText(/⟦/).first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/intelligence with Top picks set up").toEqual([]);

  await card.locator(".ui-btn-danger").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the Remove question").toEqual([]);
  await page.getByRole("dialog").locator(".ledger-form-actions .ui-btn:not(.ui-btn-danger)").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Where the checks look, with one kind's families open and a filter emptied.
  await card.locator(".intel-scope-row > .ui-btn").click();
  const scope = page.getByRole("dialog");
  await scope.locator(".intel-scope-kind-head .ui-btn").first().click();
  await scope.locator(".intel-scope-place .ui-btn").first().click();
  await expect(scope.locator(".intel-picks-field-note")).toHaveText(/⟦/);
  expect(await unbracketed(page, "[role='dialog']"), "where the checks look").toEqual([]);
});

// The person's words and a role's name are theirs and the employer's, marked as such.
test("what the person told their assistant, a correction and its question say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await mockGet(page, "/api/told", (route) => route.fulfill({ json: { items: [
    toldItemFixture({ pinned: true, earlier: [{ words: "I managed ten people.", told_at: "2026-12-01T12:00:00Z" }] }),
    toldItemFixture({ id: 2, told_at_exact: false, hidden: true }),
    ...[3, 4, 5, 6].map((id) => toldItemFixture({ id, made_by: "person", host: null })),
  ] } }));
  await page.goto("/settings/intelligence");
  const card = page.locator("[data-testid='told-card']");
  await expect(card.getByRole("heading", { level: 2 })).toHaveText(/⟦/);
  await card.locator(".intel-told-disclose").click();
  expect(await unbracketed(page, "[data-testid='told-card']"), "what the person told their assistant").toEqual([]);

  await card.locator(".intel-told-acts .ui-btn").first().click();
  // Figures: the scan reads a field's text as it reads the screen's.
  await card.getByRole("textbox").fill("1".repeat(601));
  await expect(card.locator(".intel-picks-field-note")).toHaveText(/⟦/);
  expect(await unbracketed(page, "[data-testid='told-card']"), "a correction that is too long").toEqual([]);

  await card.locator(".intel-told-delete-all").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the question before everything is deleted").toEqual([]);
});

/* The states a populated fixture never shows: nothing to list, a surface laid
 * over the page, and the first run. */
test("an empty Board, an empty feed, the palette and the first run say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installBoardRoutes(page);
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: { ...jobListFixture, total: 0, items: [] } }));
  await page.goto("/");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/ with no roles").toEqual([]);

  await page.keyboard.press("ControlOrMeta+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the command palette").toEqual([]);
  await page.keyboard.press("Escape");

  await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: { ...notificationsFixture, total: 0, items: [] } }));
  await page.goto("/notifications");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/notifications with nothing").toEqual([]);
});

test("the first run says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installEveryRoute(page);
  await page.route("/api/profile", (route) => route.fulfill({ json: { profile: null, scope_configured: false } }));
  await page.goto("/welcome");
  await expect(page.locator("h1, h2").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.getByText(/⟦/).first()).toBeVisible();
  expect(await unbracketed(page, "body"), "/welcome").toEqual([]);
});

// Usage sharing's question, as a configured install meets it (docs/architecture.md).
test("the usage-sharing question says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installEveryRoute(page);
  await page.route("/api/usage", (route) => route.fulfill({ json: usageStateFixture("undecided") }));
  await page.goto("/");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/⟦/).first()).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "usage-sharing question").toEqual([]);
});


// Settings > Plugins: nothing installed, and the approval dialog.
test("Plugins with nothing installed and its approval dialog say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await mockGet(page, "/api/plugins", (route) => route.fulfill({ json: pluginsFixture({ plugins: [] }) }));
  await page.goto("/settings/plugins");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins with nothing installed").toEqual([]);

  await mockGet(page, "/api/plugins", (route) => route.fulfill({ json: pluginsFixture({ available: false, plugins: [] }) }));
  await page.goto("/settings/plugins");
  await expect(page.getByTestId("plugins-coming-soon")).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins coming soon").toEqual([]);

  await mockGet(page, "/api/plugins", (route) => route.fulfill({ json: pluginsFixture({
    plugins: [pluginFixture({ state: "needs_approval", active_slots: [], last_run: null, last_clean_at: null })],
  }) }));
  // Every part of what approval records: facts and their trust, older rows and
  // their family spellings (third-party, through Content), what it receives.
  const detail = pluginDetailFixture();
  await mockGet(page, "/api/plugins/example-pay", (route) => route.fulfill({ json: { ...detail, approval: {
    ...detail.approval, slots: ["pay.levels", "company.facts"], fact_fields: ["headcount"], fact_rank: 40,
  } } }));
  await page.goto("/settings/plugins");
  await page.getByRole("main").getByRole("checkbox").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the plugin approval dialog").toEqual([]);
});

// An update that lapsed the approval of a plugin left on: the row, and its
// approval through Review on its settings, which says approving uses it again.
test("a plugin waiting for approval while on says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await mockGet(page, "/api/plugins", (route) => route.fulfill({ json: pluginsFixture({
    plugins: [pluginLapsedFixture()] }) }));
  await mockGet(page, "/api/plugins/example-pay", (route) => route.fulfill({ json: pluginDetailFixture({
    ...pluginLapsedFixture(), runs: [] }) }));
  await page.goto("/settings/plugins");
  await expect(page.getByTestId("plugin-row-example-pay")).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins with an approval lapsed while on").toEqual([]);
  await page.goto("/settings/plugins/example-pay");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins/example-pay, approval lapsed while on").toEqual([]);
  // Review sits in the plugin's own card, in the row that says it waits for approval.
  await page.getByRole("main").getByRole("region").first().getByRole("button").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the approval dialog of a plugin still on").toEqual([]);
});

// One plugin's settings, populated: schedule, history, remove.
test("a plugin's settings say only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  await page.goto("/settings/plugins/example-pay");
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins/example-pay").toEqual([]);
  await page.getByRole("main").getByRole("button").last().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await unbracketed(page, "[role='dialog']"), "the uninstall dialog").toEqual([]);
});

/* A fresh install's pay, no plugin on: a role priced by its base
 * alone on the Board, and the company table that carries such an estimate. */
test("an estimated base on the Board and in the Pay tab's company table says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installBoardRoutes(page);
  const baseOnly = { ...twoJobList.items[0], comp_low: null, comp_high: null, comp_median: null,
    comp_base_low: 212_500, comp_base_median: 250_000, comp_base_high: 287_500 };
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: { ...twoJobList, items: [baseOnly] } }));
  await page.goto("/");
  await expect(page.locator(".job-row .comp")).toContainText("⟦");
  expect(await unbracketed(page, "main"), "/ with an estimated base").toEqual([]);

  await installEveryRoute(page);
  await mockGet(page, "/api/statistics/compensation**", (route) => route.fulfill({ json: {
    posted: {
      min_employers: 5, min_ranges: 8, default_country: "US", your_levels: ["senior"],
      excluded: { not_base: 0, not_yearly: 0, implausible: 0, no_country: 0, placed_by_pay: 0, without_country: 0 },
      countries: [{
        country: "US", currency: "USD", ranges: 0, yours: true, levels: [], other_currency: 0,
        not_placed: { roles: 0, ranges: 0 }, bands: [],
        excluded: { not_base: 0, not_yearly: 0, implausible: 0, placed_by_pay: 0 },
      }],
    },
    disclosure: { overall: { open: 40, checked: 0, disclosed: 0, rate: null }, by_level: [] },
  } }));
  await mockGet(page, "/api/statistics/pay-table**", (route) => route.fulfill({ json: {
    country: "US", level_band: "senior", currency: "USD", skill: null, estimates: true,
    rows: [{
      company: "google", followed_as_set: false, open_roles: 25, posting: 0, checked: 25, currency: null,
      low: null, high: null, ranges: [], other_currency: false, reason: "none",
      estimate_base: { low: 196_000, high: 196_000, families: ["product_management"] },
      estimate_total: null, equity: { vehicle: "rsu", vesting: "25/25/25/25", rule: null },
    }],
    not_placed: [{ company: "google", roles: 4 }], skills: [], min_skill_roles: 3,
    by_discipline: { min_employers: 5, min_ranges: 8, max_employer_share: 0.4, disciplines: [] },
  } }));
  await page.goto("/statistics/compensation");
  // The table itself: the rest of the Pay tab is scanned by its own specs.
  await expect(page.locator("main section.pay-table-panel")).toContainText("⟦");
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main section.pay-table-panel"), "the Pay tab's company table").toEqual([]);
});

// A plugin partway through a long pass that also answers from what RoleBand read
// before: the row (how far its update got, how many companies are fresh, Start
// named by its plugin) and its settings (fresh and adopted per kind, the last
// update's progress, each update's time and an error's own words).
test("a plugin partway through a long pass says only the catalog's words", async ({ page }) => {
  await bootPseudo(page);
  await installSettingsRoutes(page);
  const runs = [pluginRunStoppedFixture(), pluginRunErroredFixture(), pluginRunContinuingFixture()];
  await mockGet(page, "/api/plugins", (route) => route.fulfill({ json: pluginsFixture({
    plugins: [pluginFixture(), pluginAdoptingFixture({ paused: false, last_run: pluginRunContinuingFixture() })] }) }));
  await mockGet(page, "/api/plugins/example-ladder", (route) => route.fulfill({ json: pluginDetailFixture({
    ...pluginAdoptingFixture(), runs }) }));
  await page.goto("/settings/plugins");
  await expect(page.getByTestId("plugin-row-example-ladder")).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins, a plugin partway through a pass").toEqual([]);
  await page.goto("/settings/plugins/example-ladder");
  await expect(page.locator("h1").first()).toBeVisible();
  await expect(page.locator("time").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(await unbracketed(page, "main"), "/settings/plugins/example-ladder").toEqual([]);
});

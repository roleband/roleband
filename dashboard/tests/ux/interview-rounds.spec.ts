import type { ApplicationCard, ApplicationInterview, JobSkill } from "../../src/api";
import { msg } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture } from "../../src/test/fixtures";
import { installBoardRoutes } from "./boardHarness";
import type { Locator } from "@playwright/test";
import { expect, mockApi, mockGet, test, viewChoices, type Page } from "./fixtures";

/* A role's interview rounds are a sequence: each keeps its place whatever its
 * date, a round whose day is not known yet stands in its place and says so,
 * and the next round to come is prepared for on its own (docs/decisions/0051).
 * The API is a small store, so a re-read after a write shows the write. */

const CARD: ApplicationCard = applicationCardFixture({
  job_id: 505, pursuit_id: 50, stage: "interviewing", title: "Group Product Manager", company: "stripe",
});

const round = (id: number, position: number, label: string, at: Date | null): ApplicationInterview => ({
  id, position, label, scheduled_at: at ? at.toISOString() : null, all_day: false, format: null, link: null,
  outcome: null, notes: null, prepared: [], calendar_uid: `interview-${id}@roleband`,
  created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
});

const python: JobSkill = {
  concept_id: 1, slug: "python", facet: "technology", category: "language", importance_band: "core",
  importance_score: 90, confidence: "high", modality: "required", proficiency: "unspecified", evidence: [],
};

/** The role's rounds as the server keeps them, and every change written to one. */
async function installRounds(page: Page, start: ApplicationInterview[]) {
  let rounds = start.map((one) => ({ ...one }));
  const writes: Array<{ id: number; body: Record<string, unknown> }> = [];
  // Every board column on show; the rest of the app as the board harness answers it.
  await viewChoices(page, { "pipeline.board-hidden": [] });
  await installBoardRoutes(page);
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [CARD] } }));
  await mockGet(page, "/api/applications/calendar**", (route) => route.fulfill({ json: { items: [] } }));
  await mockGet(page, "/api/applications/505", (route) => route.fulfill({
    json: applicationDetailFixture({ application: CARD, interviews: rounds }),
  }));
  await mockGet(page, "/api/applications/505/activity", (route) => route.fulfill({ json: { items: [] } }));
  await mockGet(page, "/api/jobs/505", (route) => route.fulfill({ json: jobDetailFixture({
    id: 505, company: CARD.company, title: CARD.title, is_favorite: true,
    requirements: { state: "ready", extractor_version: "1", skills: [python], qualifications: [], required_years: null },
    pursuit: {
      id: 50, job_id: 505, stage: "interviewing", priority: CARD.priority, notes: null,
      next_action: null, next_action_due: null,
      created_at: "2026-10-20T09:00:00Z", updated_at: "2026-11-04T12:00:00Z",
    },
  }) }));
  await mockApi(page, "PATCH", "/api/jobs/505/pursuit/interviews/*", async (route, request) => {
    const id = Number(new URL(request.url()).pathname.split("/").pop());
    const body = request.postDataJSON() as Record<string, unknown>;
    writes.push({ id, body });
    rounds = rounds.map((one) => (one.id === id ? { ...one, ...body } as ApplicationInterview : one));
    await route.fulfill({ json: { interview: rounds.find((one) => one.id === id) } });
  });
  return { writes };
}

const posting = (page: Page) => page.locator(".cover.job-detail");
const roundRow = (page: Page, label: string) => posting(page).locator(".app-ws-round", { hasText: label });
const names = (page: Page) => posting(page).locator(".app-ws-round .app-ws-round-name");
const tick = (page: Page, label: string, item: string) =>
  roundRow(page, label)
    .getByRole("list", { name: msg("applications-round-prep", { label }) })
    .getByRole("button", { name: msg("applications-round-prep-tick", { item }) });

test("three rounds, the middle with no day yet: each keeps its place, the first prepares, and the middle keeps its place when it gets a day", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  // The final round was booked first and falls before the screen: it is still third.
  const { writes } = await installRounds(page, [
    round(31, 1, "Screen", new Date(2026, 10, 9, 15, 0)),
    round(32, 2, "Technical", null),
    round(33, 3, "Final", new Date(2026, 10, 6, 11, 0)),
  ]);

  await page.goto("/company/stripe/job/505?tab=workspace");
  await expect(names(page)).toHaveText(["Screen", "Technical", "Final"]);
  await expect(roundRow(page, "Technical").locator(".app-ws-round-when")).toHaveText(msg("applications-round-no-date"));
  const calendar = (label: string) =>
    roundRow(page, label).getByRole("button", { name: msg("applications-interview-calendar-label", { label }) });
  await expect(calendar("Screen")).toHaveCount(1);
  await expect(calendar("Technical"), "a round with no day has nothing for a calendar").toHaveCount(0);

  // The next round in the sequence is prepared for; the later ones are a line each.
  const item = msg("applications-prep-skill", { skill: "Python" });
  const checklist = (label: string) => roundRow(page, label).getByRole("list", { name: msg("applications-round-prep", { label }) });
  await expect(checklist("Technical")).toHaveCount(0);
  await expect(checklist("Final")).toHaveCount(0);
  await tick(page, "Screen", item).click();
  await expect.poll(() => writes).toEqual([{ id: 31, body: { prepared: ["skill:python"] } }]);
  await page.reload();
  await expect(tick(page, "Screen", item)).toHaveAttribute("aria-pressed", "true");

  // The technical round gets its day, after the final's: it stays second.
  await roundRow(page, "Technical").getByRole("button", { name: msg("applications-interview-edit-label", { label: "Technical" }) }).click();
  const form = page.getByRole("dialog", { name: msg("applications-interview-edit-title") });
  await form.getByRole("button", { name: "Thu, Nov 12", exact: true }).click();
  await form.getByRole("button", { name: msg("applications-interview-edit-submit") }).click();
  await expect(form).toHaveCount(0);
  const dated = writes.at(-1)!;
  expect(dated.id).toBe(32);
  const day = new Date(dated.body.scheduled_at as string);
  expect([day.getFullYear(), day.getMonth(), day.getDate()]).toEqual([2026, 10, 12]);

  await page.reload();
  await expect(names(page)).toHaveText(["Screen", "Technical", "Final"]);
  await expect(roundRow(page, "Technical").locator(".app-ws-round-when")).not.toHaveText(msg("applications-round-no-date"));
  await expect(calendar("Technical")).toHaveCount(1);
});

test("a role whose only round to come has no day says so on its card, and names the round to a screen reader and under the pointer", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const waiting = round(32, 2, "Technical", null);
  const card = { ...CARD, unscheduled_round: { id: 32, position: 2, label: "Technical", scheduled_at: null, all_day: false,
    format: null, link: null, calendar_uid: waiting.calendar_uid } };
  await installRounds(page, [waiting]);
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));

  await page.goto("/pipeline/board");
  const tile = page.getByRole("region", { name: "Interviewing" }).locator(".app-tile", { hasText: CARD.title });
  const signal = tile.locator('[data-signal="round"]');
  await expect(signal.locator(".app-signal-words")).toHaveText(msg("applications-round-no-date"));
  await expect(signal.getByText(msg("applications-card-round-spoken", { label: "Technical", when: msg("applications-round-no-date") }))).toHaveCount(1);
  const box = (await signal.boundingBox())!;
  await page.mouse.move(box.x + 7, box.y + box.height / 2);
  await expect(page.locator(".ui-tip")).toContainText("Technical");
});

/* Saved notes take the place of the button that asked for them, so there is no
   opener left for the form to hand the keyboard back to. */
test("notes saved from Prepare leave the keyboard on the round's edit button", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const { writes } = await installRounds(page, [round(31, 1, "Screen", new Date(2026, 10, 9, 15, 0))]);
  await page.goto("/company/stripe/job/505?tab=workspace");
  const prepare = roundRow(page, "Screen").getByRole("button", { name: msg("applications-ws-round-prepare") });
  await prepare.focus();
  await page.keyboard.press("Enter");
  const form = page.getByRole("dialog", { name: msg("applications-interview-edit-title") });
  await expect(form.getByLabel(msg("applications-interview-notes"))).toBeFocused();
  await page.keyboard.type("Priya, head of design");
  await form.getByRole("button", { name: msg("applications-interview-edit-submit") }).focus();
  await page.keyboard.press("Enter");
  await expect(form).toHaveCount(0);
  expect(writes).toHaveLength(1);
  await expect(prepare).toHaveCount(0);
  await expect(roundRow(page, "Screen").getByRole("button", { name: msg("applications-interview-edit-label", { label: "Screen" }) }))
    .toBeFocused();
});

/* What a person reads while preparing opens beside their work. */
test("reading up on the company opens a new tab, and the role stays open on the tab it was on", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  await installRounds(page, [round(31, 1, "Screen", new Date(2026, 10, 9, 15, 0))]);
  // The address the new tab asks for is what is under test, not its screen.
  await page.context().route((url) => url.pathname === "/company/stripe", (route) =>
    route.fulfill({ contentType: "text/html", body: "<title>Company</title>" }));
  const opensBeside = async (link: Locator, here: RegExp) => {
    const popup = page.waitForEvent("popup");
    await link.click();
    const tab = await popup;
    await expect(tab).toHaveURL(/\/company\/stripe$/);
    await tab.close();
    await expect(page).toHaveURL(here);
  };

  await page.goto("/company/stripe/job/505?tab=workspace");
  const company = posting(page).locator(".jd-hero")
    .getByRole("link", { name: msg("shared-company-chip-aria", { company: "Stripe" }) });
  await opensBeside(
    roundRow(page, "Screen").getByRole("link", { name: msg("applications-prep-company", { company: "Stripe" }) }),
    /\/job\/505\?tab=workspace$/,
  );
  await opensBeside(company, /\/job\/505\?tab=workspace$/);
  await expect(roundRow(page, "Screen")).toBeVisible();

  // The name does the same on the role's other tab.
  await page.goto("/company/stripe/job/505?tab=posting");
  await opensBeside(company, /\/job\/505\?tab=posting$/);
});

import type { Locator } from "@playwright/test";
import type { ApplicationCard } from "../../src/api";
import { msg } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture, stepFixture } from "../../src/test/fixtures";
import { installBoardRoutes, installJobDetailRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test, viewChoices, type Page } from "./fixtures";

/* A Board card's last row, drawn: glyphs with their days on one line at the
 * column's narrowest, whose words give way in order and never in part, whose
 * tips open under a pointer that still presses and drags the card itself. */

const NOW = new Date(2026, 11, 17, 10, 0);
const on = (day: number, hour = 9) => new Date(2026, 11, day, hour, 30).toISOString();
const round = (label: string, at: string | null, format: "video" | null = null) => ({
  id: 5, position: 1, calendar_uid: "interview-5@roleband", label, scheduled_at: at, all_day: false, format, link: null,
});
const LATE = "Ask the recruiter whether the seat was filled";
const URGENT = { priority: 5, priority_set: true };
const recent = { stage_since: on(16), last_activity_at: on(16), last_contact_at: on(16) };
/** The reader's 10 November, 37 calendar days back in any time zone. */
const longAgo = new Date(2026, 10, 10, 9, 30).toISOString();
const silent = { stage_since: longAgo, last_activity_at: on(16), last_contact_at: longAgo };

// Every title is short enough for one line, so only the row tells heights apart.
/** An interview tomorrow at an hour, a late step, a closed posting, a priority. */
const crowded = applicationCardFixture({
  job_id: 1, pursuit_id: 1, stage: "interviewing", title: "Crowded", company: "stripe", ...recent, ...URGENT, posting_status: "closed",
  next_interview: round("Hiring manager", on(18, 10), "video"), unscheduled_round: round("Final", null),
  steps: [stepFixture({ id: 11, text: LATE, due: on(15) }), stepFixture({ id: 12, text: "Book the train", due: on(21) }), stepFixture({ id: 13, text: "Read their papers" })],
});
/** The same, with the interview twelve days out. */
const distant = applicationCardFixture({ ...crowded, job_id: 2, pursuit_id: 2, title: "Distant", unscheduled_round: null, next_interview: round("Onsite", on(29, 10)) });
const asked = applicationCardFixture({ ...crowded, job_id: 3, pursuit_id: 3, title: "Asked", awaiting_outcome: round("Screen", on(16)) });
const bare = applicationCardFixture({ job_id: 4, pursuit_id: 4, stage: "researching", title: "Bare", company: "stripe", ...recent });
const undated = applicationCardFixture({ ...bare, job_id: 5, pursuit_id: 5, title: "Undated", steps: [stepFixture({ id: 51, text: LATE })] });
const closedEarly = applicationCardFixture({ ...bare, job_id: 6, pursuit_id: 6, title: "Closed early", posting_status: "closed" });
const quiet = applicationCardFixture({
  job_id: 7, pursuit_id: 7, stage: "applied", title: "Quiet", company: "stripe", ...silent,
  ...URGENT, steps: [stepFixture({ id: 71, text: LATE, due: on(30) })],
});
/** Left in Researching since then, its one step long past its day. */
const stalled = applicationCardFixture({
  job_id: 10, pursuit_id: 10, stage: "researching", title: "Stalled", company: "stripe", ...recent, last_activity_at: longAgo,
  ...URGENT, posting_status: "closed", steps: [stepFixture({ id: 101, text: LATE, due: on(2) })],
});
const calm = applicationCardFixture({ job_id: 8, pursuit_id: 8, stage: "applied", title: "Calm", company: "stripe", ...recent });
const ended = applicationCardFixture({
  job_id: 9, pursuit_id: 9, stage: "rejected", ended_at_stage: "interviewing", title: "Ended", company: "stripe", ...recent, posting_status: "closed",
});
const CARDS = [crowded, distant, asked, bare, undated, closedEarly, quiet, stalled, calm, ended];

async function openBoard(page: Page, { language = "en", cards = CARDS }: { language?: string; cards?: ApplicationCard[] } = {}) {
  const moves: Array<{ jobId: number; stage: string }> = [];
  let stored = cards;
  await page.clock.setFixedTime(NOW);
  await viewChoices(page, { "pipeline.board-hidden": [] });
  await installBoardRoutes(page);
  await installJobDetailRoutes(page);
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: stored } }));
  // The role a press opens, and its Workspace.
  const cardAt = (url: string) => stored.find((card) => card.job_id === Number(new URL(url).pathname.split("/")[3]))!;
  await mockGet(page, /\/api\/jobs\/\d+$/, (route, request) => {
    const { job_id, company, title, posting_status } = cardAt(request.url());
    return route.fulfill({ json: jobDetailFixture({ id: job_id, company, title, status: posting_status, is_favorite: true }) });
  });
  await mockGet(page, "/api/applications/*", (route, request) =>
    route.fulfill({ json: applicationDetailFixture({ application: cardAt(request.url()) }) }));
  await mockGet(page, "/api/applications/*/activity", (route) => route.fulfill({ json: { items: [] } }));
  await mockApi(page, "PUT", "/api/jobs/*/pursuit", (route, request) => {
    const jobId = Number(new URL(request.url()).pathname.split("/")[3]);
    const { stage } = request.postDataJSON() as Pick<ApplicationCard, "stage">;
    moves.push({ jobId, stage });
    stored = stored.map((card) => (card.job_id === jobId ? { ...card, stage } : card));
    return route.fulfill({ json: { pursuit: { id: jobId, stage, priority: 3, notes: null, next_action: null, next_action_due: null, updated_at: NOW.toISOString() } } });
  });
  await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language, region: null } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/board");
  await expect(tile(page, crowded).locator('[data-signal="round"]')).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  return { moves };
}

const tile = (page: Page, card: ApplicationCard) => page.locator(`.app-tile[data-job-id="${card.job_id}"]`);
const signal = (page: Page, card: ApplicationCard, kind: "round" | "step" | "quiet" | "stalled" | "notice") => tile(page, card).locator(`[data-signal="${kind}"]`);
/** The words a signal shows beside its glyph, as drawn: none when it is its glyph alone. */
const words = (of: Locator) => of.locator(".app-signal-words:visible");
const tip = (page: Page) => page.locator(".ui-tip");
/** Why a test that points at a signal has no phone run. */
const HOVERS = "a tip, and a press or a drag at a point, need a mouse";

/** The title link covers the row, so the pointer goes to a place, as a person's does. */
async function point(page: Page, at: Locator) {
  await at.scrollIntoViewIfNeeded();
  const box = (await at.boundingBox())!;
  const place = { x: box.x + Math.min(box.width / 2, 8), y: box.y + box.height / 2 };
  await page.mouse.move(place.x, place.y);
  return place;
}

for (const language of ["en", "es", "zh-Hans"]) {
  test(`every row is one line inside its card at the narrowest column, with every glyph whole (${language})`, async ({ page }) => {
    await openBoard(page, { language });
    const read = () => page.locator(".app-tile").evaluateAll((tiles) => tiles.map((one) => {
      const row = one.querySelector<HTMLElement>(".app-signals");
      const start = row?.querySelector(".app-signals-start")?.getBoundingClientRect();
      const end = row?.querySelector(".app-signals-end")?.getBoundingClientRect();
      const glyphs = [...one.querySelectorAll(".app-signals-start .app-signal-glyph")].map((glyph) => glyph.getBoundingClientRect());
      return {
        id: Number((one as HTMLElement).dataset.jobId),
        tall: Math.round(one.getBoundingClientRect().height),
        row: row ? Math.round(row.getBoundingClientRect().height) : null,
        inside: !start || glyphs.every((glyph) => glyph.width >= 13 && glyph.right <= start.right + 0.5),
        apart: !start || !end || start.right <= end.left,
        // Every word the row still draws, whole: none ends in dots.
        whole: [...one.querySelectorAll<HTMLElement>(".app-signal-words, .app-signal-lull")].filter((text) => text.offsetWidth)
          .every((text) => text.scrollWidth <= text.clientWidth),
      };
    }));
    const cards = await read();
    expect(cards).toHaveLength(CARDS.length);
    const rows = cards.filter((card) => card.row != null);
    expect(new Set(rows.map((card) => card.row)), "one height for every row").toEqual(new Set([20]));
    expect(cards.filter((card) => !card.inside || !card.apart), "a glyph cut or run into the row's end").toEqual([]);
    // Beside a bare ring, a notice and a priority, the words that lead still fit.
    expect(rows.find((card) => card.id === asked.job_id)!.whole, "a round that asks keeps its words whole").toBe(true);
    expect(rows.find((card) => card.id === quiet.job_id)!.whole, "Gone quiet and its age stay whole").toBe(true);
    expect(rows.find((card) => card.id === stalled.job_id)!.whole, "Stalled and its age stay whole beside a late step").toBe(true);
    expect(cards.filter((card) => card.row == null).map((card) => card.id).sort(), "no row with nothing set, and none on an ended card")
      .toEqual([bare.job_id, calm.job_id, ended.job_id]);
    // A one-line title makes a card of one of two heights: with a row, or without.
    expect(new Set(rows.map((card) => card.tall)).size).toBe(1);
    const tall = (card: ApplicationCard) => cards.find((one) => one.id === card.job_id)!.tall;
    expect(tall(bare)).toBe(tall(calm));
    expect(tall(bare), "an absent row leaves no room behind").toBeLessThanOrEqual(rows[0].tall - 20);
  });
}

test("a crowded row keeps tomorrow on the calendar and leaves the late step its red ring; a far interview leaves the step its words", async ({ page }) => {
  await openBoard(page);
  await expect(words(signal(page, crowded, "round"))).toHaveText(msg("applications-posting-due-day", { offset: 1, date: "" }));
  await expect(words(signal(page, crowded, "step"))).toHaveCount(0);
  await expect(words(signal(page, distant, "round"))).toHaveCount(0);
  await expect(words(signal(page, distant, "step"))).toHaveText(msg("applications-card-overdue", { days: 2 }));
  await expect(words(signal(page, asked, "round"))).toHaveText(msg("applications-card-ask-outcome"));

  // Late reads the same on the bare ring as on the words, and a step with no day does not.
  const ink = (of: Locator) => of.locator(".app-signal-ring").evaluate((el) => getComputedStyle(el).borderTopColor);
  const late = await signal(page, distant, "step").locator(".app-signal-day").evaluate((el) => getComputedStyle(el).color);
  expect(await ink(signal(page, crowded, "step"))).toBe(late);
  expect(await ink(signal(page, undated, "step"))).not.toBe(late);

  // A wide window has room for all of it, the hour included, with no reload.
  await page.setViewportSize({ width: 3600, height: 1200 });
  await expect(words(signal(page, crowded, "step"))).toHaveText(msg("applications-card-overdue", { days: 2 }));
  await expect(words(signal(page, crowded, "round"))).toHaveText(/10:30/);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(words(signal(page, crowded, "step"))).toHaveCount(0);
});

test("the words settle the same with reduced motion and without", async ({ page }) => {
  // Reduced motion gives properties a moment's transition, in which a width reads as it was.
  for (const reducedMotion of ["reduce", "no-preference"] as const) {
    await page.emulateMedia({ reducedMotion });
    await openBoard(page);
    await expect(words(signal(page, crowded, "step")), reducedMotion).toHaveCount(0);
    await expect(words(signal(page, crowded, "round")), reducedMotion).toHaveText(msg("applications-posting-due-day", { offset: 1, date: "" }));
  }
});

test("a closed posting is red only while the person could still have applied", async ({ page }) => {
  await openBoard(page);
  const ink = (of: Locator) => of.evaluate((el) => getComputedStyle(el).color);
  const danger = await signal(page, distant, "step").locator(".app-signal-day").evaluate((el) => getComputedStyle(el).color);
  expect(await ink(signal(page, closedEarly, "notice"))).toBe(danger);
  const news = await ink(signal(page, crowded, "notice"));
  expect(news).not.toBe(danger);
  expect(await ink(signal(page, ended, "notice")), "on an ended card it is news too").toBe(news);

  // It ends the ended card's own line rather than starting another.
  const line = (await tile(page, ended).locator(".app-tile-ending").boundingBox())!;
  const glyph = (await signal(page, ended, "notice").boundingBox())!;
  expect(glyph.x).toBeGreaterThanOrEqual(line.x + line.width);
  expect(glyph.y + glyph.height).toBeLessThanOrEqual(line.y + line.height + 1);
});

test("the words behind a glyph open under the pointer, and go with it, with Escape and with a press", async ({ page, isMobile }) => {
  test.skip(isMobile, HOVERS);
  await openBoard(page);
  await point(page, signal(page, crowded, "step"));
  await expect(tip(page).locator(".eyebrow")).toHaveText(msg("applications-ws-next"));
  await expect(tip(page).getByRole("listitem", { includeHidden: true })).toHaveText([
    `${LATE}${msg("applications-card-overdue", { days: 2 })}`, "Book the trainMon", "Read their papers",
  ]);

  await point(page, signal(page, crowded, "round"));
  await expect(tip(page).locator(".eyebrow")).toHaveText(msg("applications-facts-interviews"));
  await expect(tip(page).getByRole("listitem", { includeHidden: true })).toHaveText([
    /^Hiring manager.*10:30.*Video$/, `Final${msg("applications-round-no-date")}`,
  ]);

  await point(page, signal(page, crowded, "notice"));
  await expect(tip(page)).toHaveText(msg("applications-card-posting-closed"));
  await page.keyboard.press("Escape");
  await expect(tip(page)).toHaveCount(0);

  const at = await point(page, signal(page, quiet, "quiet"));
  await expect(tip(page)).toHaveText(msg("applications-card-last-contact", { date: "Nov 10" }));
  await page.mouse.down();
  await expect(tip(page), "a pressed pointer opens or carries the card").toHaveCount(0);
  await page.mouse.move(at.x + 2, at.y);
  await expect(tip(page)).toHaveCount(0);
  await page.mouse.move(5, 5);
  await page.mouse.up();

  // Away from any signal, over the title, nothing opens.
  await point(page, tile(page, crowded).locator(".app-tile-title"));
  await expect(tip(page)).toHaveCount(0);
});

test("a tip near the window's foot opens above its signal, whole", async ({ page, isMobile }) => {
  test.skip(isMobile, HOVERS);
  await openBoard(page);
  const target = signal(page, crowded, "step");
  const box = (await target.boundingBox())!;
  await page.setViewportSize({ width: 1440, height: Math.ceil(box.y + box.height + 30) });
  await point(page, target);
  await expect(tip(page)).toBeVisible();
  const [opened, mark] = [(await tip(page).boundingBox())!, (await target.boundingBox())!];
  expect(opened.y + opened.height).toBeLessThanOrEqual(mark.y);
  expect(opened.y).toBeGreaterThanOrEqual(0);
});

test("a tip taller than the window is cut inside it and says so; one that fits is whole and unmarked", async ({ page, isMobile }) => {
  test.skip(isMobile, HOVERS);
  const long = "Read the last two papers from the controls group and write down what to ask about each of them. ".repeat(4);
  const steps = Array.from({ length: 6 }, (_, at) => stepFixture({ id: 100 + at, text: `${at + 1}. ${long}` }));
  await openBoard(page, { cards: CARDS.map((card) => (card === crowded ? applicationCardFixture({ ...crowded, steps }) : card)) });
  await page.setViewportSize({ width: 1440, height: 420 });
  const read = () => tip(page).evaluate((el) => {
    const box = el.getBoundingClientRect();
    return {
      inside: box.top >= 0 && box.bottom <= window.innerHeight,
      more: el.scrollHeight > el.clientHeight,
      marked: el.hasAttribute("data-cut"),
      fade: getComputedStyle(el, "::after").content !== "none",
    };
  });

  await point(page, signal(page, crowded, "step"));
  await expect(tip(page)).toContainText("6. Read the last");
  expect(await read()).toEqual({ inside: true, more: true, marked: true, fade: true });

  await point(page, signal(page, undated, "step"));
  await expect(tip(page)).toContainText(LATE);
  expect(await read()).toEqual({ inside: true, more: false, marked: false, fade: false });
});

test("a press on a signal opens the role, and a drag from one moves the card", async ({ page, isMobile }) => {
  test.skip(isMobile, HOVERS);
  const { moves } = await openBoard(page);
  await point(page, signal(page, undated, "step"));
  await page.mouse.down();
  const lane = (await page.getByRole("region", { name: msg("taxonomy-stage-applied") }).boundingBox())!;
  await page.mouse.move(lane.x + lane.width / 2, lane.y + 160, { steps: 12 });
  await page.mouse.up();
  await expect.poll(() => moves).toEqual([{ jobId: undated.job_id, stage: "applied" }]);
  await expect(page, "a drag opens nothing").toHaveURL(/\/pipeline\/board$/);

  // Every kind of signal lies under the card's link, so none swallows a press.
  for (const one of [signal(page, crowded, "round"), signal(page, crowded, "step"), signal(page, crowded, "notice"), signal(page, quiet, "quiet"), signal(page, stalled, "stalled"), signal(page, ended, "notice")]) {
    const place = await point(page, one);
    expect(await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.closest("a")?.className, place)).toBe("app-tile-open");
  }

  const at = await point(page, signal(page, crowded, "round"));
  await page.mouse.click(at.x, at.y);
  await expect(page).toHaveURL(/\/job\/1\?tab=workspace$/);
  await expect(page.getByRole("heading", { name: crowded.title })).toBeVisible();
});

import type { Locator } from "@playwright/test";
import type { ApplicationCard, InterviewWrite, Job } from "../../src/api";
import { readFileSync } from "node:fs";
import { msg, type MessageKey } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture, jobFixture, jobListFixture, stepFixture } from "../../src/test/fixtures";
import type { ApplicationStep } from "../../src/api";
import { installBoardRoutes, installJobDetailRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test, viewChoices, watchReads, type Page } from "./fixtures";
import { showsThrough } from "./paint";
import { mainRail, openPipelineView, pipelineStar } from "./pipelineRail";

/* The application pipeline in a browser: every move reachable from the
 * keyboard (the path the spec requires; dragging is only ever the fast one),
 * a whole card that opens its role's posting over the view, a drag that
 * moves a card and scrolls the board under it, Interviewing's question,
 * hidden columns a browser remembers, filters kept in the address, the
 * posting's stage keys and the Workspace's next step, Up next and its month,
 * and the List: the backlog of roles still in Considering, its sort and
 * columns. The API is a small store, so a re-read after a write shows the
 * write. */

const cards: ApplicationCard[] = [
  applicationCardFixture({ job_id: 101, title: "Staff Product Manager, API", company: "openai" }),
  applicationCardFixture({
    job_id: 202, pursuit_id: 20, stage: "applied", title: "Principal Engineering Manager", company: "stripe",
  }),
  applicationCardFixture({
    job_id: 303, pursuit_id: 30, stage: "rejected", ended_at_stage: "interviewing", title: "Head of Platform",
    company: "apple",
  }),
];

/** When a closed posting in these tests closed: nine days before the clock
 *  the tests that read it fix. */
const CLOSED_AT = new Date(2026, 9, 26, 10, 0).toISOString();

/** Soonest first, steps with no day last in the order added: the server's order. */
const soonestFirst = (steps: ApplicationStep[]) => [...steps].sort((a, b) =>
  (a.due == null ? 1 : 0) - (b.due == null ? 1 : 0) || (a.due ?? "").localeCompare(b.due ?? "") || a.id - b.id);

async function installPipeline(page: Page, start: ApplicationCard[] = cards) {
  // A card given only a next step holds it as its one step, as the server's
  // mirror keeps them.
  let stored = start.map((card) => card.next_action && card.steps.length === 0
    ? applicationCardFixture({ ...card, steps: undefined })
    : { ...card });
  const stageWrites: Array<{ jobId: number; stage: string }> = [];
  /** The board before each stage move, by the move's id: what its Undo puts back. */
  const beforeMove: ApplicationCard[][] = [];
  const undone: Array<{ jobId: number; moveId: number }> = [];
  const pursuitWrites: Array<Record<string, unknown>> = [];
  const stepWrites: Array<Record<string, unknown>> = [];
  let nextStepId = 900;
  /** Changes one role's open steps and keeps its next step the soonest of them. */
  const setSteps = (jobId: number, change: (steps: ApplicationStep[]) => ApplicationStep[]) => {
    stored = stored.map((card) => {
      if (card.job_id !== jobId) return card;
      const steps = soonestFirst(change(card.steps));
      return { ...card, steps, next_action: steps[0]?.text ?? null, next_action_due: steps[0]?.due ?? null };
    });
  };
  const ticked = new Map<number, ApplicationStep>();
  /** The role each ticked step belongs to, so a role's read lists its done ones. */
  const tickedOn = new Map<number, number>();
  const interviews: InterviewWrite[] = [];
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: stored } }));
  await mockGet(page, "/api/applications/*", (route, request) => {
    const jobId = Number(new URL(request.url()).pathname.split("/")[3]);
    const card = stored.find((one) => one.job_id === jobId);
    return card
      ? route.fulfill({ json: applicationDetailFixture({
        application: card,
        done_steps: [...ticked].filter(([id]) => tickedOn.get(id) === jobId).map(([, step]) => step),
      }) })
      : route.fulfill({ status: 404, json: { detail: { code: "application-not-found" } } });
  });
  await mockGet(page, "/api/applications/*/activity", (route) => route.fulfill({ json: { items: [] } }));
  // An application at Offer reads its offer in the Workspace: none recorded here.
  await mockGet(page, "/api/offers", (route) => route.fulfill({ json: { offers: [] } }));
  // A role's posting, as the server reads it: its star and its pursuit are
  // the stored card's.
  await mockGet(page, /\/api\/jobs\/\d+$/, (route, request) => {
    const jobId = Number(new URL(request.url()).pathname.split("/")[3]);
    const card = stored.find((one) => one.job_id === jobId);
    if (!card) return route.fallback();
    return route.fulfill({ json: jobDetailFixture({
      id: jobId, company: card.company, title: card.title, is_favorite: card.starred,
      // The posting's own state, which the card mirrors.
      status: card.posting_status,
      closed_at: card.posting_status === "closed" ? CLOSED_AT : null,
      company_unfollowed: card.company_unfollowed,
      moved: card.moved_to != null,
      pursuit: card.pursuit_id == null ? null : {
        id: card.pursuit_id, job_id: jobId, stage: card.stage, priority: card.priority, notes: null,
        next_action: card.next_action, next_action_due: card.next_action_due,
        created_at: "2026-10-20T09:00:00Z", updated_at: "2026-11-04T12:00:00Z",
      },
    }) });
  });
  // The month's read: each card's next round and dated step in the span.
  await mockGet(page, "/api/applications/calendar**", (route, request) => {
    const url = new URL(request.url());
    const [start, end] = ["start", "end"].map((key) => new Date(url.searchParams.get(key)!).getTime());
    const inSpan = (at: string) => new Date(at).getTime() >= start && new Date(at).getTime() < end;
    const items = stored.flatMap((card) => [
      ...(card.next_interview?.scheduled_at && inSpan(card.next_interview.scheduled_at) ? [{
        kind: "interview", job_id: card.job_id, at: card.next_interview.scheduled_at,
        interview_id: card.next_interview.id, label: card.next_interview.label, all_day: card.next_interview.all_day,
        format: card.next_interview.format, outcome: null,
      }] : []),
      ...card.steps.filter((step) => step.due && inSpan(step.due)).map((step) => ({
        kind: "step", job_id: card.job_id, at: step.due, step: step.text, step_id: step.id,
      })),
    ]);
    return route.fulfill({ json: { items } });
  });
  await mockApi(page, "PUT", "/api/jobs/*/pursuit", async (route, request) => {
    const jobId = Number(new URL(request.url()).pathname.split("/")[3]);
    const update = request.postDataJSON() as Partial<ApplicationCard>;
    pursuitWrites.push(update);
    const stage = update.stage;
    if (stage) stageWrites.push({ jobId, stage });
    if (stage) beforeMove.push(stored);
    const { interview, ...fields } = update as typeof update & { interview?: InterviewWrite };
    if (interview) interviews.push(interview);
    stored = stored.map((card) => (card.job_id === jobId ? { ...card, ...fields } : card));
    const card = stored.find((one) => one.job_id === jobId)!;
    await route.fulfill({ json: { pursuit: {
      id: jobId, stage: card.stage, priority: card.priority, notes: null, next_action: card.next_action,
      next_action_due: card.next_action_due, updated_at: "2026-11-04T12:00:00Z",
    }, move_id: stage ? beforeMove.length - 1 : null } });
  });
  await mockApi(page, "POST", "/api/jobs/*/pursuit/moves/*/undo", async (route, request) => {
    const [jobId, moveId] = new URL(request.url()).pathname.split("/").filter((part) => /^\d+$/.test(part)).map(Number);
    undone.push({ jobId, moveId });
    stored = beforeMove[moveId];
    await route.fulfill({ json: { pursuit: { id: jobId }, is_favorite: true } });
  });
  await mockApi(page, "POST", "/api/jobs/*/pursuit/interviews", async (route, request) => {
    const interview = request.postDataJSON() as InterviewWrite;
    interviews.push(interview);
    await route.fulfill({ json: { interview: {
      id: 9, outcome: null, notes: null, link: null, format: null, ...interview,
      created_at: "2026-11-04T12:00:00Z", updated_at: "2026-11-04T12:00:00Z",
    } } });
  });
  const jobOf = (url: string) => Number(new URL(url).pathname.split("/")[3]);
  const stepOf = (url: string) => Number(new URL(url).pathname.split("/")[6]);
  // A star, as the server's board answers it: a role at any stage leaves the
  // pipeline with its star and comes back with it.
  const unstarred: number[] = [];
  const offBoard = new Map<number, ApplicationCard>();
  await mockApi(page, ["PUT", "DELETE"], "/api/jobs/*/favorite", async (route, request) => {
    const jobId = jobOf(request.url());
    const on = request.method() === "PUT";
    if (!on) unstarred.push(jobId);
    const card = stored.find((one) => one.job_id === jobId);
    if (!on && card) {
      offBoard.set(jobId, card);
      stored = stored.filter((one) => one.job_id !== jobId);
    } else if (on && offBoard.has(jobId)) {
      // Undo puts it back at the stage it left; saving again, at Considering.
      const restore = new URL(request.url()).searchParams.get("restore") === "true";
      const left = offBoard.get(jobId)!;
      stored = [...stored, { ...left, starred: true, ...(restore ? {} : { stage: "saved" as const, ended_at_stage: null }) }];
      offBoard.delete(jobId);
    } else {
      stored = stored.map((one) => (one.job_id === jobId ? { ...one, starred: on } : one));
    }
    await route.fulfill({ json: { job_id: jobId, is_favorite: on } });
  });
  await mockApi(page, "POST", "/api/jobs/*/pursuit/steps", async (route, request) => {
    const write = request.postDataJSON() as { text: string; due: string | null };
    stepWrites.push({ add: write });
    const step: ApplicationStep = { id: nextStepId++, text: write.text, kind: null, due: write.due, created_at: "2026-11-04T12:00:00Z", done_at: null };
    setSteps(jobOf(request.url()), (steps) => [...steps, step]);
    await route.fulfill({ json: { step } });
  });
  await mockApi(page, ["PATCH", "DELETE"], "/api/jobs/*/pursuit/steps/*", async (route, request) => {
    const [jobId, stepId] = [jobOf(request.url()), stepOf(request.url())];
    if (request.method() === "DELETE") {
      stepWrites.push({ remove: stepId });
      setSteps(jobId, (steps) => steps.filter((one) => one.id !== stepId));
      ticked.delete(stepId);
      tickedOn.delete(stepId);
      return route.fulfill({ json: { id: stepId, deleted: true } });
    }
    const update = request.postDataJSON() as { text?: string; due?: string | null; done?: boolean };
    stepWrites.push({ [stepId]: update });
    const card = stored.find((one) => one.job_id === jobId)!;
    let step = card.steps.find((one) => one.id === stepId) ?? ticked.get(stepId)!;
    step = { ...step, ...("text" in update ? { text: update.text! } : {}), ...("due" in update ? { due: update.due! } : {}) };
    if (update.done === true) {
      ticked.set(stepId, { ...step, done_at: "2026-11-04T12:00:00Z" });
      tickedOn.set(stepId, jobId);
      setSteps(jobId, (steps) => steps.filter((one) => one.id !== stepId));
    } else {
      ticked.delete(stepId);
      tickedOn.delete(stepId);
      setSteps(jobId, (steps) => [...steps.filter((one) => one.id !== stepId), { ...step, done_at: null }]);
    }
    return route.fulfill({ json: { step, documents: { drafts: [], for_review: [], submissions: [] } } });
  });
  return { stageWrites, undone, pursuitWrites, stepWrites, interviews, unstarred };
}

const column = (page: Page, name: string) => page.getByRole("region", { name });
const menuButton = (page: Page, title: string) =>
  page.getByRole("button", { name: msg("applications-card-actions", { title }) });
const menu = (page: Page, title: string) =>
  page.getByRole("dialog", { name: msg("applications-menu-label", { title }) });

/** Let `count` frames paint: a watch over time counted in frames, which a
 *  loaded machine slows along with the page, rather than in milliseconds. */
async function frames(page: Page, count: number) {
  await page.evaluate((left) => new Promise<void>((resolve) => {
    const tick = (n: number) => (n === 0 ? resolve() : requestAnimationFrame(() => tick(n - 1)));
    tick(left);
  }), count);
}

test.beforeEach(async ({ page }) => {
  // Every board column on show, as a person sets it from Columns: these
  // contracts are about the columns' content. A test with its own choice
  // routes its own, which outranks this one.
  await viewChoices(page, { "pipeline.board-hidden": [] });
  await installBoardRoutes(page);
  await installJobDetailRoutes(page);
});

test("the rail place opens on the List, titled by its rail label, and the old Saved address opens it too", async ({ page, isMobile }) => {
  await installPipeline(page);
  await page.goto("/pipeline");
  await expect(page).toHaveURL(/\/pipeline\/list$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(msg("shell-nav-pipeline"));
  await expect(page.getByRole("table").getByRole("link", { name: "Staff Product Manager, API" })).toBeVisible();
  // The Pipeline's star, or on a phone's dock its views in a row.
  const rail = mainRail(page);
  await expect(isMobile ? rail.getByRole("link", { name: msg("shell-tab-pipeline-list"), exact: true }) : pipelineStar(page)).toBeVisible();
  await expect(rail.getByRole("link", { name: "Saved", exact: true })).toHaveCount(0);

  // A role saved and not yet started is in Considering, which the List holds.
  await page.goto("/favorites");
  await expect(page).toHaveURL(/\/pipeline\/list$/);
  await expect(page.getByRole("tab", { name: msg("shell-tab-pipeline-list") })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("table").getByRole("link", { name: "Staff Product Manager, API" })).toBeVisible();
});

test("a card moves from its menu with the keyboard alone, and Undo moves it back", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the toast's Undo never settles under a tap");
  const { stageWrites, undone } = await installPipeline(page);
  await page.goto("/pipeline/board");

  await menuButton(page, "Staff Product Manager, API").focus();
  await page.keyboard.press("Enter");
  const options = menu(page, "Staff Product Manager, API");
  await expect(options).toBeVisible();
  await options.getByRole("button", { name: "Researching" }).focus();
  await page.keyboard.press("Enter");

  await expect(column(page, "Researching").getByText("Staff Product Manager, API")).toBeVisible();
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toHaveCount(0);
  await expect.poll(() => stageWrites).toEqual([{ jobId: 101, stage: "researching" }]);
  // The keyboard's place goes with the card, so the next Enter acts on it again.
  await expect(column(page, "Researching").getByRole("button", { name: msg("applications-card-actions", { title: "Staff Product Manager, API" }) }))
    .toBeFocused();

  await page.getByRole("button", { name: msg("applications-move-undo") }).click();
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();
  await expect.poll(() => undone).toEqual([{ jobId: 101, moveId: 0 }]);
  expect(stageWrites, "Undo is no move of its own").toHaveLength(1);
});

/* A card's menu writes on the card itself: C opens a comment by the card and
   N a next step, each saved with the keys, and the keyboard ends on the
   card's menu button it started from. */
test("a card's menu adds a comment and a next step by the card, from the keyboard alone", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  const { stepWrites } = await installPipeline(page);
  const comments: unknown[] = [];
  await mockApi(page, "POST", "/api/jobs/101/pursuit/comments", (route, request) => {
    comments.push(request.postDataJSON());
    return route.fulfill({ json: { comment: {
      id: 7, body: (request.postDataJSON() as { body: string }).body,
      created_at: "2026-11-04T12:00:00Z", updated_at: "2026-11-04T12:00:00Z",
    } } });
  });
  await page.goto("/pipeline/board");
  const title = "Staff Product Manager, API";
  const opener = menuButton(page, title);

  await opener.focus();
  await page.keyboard.press("Enter");
  await expect(menu(page, title).getByRole("button", { name: new RegExp(msg("applications-menu-add-comment")) })).toBeVisible();
  await page.keyboard.press("c");
  const comment = page.getByRole("dialog", { name: msg("applications-composer-comment", { title }) });
  await expect(comment).toBeVisible();
  await expect(menu(page, title)).toHaveCount(0);
  const words = comment.getByLabel(msg("applications-capture-comment"));
  await expect(words).toBeFocused();
  // The composer stands by the card it writes on.
  const [cardBox, composerBox] = [
    await column(page, "Considering").locator(".app-tile").filter({ hasText: title }).boundingBox(),
    await comment.boundingBox(),
  ];
  expect(Math.abs(composerBox!.y - (cardBox!.y + cardBox!.height))).toBeLessThan(40);
  // Enter is a new line in a comment; the keys save it.
  await page.keyboard.type("Four rounds");
  await page.keyboard.press("Enter");
  await page.keyboard.type("x".repeat(300));
  expect(await words.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  expect(comments).toEqual([]);
  await page.keyboard.press("ControlOrMeta+Enter");
  await expect(comment).toBeHidden();
  expect(comments).toEqual([{ body: `Four rounds\n${"x".repeat(300)}` }]);
  await expect(page.getByText(msg("applications-capture-comment-added", { title }))).toBeVisible();
  await expect(opener).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(menu(page, title)).toBeVisible();
  await page.keyboard.press("n");
  const step = page.getByRole("dialog", { name: msg("applications-composer-step", { title }) });
  await expect(step.getByLabel(msg("applications-capture-step"))).toBeFocused();
  await page.keyboard.type("Email the recruiter");
  await page.keyboard.press("Enter");
  await expect(step).toBeHidden();
  await expect.poll(() => stepWrites).toEqual([{ add: { text: "Email the recruiter", due: null } }]);
  await expect(column(page, "Considering").getByText("Email the recruiter")).toBeVisible();
  await expect(opener).toBeFocused();
});

/* A composer may stand over the cards around it, so it opens at its own
   card's left edge and names the role it writes on: true for a card at the
   top of a column, and for one at its foot, where it opens above the card. */
test("a card's composer opens at its own card's edge and names that card's role, at the top of a column and at its foot", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 720 });
  const column4 = ["Staff Product Manager, API", "Group Product Manager, Agent Platform", "Principal Designer", "Lead Product Manager, Growth"]
    .map((title, i) => applicationCardFixture({ job_id: 101 + i * 100, title, company: "openai", next_action: `Step ${i + 1}` }));
  await installPipeline(page, column4);
  await page.goto("/pipeline/board");
  const considering = column(page, "Considering");
  await expect(considering.locator(".app-tile")).toHaveCount(4);

  for (const title of [column4[0].title, column4[3].title]) {
    const card = considering.locator(".app-tile").filter({ hasText: title });
    await card.scrollIntoViewIfNeeded();
    await menuButton(page, title).focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("n");
    const composer = page.getByRole("dialog", { name: msg("applications-composer-step", { title }) });
    await expect(composer).toBeVisible();
    await expect(composer).toContainText(title);
    for (const other of column4.filter((one) => one.title !== title)) await expect(composer).not.toContainText(other.title);
    const [cardBox, composerBox] = [await card.boundingBox(), await composer.boundingBox()];
    expect(Math.abs(composerBox!.x - cardBox!.x)).toBeLessThanOrEqual(1);
    // It stands just below its card, or just above it where there is no room below.
    const below = Math.abs(composerBox!.y - (cardBox!.y + cardBox!.height));
    const above = Math.abs(composerBox!.y + composerBox!.height - cardBox!.y);
    expect(Math.min(below, above)).toBeLessThan(40);
    await page.keyboard.press("Escape");
    await expect(composer).toBeHidden();
  }
});

const posting = (page: Page) => page.locator(".cover.job-detail");

test("a click anywhere on a card opens its posting over the board, and Back names the Board and returns to it", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the posting's Back never takes a tap");
  await installPipeline(page);
  await page.goto("/pipeline/board");

  const card = page.locator('.app-tile[data-job-id="101"]');
  await expect(card).toBeVisible();
  await menuButton(page, "Staff Product Manager, API").click();
  await expect(menu(page, "Staff Product Manager, API")).toBeVisible();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
  await page.keyboard.press("Escape");

  const box = (await card.boundingBox())!;
  await page.mouse.click(box.x + 12, box.y + box.height - 8);
  // A role in Considering opens on its posting.
  await expect(page).toHaveURL(/\/company\/openai\/job\/101\?tab=posting$/);
  const cover = posting(page);
  await expect(cover.getByRole("heading", { level: 1 })).toHaveText("Staff Product Manager, API");
  await expect(cover.getByRole("tab", { name: msg("role-job-detail-tab-posting") })).toHaveAttribute("aria-selected", "true");
  // A role opened from a list has no way to step to the next one.
  await expect(cover.getByRole("group", { name: /place in the list/i })).toHaveCount(0);
  await expect(cover.locator(".jd-pager")).toHaveCount(0);
  const back = cover.getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-board") }) });
  await expect(back).toHaveText(msg("shell-tab-pipeline-board"));
  await back.click();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
  await expect(posting(page)).toHaveCount(0);
  await expect(page.locator('.app-tile[data-job-id="101"]')).toBeVisible();
});

/* A role opened from a Pipeline view stands beside the rail, not over it: the
   rail stays live and says where the person is, the posting has no pager, and
   the rail's own entry for the view goes back to it, landing on the card that
   was open. */
test("a role opened from the board leaves the rail live and marked, and the rail's Board returns to its card", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the rail lies along the bottom and the role covers the window");
  // Considering and the endings hidden, so the board holds the two cards that move.
  await viewChoices(page, { "pipeline.board-hidden": ["saved", "decided", "closed"], "sidebar.companies": true });
  await installPipeline(page, [...cards, applicationCardFixture({
    job_id: 404, pursuit_id: 40, stage: "applied", title: "Director of Product", company: "netflix",
  })]);
  await page.goto("/pipeline/board");
  // The expanded rail names the views under the star; the collapsed one has the star alone.
  await mainRail(page).getByRole("button", { name: msg("shell-rail-expand-aria") }).click();
  const tiles = page.locator(".app-tile[data-job-id]");
  await expect(tiles).toHaveCount(2);
  const [firstId] = await tiles.evaluateAll((all) => all.map((tile) => tile.getAttribute("data-job-id")!));
  // The card moves while the rail widens; a click on the card itself waits
  // for it to settle, where one at measured coordinates can land beside it.
  const firstTile = (await tiles.first().boundingBox())!;
  await tiles.first().click({ position: { x: 12, y: firstTile.height - 8 } });
  // An Applied role opens on its Workspace.
  await expect(page).toHaveURL(new RegExp(`/job/${firstId}\\?tab=workspace$`));
  const cover = posting(page);

  const rail = mainRail(page);
  // The cover follows the rail's edge a frame after the rail settles, so the
  // two are read together until they meet.
  const apart = async () => {
    const [railAt, coverAt] = await Promise.all([rail.boundingBox(), page.locator(".ui-overlay-full.cover-beside").boundingBox()]);
    return coverAt!.x - (railAt!.x + railAt!.width);
  };
  await expect.poll(apart, { message: "the role starts where the rail ends" }).toBeCloseTo(0, 0);
  const railBox = (await rail.boundingBox())!;
  // The rail is on top where it stands: a point in it hits the rail, not the cover.
  const hit = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest("nav"), [railBox.x + railBox.width / 2, railBox.y + railBox.height / 2]);
  expect(hit, "the rail is not covered").toBe(true);
  await expect(page.locator("[aria-modal]"), "no modal dialog").toHaveCount(0);
  const board = rail.getByRole("link", { name: msg("shell-tab-pipeline-board"), exact: true });
  await expect(board).toHaveAttribute("aria-current", "true");
  // The role's address sits under its company; Companies is not the place.
  await expect(rail.getByRole("link", { name: msg("shell-nav-companies"), exact: true })).not.toHaveAttribute("aria-current");

  // The tab being read is in the address; no pager offers another role.
  await cover.getByRole("tab", { name: msg("role-job-detail-tab-posting") }).click();
  await expect(page).toHaveURL(new RegExp(`/job/${firstId}\\?tab=posting$`));
  await expect(cover.getByRole("group", { name: /place in the list/i })).toHaveCount(0);
  await page.keyboard.press("j");
  await expect(page, "J does not step to the next card's role").toHaveURL(new RegExp(`/job/${firstId}\\?tab=posting$`));

  await watchReturn(page, `.app-tile[data-job-id="${firstId}"]`);
  await board.click();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
  await expect(posting(page)).toHaveCount(0);
  const returned = page.locator(`.app-tile[data-job-id="${firstId}"] a[href]`);
  await expect(returned, "focus lands on the card that was open").toBeFocused();
  await expect(returned).toHaveAttribute("data-returned", "");
  await returnShort(page);
});

/** From now, frame by frame: the opacity of the mark's layer on `selector`
 *  (on its first cell, for a table row) while its link wears data-returned,
 *  and when the attribute came and went. */
async function watchReturn(page: Page, selector: string) {
  await page.evaluate((selector) => {
    const seen = { opacities: [] as number[], marked: null as number | null, gone: null as number | null, on: true };
    (window as unknown as { returnSeen: typeof seen }).returnSeen = seen;
    const tick = () => {
      const host = document.querySelector(selector);
      const marked = host?.querySelector("a[data-returned]") != null;
      if (marked) {
        seen.marked ??= performance.now();
        const layer = host instanceof HTMLTableRowElement ? host.cells[0] : host!;
        seen.opacities.push(Number(getComputedStyle(layer, "::after").opacity));
      } else if (seen.marked != null) {
        seen.gone ??= performance.now();
      }
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, selector);
}

/** The returned mark holds, then fades rather than cuts, and is gone a
 *  little over a second after the return. */
async function returnShort(page: Page) {
  const done = () => page.evaluate(() => (window as unknown as { returnSeen: { gone: number | null } }).returnSeen.gone != null);
  await expect.poll(done, { timeout: 3_000, intervals: [50], message: "the mark goes on its own" }).toBe(true);
  const seen = await page.evaluate(() => {
    const seen = (window as unknown as { returnSeen: { opacities: number[]; marked: number; gone: number; on: boolean } }).returnSeen;
    seen.on = false;
    return seen;
  });
  expect(seen.gone - seen.marked, "the mark is gone within about a second and a quarter").toBeLessThan(1_500);
  expect(seen.opacities[0], "it starts whole").toBe(1);
  expect(seen.opacities.some((opacity) => opacity > 0 && opacity < 1), "it fades, not cut").toBe(true);
}

/* A Workspace block moves by dragging its grip, and a hidden block stays
   hidden on the next visit until the plus brings it back. Both are saved
   with the person's settings, so clearing the browser's storage keeps them. */
test("a Workspace block drags by its grip to a new place, and a hidden block stays hidden over a reload with the browser's storage cleared", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: a finger moves a block from its grip's menu, covered by the unit tests");
  // Tall enough that the drop point, low in the last block, is in the window.
  await page.setViewportSize({ width: 1440, height: 1000 });
  await installPipeline(page);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  const names = () => cover.locator("[data-section] .app-ws-label").allTextContents();
  const NEXT = msg("applications-ws-next");
  const NOTES = msg("applications-notes-title");
  const ACTIVITY = msg("applications-feed-title");
  // Two columns in this window: the writing (notes, activity) in the main
  // one, the short list (next steps) beside it, which the page draws second.
  await expect.poll(names).toEqual([NOTES, ACTIVITY, NEXT]);
  const activity = cover.getByRole("region", { name: ACTIVITY });
  const activityBox = (await activity.boundingBox())!;
  const beside = (await cover.getByRole("region", { name: NEXT }).boundingBox())!;
  expect(beside.x, "next steps stand beside the writing").toBeGreaterThan(activityBox.x + activityBox.width);
  expect(Math.abs(beside.y - (await cover.getByRole("region", { name: NOTES }).boundingBox())!.y), "level with the first block").toBeLessThan(2);

  // A block carried toward the other column stays in its own.
  await cover.getByRole("button", { name: msg("applications-ws-move", { section: NEXT }) })
    .dragTo(activity, { targetPosition: { x: 40, y: activityBox.height - 12 } });
  await expect.poll(names).toEqual([NOTES, ACTIVITY, NEXT]);

  // Within its column it lands where it is dropped.
  await cover.getByRole("button", { name: msg("applications-ws-move", { section: NOTES }) })
    .dragTo(activity, { targetPosition: { x: 40, y: activityBox.height - 12 } });
  await expect.poll(names).toEqual([ACTIVITY, NOTES, NEXT]);

  // One order is saved for both columns.
  const saved = page.waitForRequest((request) => request.method() === "PUT" && request.url().endsWith("/api/settings/view-choices/workspace.applied")
    && JSON.stringify(request.postDataJSON()) === JSON.stringify({ value: { hidden: ["notes"], order: ["next", "activity", "notes"] } }));
  await cover.getByRole("button", { name: msg("applications-ws-hide", { section: NOTES }) }).click();
  await expect.poll(names).toEqual([ACTIVITY, NEXT]);
  await saved;
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await expect.poll(names).toEqual([ACTIVITY, NEXT]);

  await cover.getByRole("button", { name: msg("applications-ws-hide", { section: ACTIVITY }) }).click();
  await expect.poll(names).toEqual([NEXT]);

  // Each block offered back is its own row: room around its two lines, a
  // hairline between rows, and a pointer fills the row without boxing it in.
  await cover.getByRole("button", { name: msg("applications-ws-add") }).click();
  const offered = page.getByRole("dialog", { name: msg("applications-ws-add") }).getByRole("button");
  await expect(offered).toHaveCount(2);
  const [upper, lower] = [offered.nth(0), offered.nth(1)];
  const look = (row: Locator) => row.evaluate((el) => {
    const style = getComputedStyle(el);
    return { top: parseFloat(style.paddingTop), edge: style.borderTopColor, fill: style.backgroundColor };
  });
  expect((await look(upper)).top, "room above the name").toBeGreaterThanOrEqual(8);
  const gap = (await lower.boundingBox())!.y - ((await upper.boundingBox())!.y + (await upper.boundingBox())!.height);
  const rule = await lower.evaluate((el) => {
    const line = getComputedStyle(el, "::before");
    return { height: line.height, top: parseFloat(line.top), border: parseFloat(getComputedStyle(el).borderTopWidth) };
  });
  expect(rule.height, "a hairline parts the rows").toBe("1px");
  // The hairline sits in the gap between the rows, clear of both.
  const below = gap + rule.top + rule.border;
  expect(below).toBeGreaterThan(0);
  expect(below + 1).toBeLessThan(gap);
  await lower.hover();
  // The fill fades in, so it is read once the fade has begun.
  await expect.poll(async () => (await look(lower)).fill, { message: "the row fills" }).not.toBe("rgba(0, 0, 0, 0)");
  expect((await look(lower)).edge, "no edge drawn inside the menu").toBe("rgba(0, 0, 0, 0)");

  await offered.filter({ hasText: NOTES }).click();
  await expect.poll(names).toEqual([NOTES, NEXT]);

  // A window too narrow for two columns shows the same blocks as one list, in the saved order.
  await page.setViewportSize({ width: 1000, height: 1000 });
  await expect.poll(names).toEqual([NEXT, NOTES]);
  const [first, second] = [cover.getByRole("region", { name: NEXT }), cover.getByRole("region", { name: NOTES })];
  expect((await second.boundingBox())!.y, "one under the other").toBeGreaterThan((await first.boundingBox())!.y + (await first.boundingBox())!.height - 1);
});

const LONG_STEP = `Ask Mo for an introduction before the panel, then ${"cvb".repeat(40)} and who else joins the system design round, and what they ask`;

test("a long next step leaves its card as tall as a short one's, and its tip holds every word inside the window", async ({ page, isMobile }) => {
  // No due day, so the two cards differ in the step alone.
  await installPipeline(page, [
    applicationCardFixture({ job_id: 101, stage: "researching", title: "Staff Product Manager", company: "openai", next_action: LONG_STEP, next_action_due: null }),
    applicationCardFixture({ job_id: 202, pursuit_id: 20, stage: "researching", title: "Staff Product Manager", company: "stripe", next_action: "Email the recruiter", next_action_due: null }),
  ]);
  await page.goto("/pipeline/board");
  const long = page.locator('.app-tile[data-job-id="101"]');
  const short = page.locator('.app-tile[data-job-id="202"]');
  const ring = (await long.locator('[data-signal="step"]').boundingBox())!;
  expect((await long.boundingBox())!.height).toBeCloseTo((await short.boundingBox())!.height, 0);
  // A screen reader hears the whole step, which the card does not draw.
  await expect(long.getByText(msg("applications-upnext-step", { step: LONG_STEP }))).toHaveCount(1);

  // The tip answers a pointer that hovers, which a phone has not.
  if (isMobile) return;
  await page.mouse.move(ring.x + ring.width / 2, ring.y + ring.height / 2);
  const tip = page.locator(".ui-tip");
  await expect(tip).toContainText(LONG_STEP);
  const fits = await tip.evaluate((el) => {
    const box = el.getBoundingClientRect();
    const words = document.createRange();
    words.selectNodeContents(el);
    const text = words.getBoundingClientRect();
    return box.left >= 0 && box.right <= window.innerWidth && text.right <= box.right && text.bottom <= box.bottom;
  });
  expect(fits, "an unspaced run breaks inside the tip").toBe(true);
});

/** Press a card in the middle and carry it to (x, y) in small steps, as a hand does. */
async function pressAndCarry(page: Page, jobId: number, x: number, y: number) {
  const from = (await page.locator(`.app-tile[data-job-id="${jobId}"]`).boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(x, y, { steps: 12 });
}
const middleOf = async (page: Page, name: string) => {
  const box = (await column(page, name).boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + 160 };
};

test("a card drags to another column, and the drop neither opens it nor selects any text", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  const { stageWrites } = await installPipeline(page);
  await page.goto("/pipeline/board");
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();

  const to = await middleOf(page, "Researching");
  await pressAndCarry(page, 101, to.x, to.y);
  await expect(column(page, "Researching")).toHaveAttribute("data-drop-target", "");
  expect(await page.evaluate(() => window.getSelection()?.toString() ?? "")).toBe("");
  // The mark's layer, frame by frame while the card wears it.
  await page.evaluate(() => {
    const seen = { opacities: [] as number[], on: true };
    (window as unknown as { markSeen: typeof seen }).markSeen = seen;
    const tick = () => {
      const tile = document.querySelector('.app-tile[data-job-id="101"][data-landed]');
      if (tile) seen.opacities.push(Number(getComputedStyle(tile, "::after").opacity));
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  });
  const dropped = await page.evaluate(() => performance.now());
  await page.mouse.up();

  await expect(column(page, "Researching").getByText("Staff Product Manager, API")).toBeVisible();
  // Where its new column puts it, the card wears the action colour as its own
  // edge for a moment, and no other card does: a layer lying over the card's
  // border, never a ring at an offset outside it, which reads as a second edge.
  const marks = () => page.locator(".app-tile").evaluateAll((tiles) => {
    const probe = document.createElement("span");
    probe.style.color = "var(--app-action)";
    document.body.append(probe);
    const action = getComputedStyle(probe).color;
    probe.remove();
    return tiles.flatMap((tile) => {
      const card = getComputedStyle(tile);
      const layer = getComputedStyle(tile, "::after");
      const shown = layer.content !== "none" && layer.borderTopColor === action && Number(layer.opacity) > 0;
      if (!shown && card.outlineStyle === "none") return [];
      return [{
        id: Number((tile as HTMLElement).dataset.jobId),
        outline: card.outlineStyle,
        edge: shown && layer.top === `-${card.borderTopWidth}` && layer.left === `-${card.borderLeftWidth}`,
        at: performance.now(),
      }];
    });
  });
  const marked = await marks();
  expect(marked.map(({ id, outline, edge }) => ({ id, outline, edge })), "the moved card alone, one edge on its own border")
    .toEqual([{ id: 101, outline: "none", edge: true }]);
  await expect.poll(() => stageWrites).toEqual([{ jobId: 101, stage: "researching" }]);
  await expect(page.getByRole("button", { name: msg("applications-move-undo") })).toBeVisible();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
  // It holds through the travel and a moment after, then fades: gone well
  // inside a second and a half of the drop.
  // Gone, and taken off: under reduced motion nothing fades, so the attribute
  // alone ends the mark.
  const left = async () => (await marks()).length + await page.locator(".app-tile[data-landed]").count();
  await expect.poll(left, { timeout: 3_000, intervals: [50], message: "and it goes after its fade" }).toBe(0);
  const gone = await page.evaluate(() => performance.now());
  expect(gone - dropped, "the mark is short once the card is seen travelling").toBeLessThan(1_500);
  const opacities = await page.evaluate(() => {
    const seen = (window as unknown as { markSeen: { opacities: number[]; on: boolean } }).markSeen;
    seen.on = false;
    return seen.opacities;
  });
  expect(opacities.some((opacity) => opacity > 0 && opacity < 1), "it fades, not cut").toBe(true);
  // A move made by pointer hands focus nowhere: no control on the board wears
  // the keyboard's ring for it. The keyboard's move keeps its place, above.
  expect(await page.evaluate(() => document.activeElement === document.body), "focus stays where the drag left it").toBe(true);
  expect(await page.locator(".app-board :focus-visible").count(), "no ring on the moved card's menu").toBe(0);
});

test("a card taken in hand takes the focus an earlier act left on the board, so a key pressed after the drop lights no ring", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  const { stageWrites } = await installPipeline(page);
  await page.goto("/pipeline/board");
  const back = () => posting(page).getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-board") }) }).click();
  const rings = () => page.locator(".app-board :focus-visible").count();

  // Back from a role leaves the focus on its card. That card is carried away,
  // then another one is, and each time Escape follows the drop.
  for (const [moved, to] of [[202, msg("taxonomy-stage-researching")], [101, msg("taxonomy-stage-researching")]] as [number, string][]) {
    // The person waits for the last move to land before the next act.
    await expect.poll(() => page.evaluate(() => document.querySelector(".app-board:not([aria-hidden])")?.getAnimations({ subtree: true }).length ?? -1)).toBe(0);
    await page.locator('.app-tile[data-job-id="202"] a[href]').click();
    await expect(posting(page)).toBeVisible();
    await back();
    await expect(page.locator('.app-tile[data-job-id="202"] a[href]'), "the return focuses the card").toBeFocused();
    await expect(page.locator(`.app-tile[data-job-id="${moved}"]`), `card ${moved} is in view to be taken`).toBeInViewport({ ratio: 1 });
    const at = await middleOf(page, to);
    await pressAndCarry(page, moved, at.x, at.y);
    await page.mouse.up();
    await expect.poll(() => stageWrites.length).toBeGreaterThan(0);
    stageWrites.length = 0;
    await page.keyboard.press("Escape");
    await expect(page, "Escape on the board goes nowhere").toHaveURL(/\/pipeline\/board$/);
    expect(await page.evaluate(() => document.activeElement === document.body), `card ${moved}: nothing holds the focus`).toBe(true);
    expect(await rings(), `card ${moved}: no ring on a card or its menu`).toBe(0);
  }
});

test("a drag held at the board's edge scrolls it, and a drop on Interviewing asks for the date first", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  const { stageWrites } = await installPipeline(page);
  await page.goto("/pipeline/board");
  const scroller = page.locator(".app-board-scroll");
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();
  expect(await scroller.evaluate((element) => element.scrollLeft)).toBe(0);

  const board = (await scroller.boundingBox())!;
  const end = await scroller.evaluate((element) => element.scrollWidth - element.clientWidth);
  await pressAndCarry(page, 101, board.x + board.width - 6, board.y + 160);
  await expect.poll(() => scroller.evaluate((element) => element.scrollLeft)).toBeGreaterThan(200);
  // It stops at the board's own end. The carried card is drawn inside the
  // board and widens it as it goes, so a scroll measured by the board's width
  // would chase the card for as long as the drag is held.
  await expect.poll(() => scroller.evaluate((element) => element.scrollLeft)).toBeGreaterThanOrEqual(end - 1);
  await frames(page, 24);
  expect(await scroller.evaluate((element) => element.scrollLeft)).toBeLessThanOrEqual(end + 1);

  const to = await middleOf(page, "Interviewing");
  await page.mouse.move(to.x, to.y, { steps: 6 });
  await expect(column(page, "Interviewing")).toHaveAttribute("data-drop-target", "");
  await page.mouse.up();

  const dialog = page.getByRole("dialog", { name: msg("applications-interview-title") });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: msg("applications-interview-cancel") }).click();
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();
  expect(stageWrites).toEqual([]);
  // A move called off lands nowhere, so no card wears the ring.
  await expect(page.locator(".app-tile[data-landed]")).toHaveCount(0);
});

/* Beside the open rail in a small window the posting's side column is narrower
   than a message can be read in. The message keeps its least width there, still
   ends where Apply ends, and follows it as the rail folds, which moves the page
   with no change of the window. */
test("beside the rail in a small window a message stays readable and follows Apply as the rail folds", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the rail lies along the bottom and a message spans the screen");
  await installPipeline(page);
  await page.setViewportSize({ width: 900, height: 900 });
  await page.goto("/pipeline/board");
  const rail = mainRail(page);
  await rail.getByRole("button", { name: msg("shell-rail-expand-aria") }).click();
  await page.locator('.app-tile[data-job-id="101"]').getByText("Staff Product Manager, API").click();
  const apply = posting(page).locator(".jd-apply");
  await expect(apply).toBeVisible();
  await page.keyboard.press("m");
  await expect(page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Staff Product Manager, API" }) })).toBeVisible();
  await page.keyboard.press("2");
  const said = page.getByRole("status").filter({ hasText: msg("applications-moved", { title: "Staff Product Manager, API", stage: "Researching" }) });
  await expect(said).toBeVisible();

  const drawn = async () => {
    const [message, end] = await Promise.all([said.boundingBox(), apply.boundingBox()]);
    return { pastApply: Math.round(message!.x + message!.width - end!.x - end!.width), width: Math.round(message!.width) };
  };
  const column = async () => (await posting(page).locator(".jd-aside").boundingBox())!.width;
  expect(await column(), "the column is too narrow to hold a message").toBeLessThan(320);
  await expect.poll(drawn).toEqual({ pastApply: 0, width: 320 });

  const open = await column();
  await rail.getByRole("button", { name: msg("shell-rail-collapse-aria") }).click();
  await expect.poll(column, "the page widened").toBeGreaterThan(open + 20);
  await expect.poll(async () => (await drawn()).pastApply).toBe(0);
});

test("a role's posting moves its stage from the keyboard: M opens the menu, a number picks the stage", async ({ page }) => {
  const { stageWrites } = await installPipeline(page);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const bar = posting(page).locator(".cover-bar");
  // The saved star carries the stage in its label.
  const stage = (name: string) => bar.getByRole("button", { name: msg("applications-stage-star", { stage: name }), exact: true });
  await expect(stage("Applied")).toBeVisible();

  await page.keyboard.press("m");
  await expect(page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Principal Engineering Manager" }) }))
    .toBeVisible();
  // Networking shows as Researching, so the five moving stages are 1 to 5.
  await page.keyboard.press("5");
  await expect(stage("Offer")).toBeVisible();
  await expect.poll(() => stageWrites).toEqual([{ jobId: 202, stage: "offer" }]);
});

/* Time on the Pipeline is the reader's calendar: just after midnight, a role
   applied to late last evening was applied to yesterday, on its card and on
   its page. The card says so once the application has gone quiet, counting
   the same days, and says how late a step is by them too. */
test("a card counts a late step and a quiet application in calendar days, and a move late yesterday reads as yesterday's just after midnight", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 11, 19, 1, 42));
  const lastEvening = new Date(2026, 11, 18, 20, 44).toISOString();
  const late = applicationCardFixture({
    job_id: 611, pursuit_id: 61, stage: "applied", company: "anthropic", title: "Product Manager, Claude Code",
    stage_since: lastEvening, last_activity_at: lastEvening, last_contact_at: lastEvening,
    steps: [stepFixture({ id: 6111, text: "Follow up with the recruiter if no reply", due: new Date(2026, 11, 16, 9).toISOString() })],
  });
  const calm = applicationCardFixture({
    job_id: 612, pursuit_id: 62, stage: "applied", company: "stripe", title: "Principal Engineering Manager",
    stage_since: lastEvening, last_activity_at: lastEvening, last_contact_at: lastEvening,
  });
  // Late on the 4th is fifteen days back, though under fifteen times 24 hours.
  const longAgo = new Date(2026, 11, 4, 20, 44).toISOString();
  const silent = applicationCardFixture({
    job_id: 613, pursuit_id: 63, stage: "applied", company: "stripe", title: "Head of Platform", stage_since: longAgo, last_activity_at: longAgo, last_contact_at: longAgo,
  });
  await installPipeline(page, [late, calm, silent]);
  await page.goto("/pipeline/board");

  const row = (card: ApplicationCard) => page.locator(`.app-tile[data-job-id="${card.job_id}"] .app-signals`);
  await expect(row(late).locator(".app-signal-words")).toHaveText(msg("applications-card-overdue", { days: 3 }));
  await expect(row(silent)).toContainText(msg("applications-quick-quiet"));
  await expect(row(silent)).toContainText(msg("applications-card-age", { days: 15 }));
  await expect(row(calm), "an application a day old says nothing of its age").toHaveCount(0);

  await page.goto("/company/stripe/job/612?tab=workspace");
  const days = posting(page).locator("dl.jd-pipeline-facts dt", { hasText: new RegExp(`^${msg("applications-fact-days")}$`) })
    .locator("xpath=following-sibling::dd[1]");
  await expect(days).toHaveText(msg("applications-fact-days-value", { days: 1 }));
});

/* Gone quiet is the company's silence and Stalled is the person's: a role is
   in one or the other by its stage, each filter shows the cards that say its
   word, and tidying a silent application does not take it out. */
test("Gone quiet finds the companies that went silent and Stalled the roles left alone, and a new priority hides neither silence", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 11, 19, 10));
  const daysBack = (n: number) => new Date(2026, 11, 19 - n, 9).toISOString();
  const role = (id: number, title: string, overrides: Partial<ApplicationCard>) => applicationCardFixture({
    job_id: id, pursuit_id: id, title, company: "stripe",
    stage_since: daysBack(30), last_activity_at: daysBack(30), last_contact_at: daysBack(30), ...overrides,
  });
  const interview = { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Panel", all_day: false, format: null, link: null };
  await installPipeline(page, [
    role(701, "Silent and tidied", { stage: "applied", last_activity_at: daysBack(0), priority: 5, priority_set: true }),
    role(702, "Silent with a plan", {
      stage: "applied", last_activity_at: daysBack(2), last_contact_at: daysBack(25),
      steps: [stepFixture({ id: 7021, text: "Check the posting", due: new Date(2026, 11, 28, 9).toISOString() })],
    }),
    role(703, "Just met", { stage: "interviewing", awaiting_outcome: { ...interview, scheduled_at: daysBack(1) } }),
    role(704, "Left alone", { stage: "researching", last_activity_at: daysBack(19) }),
    role(705, "Offer waiting", { stage: "offer", last_activity_at: daysBack(3) }),
    role(706, "Offer planned", { stage: "offer", steps: [stepFixture({ id: 7061, text: "Ask for two more days", due: new Date(2026, 11, 20, 9).toISOString() })] }),
  ]);
  await page.goto("/pipeline/board");
  await page.getByRole("button", { name: msg("shared-filters") }).click();
  const menu = page.getByRole("dialog", { name: msg("applications-filter-menu") });
  const pick = (label: string) => menu.getByRole("checkbox", { name: new RegExp(`^${label}`) }).click();
  const shown = () => page.locator(".app-tile").evaluateAll((tiles) =>
    tiles.map((tile) => `${tile.querySelector(".app-tile-title")!.textContent}: ${tile.querySelector(".app-signal-lull")?.childNodes[0].textContent} ${tile.querySelector(".app-signal-age")?.textContent}`));
  const age = (days: number) => msg("applications-card-age", { days });

  await pick(msg("applications-quick-quiet"));
  await expect.poll(async () => (await shown()).sort()).toEqual([
    `Silent and tidied: ${msg("applications-quick-quiet")} ${age(30)}`, `Silent with a plan: ${msg("applications-quick-quiet")} ${age(25)}`,
  ]);
  await pick(msg("applications-quick-quiet"));
  await pick(msg("applications-quick-stalled"));
  await expect.poll(async () => (await shown()).sort()).toEqual([
    `Left alone: ${msg("applications-quick-stalled")} ${age(19)}`, `Offer waiting: ${msg("applications-quick-stalled")} ${age(3)}`,
  ]);
  await expect(page).toHaveURL(/only=stalled/);
});

/* This week says when each move was made, its day and its clock time, so
   moves of one role on one day read in the order they were made, newest
   first. The moment stays on one line however long the role's name. */
test("This week gives each move its day and time, newest first, on one line", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 11, 19, 10, 0));
  const card = applicationCardFixture({
    job_id: 621, pursuit_id: 62, stage: "applied", company: "stripe",
    title: `Principal Engineering Manager, ${"Payments ".repeat(12)}Platform`,
  });
  await installPipeline(page, [card]);
  const role = { job_id: card.job_id, company: card.company, title: card.title };
  const afternoon = new Date(2026, 11, 18, 16, 40).toISOString();
  const morning = new Date(2026, 11, 18, 9, 5).toISOString();
  await mockGet(page, "/api/applications/week**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: {
      start: params.get("start"), end: params.get("end"),
      moved: [
        { ...role, from_stage: "interviewing", to_stage: "applied", at: afternoon, actor: "user" },
        { ...role, from_stage: "applied", to_stage: "interviewing", at: morning, actor: "user" },
      ],
      still: [],
      due: [],
    } });
  });

  await page.goto("/pipeline/week");
  const moved = page.getByRole("region", { name: msg("applications-week-moved") });
  const rows = moved.locator(".app-week-item");
  await expect(rows.locator(".app-week-name")).toHaveText([
    msg("applications-week-move", { from: msg("taxonomy-stage-interviewing"), to: msg("taxonomy-stage-applied") }),
    msg("applications-week-move", { from: msg("taxonomy-stage-applied"), to: msg("taxonomy-stage-interviewing") }),
  ]);
  const whens = rows.locator("time.app-week-when");
  await expect(whens).toHaveText([/Dec 18.*4:40/, /Dec 18.*9:05/]);
  await expect(whens.first()).toHaveAttribute("datetime", afternoon);
  for (const when of await whens.all()) {
    const lines = await when.evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
    });
    expect(lines, "a moment never wraps").toBe(1);
  }
});

/* The one thing a person must not be left to guess: the employer has stopped
   listing the role. It is a fact about the posting, so it stands on the role's
   page wherever the role is in the pipeline, and no move and no click can
   take it away. */
test("a role its company took to a new careers page says so, and opens the new posting", async ({ page }) => {
  const old = applicationCardFixture({
    job_id: 202, pursuit_id: 20, stage: "applied", title: "Principal Engineering Manager",
    company: "stripe", posting_status: "closed", moved_to: { job_id: 303, certain: true },
  });
  const relisted = applicationCardFixture({ job_id: 303, title: "Principal Engineering Manager", company: "stripe" });
  await installPipeline(page, [old, relisted]);

  await page.goto("/pipeline/board");
  const tile = page.locator('.app-tile[data-job-id="202"]');
  await expect(tile.getByText(msg("applications-card-posting-moved")), "a screen reader hears it").toHaveCount(1);
  await expect(tile.locator('[data-signal="notice"] svg.lucide-forward'), "the eye sees it").toBeVisible();
  await expect(tile).not.toContainText(msg("applications-card-posting-closed"));

  await page.goto("/company/stripe/job/202?tab=workspace");
  await expect(posting(page).getByText(msg("applications-posting-moved"))).toBeVisible();
  await posting(page).getByRole("link", { name: msg("applications-open-moved") }).click();
  await expect(page).toHaveURL(/\/job\/303\?tab=posting/);
});

test("a closed posting says so on the role's page, and keeps saying it after the stage moves", async ({ page }) => {
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const closed = applicationCardFixture({
    job_id: 202, pursuit_id: 20, stage: "applied", title: "Principal Engineering Manager",
    company: "stripe", posting_status: "closed",
  });
  const { stageWrites } = await installPipeline(page, [closed]);
  await page.goto("/company/stripe/job/202?tab=workspace");

  const line = posting(page).getByText(msg("applications-posting-closed", { ago: "9 days ago" }));
  await expect(line).toBeVisible();
  await expect(
    posting(page).getByRole("button", { name: msg("applications-crossing-dismiss") }),
    "a closing is not a line to put away",
  ).toHaveCount(0);

  // Offer, a stage that moves with one press: Interviewing asks about a round
  // first, which is a dialog and not the move this test is about.
  const bar = posting(page).locator(".cover-bar");
  await bar.getByRole("button", { name: msg("applications-stage-star", { stage: "Applied" }), exact: true }).click();
  await page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: closed.title }) })
    .getByRole("button", { name: "Offer", exact: true }).click();
  await expect.poll(() => stageWrites).toEqual([{ jobId: 202, stage: "offer" }]);

  await expect(line, "the posting is as closed at the next stage as it was at the last").toBeVisible();
});

/* A closing outweighs a late step, so the posting says it in the same ink. An
   open posting is a fact like the others, and so is one whose role is up on
   its company's new careers page. */
for (const { state, card, danger } of [
  { state: "closed", card: { posting_status: "closed" }, danger: true },
  { state: "open", card: { posting_status: "open" }, danger: false },
  { state: "moved", card: { posting_status: "closed", moved_to: { job_id: 303, certain: true } }, danger: false },
  { state: "maybe moved", card: { posting_status: "closed", moved_to: { job_id: 303, certain: false } }, danger: false },
]) {
  test(`the posting's Status is ${danger ? "in the ink of an overdue step" : "in the ink of the other facts"} when it is ${state}`, async ({ page }) => {
    await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
    await installPipeline(page, [applicationCardFixture({
      job_id: 202, pursuit_id: 20, stage: "applied", company: "stripe", ...card,
      steps: [stepFixture({ text: "Ask the recruiter", due: "2026-11-02T12:00:00Z" })],
      next_action: "Ask the recruiter", next_action_due: "2026-11-02T12:00:00Z",
    })]);
    await page.goto("/company/stripe/job/202?tab=posting");

    const value = (label: string) => posting(page).locator("dt", { hasText: new RegExp(`^${label}$`) }).locator("xpath=following-sibling::dd[1]");
    const ink = (of: ReturnType<typeof value>) => of.evaluate((el) => getComputedStyle(el).color);
    const status = value(msg("role-job-detail-status"));
    await expect(status).toHaveText(card.posting_status === "closed" ? msg("role-job-status-closed") : msg("role-job-status-open"));
    const late = await ink(value(msg("applications-posting-due")));
    const plain = await ink(value(msg("applications-posting-next-step")));
    expect(late, "the two inks this test tells apart").not.toBe(plain);
    await expect.poll(() => ink(status)).toBe(danger ? late : plain);
  });
}

test("an old address of a role's page opens its posting on the tab it named", async ({ page }) => {
  await installPipeline(page);
  await page.goto("/pipeline/202?tab=workspace");
  await expect(page).toHaveURL(/\/company\/stripe\/job\/202\?tab=workspace$/);
  await expect(posting(page).getByRole("tab", { name: msg("role-job-detail-tab-workspace") })).toHaveAttribute("aria-selected", "true");
});

/* A round to come with nothing written offers the outline its notes start
   from: the form opens on the notes with the caret under the first line, and
   what the person writes there is saved with the lines around it. */
test("a coming round's notes start from three lines to write under, and what is written under them is saved", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const card = applicationCardFixture({ job_id: 505, pursuit_id: 50, stage: "interviewing", title: "Group Product Manager", company: "stripe" });
  await installPipeline(page, [card]);
  const round = {
    id: 31, position: 31, calendar_uid: "interview-31@roleband", label: "Panel", scheduled_at: new Date(2026, 10, 10, 15, 0).toISOString(), all_day: false,
    format: "video" as const, link: null, outcome: null, notes: null, prepared: [],
    created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
  };
  await mockGet(page, "/api/applications/505", (route) => route.fulfill({
    json: applicationDetailFixture({ application: card, interviews: [round] }),
  }));
  const updates: Array<Record<string, unknown>> = [];
  await mockApi(page, "PATCH", "/api/jobs/505/pursuit/interviews/31", async (route, request) => {
    const update = request.postDataJSON() as Record<string, unknown>;
    updates.push(update);
    await route.fulfill({ json: { interview: { ...round, ...update } } });
  });

  await page.goto("/company/stripe/job/505?tab=workspace");
  await posting(page).getByRole("button", { name: msg("applications-ws-round-prepare") }).click();
  const form = page.getByRole("dialog", { name: msg("applications-interview-edit-title") });
  const notes = form.getByLabel(msg("applications-interview-notes"));
  await expect(notes).toBeFocused();
  await page.keyboard.type("Priya, head of design");
  await form.getByRole("button", { name: msg("applications-interview-edit-submit") }).click();
  await expect(form).toHaveCount(0);
  expect(updates).toEqual([expect.objectContaining({ notes: [
    msg("applications-interview-prompt-people"), "Priya, head of design",
    msg("applications-interview-prompt-questions"), "",
    msg("applications-interview-prompt-points"),
  ].join("\n") })]);
});

/* The notes are lines, so the first and the last stand clear of the box's
   edge: the box keeps the fields' side inset and takes `--app-space-2` above
   and below. The meeting link beside it is a one-line field and keeps its
   value centred in the control's height, with no block inset of its own. */
test("the interview notes stand clear of the box's top and bottom edge, and the one-line link field keeps its inset", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const card = applicationCardFixture({ job_id: 505, pursuit_id: 50, stage: "interviewing", title: "Group Product Manager", company: "stripe" });
  await installPipeline(page, [card]);
  const round = {
    id: 31, position: 31, calendar_uid: "interview-31@roleband", label: "Panel", scheduled_at: new Date(2026, 10, 10, 15, 0).toISOString(), all_day: false,
    format: "video" as const, link: null, outcome: null, notes: null, prepared: [],
    created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
  };
  await mockGet(page, "/api/applications/505", (route) => route.fulfill({
    json: applicationDetailFixture({ application: card, interviews: [round] }),
  }));

  await page.goto("/company/stripe/job/505?tab=workspace");
  await posting(page).getByRole("button", { name: msg("applications-ws-round-prepare") }).click();
  const form = page.getByRole("dialog", { name: msg("applications-interview-edit-title") });
  const notes = form.getByLabel(msg("applications-interview-notes"));
  await expect(notes).toBeFocused();
  const link = form.getByRole("textbox", { name: msg("applications-interview-link") });
  await expect(link).toBeVisible();

  const inset = (field: Locator) => field.evaluate((el) => {
    const root = getComputedStyle(document.documentElement);
    const own = getComputedStyle(el);
    return {
      top: own.paddingTop, bottom: own.paddingBottom, left: own.paddingLeft, right: own.paddingRight,
      // The computed height, not the bounding box: the interview dialog is zoomed.
      height: parseFloat(own.height),
      space2: root.getPropertyValue("--app-space-2").trim(),
      sidePad: root.getPropertyValue("--app-control-md-pad").trim(),
      controlMd: parseFloat(root.getPropertyValue("--app-control-md")),
    };
  });
  const box = await inset(notes);
  expect(parseFloat(box.space2), "the token resolves to a distance").toBeGreaterThan(0);
  expect(box.top, "room above the first line").toBe(box.space2);
  expect(box.bottom, "room below the last line").toBe(box.space2);
  expect([box.left, box.right], "the side inset is the fields' own").toEqual([box.sidePad, box.sidePad]);

  const line = await inset(link);
  expect([line.top, line.bottom], "a one-line field takes no block inset").toEqual(["0px", "0px"]);
  expect([line.left, line.right], "the link keeps the fields' side inset").toEqual([line.sidePad, line.sidePad]);
  expect(line.height, "the link keeps the control's height").toBeCloseTo(line.controlMd, 1);
});

/* The Interviews block shows what is to come: the next round leads with its
   preparation, a later one is a line. The rounds with an outcome fold under
   one line and open as their history, the newest first, each with its mark,
   its day and time, its name and notes: the moments share one column as
   wide as the widest, and a long unspaced name or link wraps inside the
   side column. */
test("the Interviews block folds the rounds that are over and opens them newest first, each with its day and time, wrapped inside the column", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 11, 18, 12, 0));
  const card = applicationCardFixture({ job_id: 505, pursuit_id: 50, stage: "interviewing", title: "Group Product Manager", company: "stripe" });
  await installPipeline(page, [card]);
  const LONG = "Hiring-manager-conversation-with-avery-long-unspaced-title-that-cannot-break-anywhere-naturally";
  const round = (id: number, label: string, at: Date, over: Record<string, unknown> = {}) => ({
    id, position: id, calendar_uid: `interview-${id}@roleband`, label, scheduled_at: at.toISOString(), all_day: false,
    format: "video" as const, link: null, outcome: null, notes: null, prepared: [],
    created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z", ...over,
  });
  await mockGet(page, "/api/applications/505", (route) => route.fulfill({
    json: applicationDetailFixture({ application: card, interviews: [
      round(1, LONG, new Date(2025, 10, 28, 10, 0), {
        outcome: "not_passed", notes: "https://example.com/a/very/long/link/that/has/no/spaces/and/keeps/going/until/it/must/wrap",
      }),
      round(2, "Recruiter screen", new Date(2026, 11, 6, 17, 0), { outcome: "passed", notes: "Comp range shared; they move fast." }),
      round(3, "Hiring manager", new Date(2026, 11, 13, 19, 0), { outcome: "passed", notes: "Talked about the migration project." }),
      round(4, "Coding interview", new Date(2026, 11, 16, 16, 0), { outcome: "cancelled" }),
      round(5, "Onsite loop", new Date(2026, 11, 17), { outcome: "passed", all_day: true }),
      round(6, "Coding interview (rescheduled)", new Date(2026, 11, 22, 17, 0), { link: "https://meet.example.com/abc-defg-hij" }),
      round(7, "System design", new Date(2026, 11, 28, 15, 0)),
    ] }),
  }));

  await page.goto("/company/stripe/job/505?tab=workspace");
  const block = posting(page).locator('[data-section="interviews"]');
  await expect(block.locator(".app-ws-rounds .app-ws-round-name")).toHaveText(["Coding interview (rescheduled)", "System design"]);
  const prep = (label: string) => block.getByRole("list", { name: msg("applications-round-prep", { label }) });
  await expect(prep("Coding interview (rescheduled)")).toHaveCount(1);
  await expect(prep("System design"), "only the next round shows preparation").toHaveCount(0);
  await expect(block.getByText("Hiring manager", { exact: true }), "a finished round is folded away").toHaveCount(0);
  await expect(block).not.toContainText(/Round \d/);

  const fold = block.getByRole("button", { name: msg("applications-ws-interviews-past", { count: 5 }) });
  await expect(fold).toHaveAttribute("aria-expanded", "false");
  // Frame by frame while it opens: the least opacity among the history's rows on show.
  await block.evaluate((section) => {
    const seen = { rows: [] as number[], on: true };
    (window as unknown as { pastSeen: typeof seen }).pastSeen = seen;
    const tick = () => {
      const rows = [...section.querySelectorAll(".app-ws-past > li")].map((row) => Number(getComputedStyle(row).opacity));
      if (rows.length > 0) seen.rows.push(Math.min(...rows));
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  });
  await fold.click();
  const rows = block.locator(".app-ws-past > li");
  await expect.poll(() => page.evaluate(() => document.querySelector(".app-ws-past")?.getAnimations({ subtree: true }).length ?? -1)).toBe(0);
  const opened = await page.evaluate(() => {
    const seen = (window as unknown as { pastSeen: { rows: number[]; on: boolean } }).pastSeen;
    seen.on = false;
    return seen.rows;
  });
  expect(opened.some((opacity) => opacity > 0 && opacity < 0.9), "the history's rows fade in as the fold opens").toBe(true);
  expect(opened.at(-1), "and rest fully drawn").toBe(1);
  await expect(rows.locator(".app-ws-past-name")).toHaveText(["Onsite loop", "Coding interview", "Hiring manager", "Recruiter screen", LONG]);
  const moments = rows.locator(".app-ws-past-when");
  await expect(moments.nth(0)).toContainText(msg("applications-next-interview-all-day", { date: "" }));
  await expect(moments.nth(2)).toHaveText(/13.*7:00/);
  await expect(moments.nth(4), "a round from another year says its year").toHaveText(/2025.*10:00/);

  // The outcome is a mark that says it to assistive technology, never a word on the page.
  await expect(block.getByRole("img", { name: msg("applications-interview-outcome-passed") })).toHaveCount(3);
  await expect(block.getByRole("img", { name: msg("applications-interview-outcome-not-passed") })).toHaveCount(1);
  await expect(block.getByRole("img", { name: msg("applications-interview-outcome-cancelled") })).toHaveCount(1);
  await expect(block.getByText(msg("applications-interview-outcome-passed"), { exact: true })).toHaveCount(0);

  const layout = await block.evaluate((section) => {
    const edge = section.getBoundingClientRect();
    const past = [...section.querySelectorAll<HTMLElement>(".app-ws-past *")];
    const when = [...section.querySelectorAll<HTMLElement>(".app-ws-past-when")].map((one) => one.getBoundingClientRect());
    const line = parseFloat(getComputedStyle(section.querySelector(".app-ws-past-when")!).lineHeight);
    return {
      outside: past.filter((one) => one.getBoundingClientRect().right > edge.right + 0.5).map((one) => one.className),
      overflowing: past.filter((one) => one.scrollWidth > one.clientWidth + 1 && getComputedStyle(one).display !== "inline").map((one) => one.className),
      lefts: [...new Set(when.map((one) => Math.round(one.left)))],
      widths: [...new Set(when.map((one) => Math.round(one.width)))],
      tallest: Math.max(...when.map((one) => one.height)),
      line,
      nameLines: section.querySelector(".app-ws-past-round:last-child .app-ws-past-name")!.getBoundingClientRect().height / line,
    };
  });
  expect(layout.outside, "nothing in the history paints past the column").toEqual([]);
  expect(layout.overflowing, "nothing in the history overflows its box").toEqual([]);
  expect(layout.lefts, "the moments share one column").toHaveLength(1);
  expect(layout.widths, "the column is as wide as the widest moment").toHaveLength(1);
  expect(layout.tallest, "a moment never wraps").toBeLessThan(layout.line * 1.5);
  expect(layout.nameLines, "the long name wraps rather than being cut").toBeGreaterThan(1.5);

  await fold.click();
  await expect(rows).toHaveCount(0);
});

test("the Workspace's next steps are typed in place, listed soonest first, each done with its own tick, and Undo puts one back", async ({ page }) => {
  // A fixed clock: the month the day is picked from opens on the test's own.
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const { stepWrites } = await installPipeline(page);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  const add = cover.getByRole("textbox", { name: msg("applications-ws-next-add") });
  await add.fill("Email the recruiter");
  await cover.getByRole("button", { name: msg("applications-next-save") }).click();
  const done = cover.getByRole("button", { name: msg("applications-upnext-done-label", { step: "Email the recruiter" }) });
  await expect(done).toBeVisible();
  // Said once: the main column holds it, so the side column's rows leave it out.
  await expect(cover.locator("dl.jd-pipeline-facts dt", { hasText: msg("applications-posting-next-step") })).toHaveCount(0);

  // A second step with a day goes above the one with none; the add line
  // stays under the last.
  await add.fill("Send the portfolio");
  // The day is picked from the month its field opens: December's first
  // stands in November's last week.
  await cover.getByRole("button", { name: new RegExp(`^${msg("applications-ws-next-due")} `) }).last().click();
  await page.getByRole("dialog", { name: msg("applications-ws-next-due") }).locator('[data-day="2026-12-01"]').click();
  await cover.getByRole("button", { name: msg("applications-next-save") }).click();
  const steps = cover.locator(".app-ws-step-list .app-ws-step-words");
  await expect(steps).toHaveText(["Send the portfolio", "Email the recruiter"]);
  const addBox = (await add.boundingBox())!;
  const lastBox = (await steps.last().boundingBox())!;
  expect(addBox.y, "the add line under the last step").toBeGreaterThan(lastBox.y + lastBox.height - 1);

  await done.click();
  await expect(steps).toHaveText(["Send the portfolio"]);
  await expect(cover.getByRole("button", { name: msg("applications-upnext-done-label", { step: "Send the portfolio" }) })).toBeFocused();
  await page.getByRole("button", { name: msg("applications-move-undo") }).click();
  await expect(steps).toHaveText(["Send the portfolio", "Email the recruiter"]);
  await expect.poll(() => stepWrites).toEqual([
    { add: { text: "Email the recruiter", due: null } },
    { add: { text: "Send the portfolio", due: expect.stringMatching(/^2026-12-0[12]T/) } },
    { 900: { done: true } },
    { 900: { done: false } },
  ]);
});

/** What motion runs under `selector` from now, frame by frame: every property
 *  a running animation changes, whether any is the page's own script's, and
 *  how many copies of finished rows it drew. A hover's or a focus's CSS
 *  transition is the stylesheet's own and stays out of the count. */
async function watchMotion(page: Page, selector: string) {
  await page.evaluate((selector) => {
    const seen = { props: [] as string[], scripted: false, ghosts: 0, on: true };
    (window as unknown as { motionSeen: typeof seen }).motionSeen = seen;
    // Every copy drawn, however briefly: frames on a loaded machine can be
    // further apart than a copy lasts.
    const copies = new Set<Node>();
    new MutationObserver((records) => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (!(node instanceof HTMLElement)) continue;
          if (node.dataset.ghost) copies.add(node);
          for (const copy of node.querySelectorAll("[data-ghost]")) copies.add(copy);
        }
      }
      seen.ghosts = copies.size;
    }).observe(document.querySelector(selector) ?? document.body, { childList: true, subtree: true });
    const tick = () => {
      const root = document.querySelector(selector);
      for (const animation of root?.getAnimations({ subtree: true }) ?? []) {
        if (animation instanceof CSSTransition) continue;
        if (!(animation instanceof CSSAnimation)) seen.scripted = true;
        for (const frame of (animation.effect as KeyframeEffect).getKeyframes()) {
          for (const key of Object.keys(frame)) {
            if (!["offset", "easing", "composite", "computedOffset"].includes(key) && !seen.props.includes(key)) seen.props.push(key);
          }
        }
      }
      for (const copy of root?.querySelectorAll("[data-ghost]") ?? []) copies.add(copy);
      seen.ghosts = copies.size;
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, selector);
}
const motionSeen = (page: Page) => page.evaluate(() => {
  const seen = (window as unknown as { motionSeen: { props: string[]; scripted: boolean; ghosts: number; on: boolean } }).motionSeen;
  seen.on = false;
  return { props: seen.props, scripted: seen.scripted, ghosts: seen.ghosts };
});

/** Under `selector`, once it is still: what still runs, the copies still
 *  drawn, and every element `movable` matches that is left moved or faded. */
const leftMoving = (page: Page, selector: string, movable: string) => page.evaluate(([selector, movable]) => {
  const root = document.querySelector(selector)!;
  return {
    running: root.getAnimations({ subtree: true }).filter((animation) => !(animation instanceof CSSTransition)).length,
    ghosts: root.querySelectorAll("[data-ghost]").length,
    moved: [...root.querySelectorAll<HTMLElement>(movable)].filter((element) => getComputedStyle(element).transform !== "none"
      || element.style.transform !== "" || element.style.opacity !== "" || element.dataset.travelling != null
      || element.dataset.arriving != null).length,
  };
}, [selector, movable]);
const still = { running: 0, ghosts: 0, moved: 0 };
const motionProps = ["transform", "opacity", "boxShadow"];

/** Follows card `jobId` frame by frame from now: its column and its place,
 *  and every other card that is drawn moved at any frame. */
async function followCard(page: Page, jobId: number) {
  await page.evaluate((jobId) => {
    const seen = { path: [] as Array<{ t: number; column: string | null; x: number; y: number }>, shifted: [] as string[], on: true };
    (window as unknown as { cardSeen: typeof seen }).cardSeen = seen;
    const tick = () => {
      for (const tile of document.querySelectorAll<HTMLElement>(".app-tile[data-job-id]")) {
        const id = tile.dataset.jobId!;
        if (id === String(jobId)) {
          const box = tile.getBoundingClientRect();
          seen.path.push({ t: performance.now(), column: tile.closest("[data-drop-column]")?.getAttribute("data-drop-column") ?? null, x: box.left, y: box.top });
        } else if (getComputedStyle(tile).transform !== "none" && !seen.shifted.includes(id)) {
          seen.shifted.push(id);
        }
      }
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, jobId);
}
const cardSeen = (page: Page) => page.evaluate(() => {
  const seen = (window as unknown as { cardSeen: { path: Array<{ t: number; column: string | null; x: number; y: number }>; shifted: string[]; on: boolean } }).cardSeen;
  seen.on = false;
  return { path: seen.path, shifted: seen.shifted };
});
const now = (page: Page) => page.evaluate(() => performance.now());

test("a dropped card glides from where it was let go into its gap, the cards after it close up, and nothing is left moved", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  const { stageWrites } = await installPipeline(page, [
    ...cards,
    applicationCardFixture({ job_id: 404, title: "Director of Product", company: "figma" }),
    applicationCardFixture({ job_id: 505, title: "Group Product Manager", company: "notion" }),
  ]);
  await page.goto("/pipeline/board");
  const considering = column(page, msg("taxonomy-stage-saved"));
  await expect(considering.locator(".app-tile")).toHaveCount(3);
  const order = await considering.locator(".app-tile").evaluateAll((tiles) => tiles.map((tile) => (tile as HTMLElement).dataset.jobId!));
  const after = order.slice(order.indexOf("101") + 1);

  const to = await middleOf(page, msg("taxonomy-stage-researching"));
  await pressAndCarry(page, 101, to.x, to.y);
  await expect(column(page, msg("taxonomy-stage-researching"))).toHaveAttribute("data-drop-target", "");
  await followCard(page, 101);
  await watchMotion(page, ".app-board");
  await frames(page, 2);
  const release = await now(page);
  await page.mouse.up();
  await expect.poll(() => leftMoving(page, ".app-board", ".app-tile")).toEqual(still);
  const { path, shifted } = await cardSeen(page);
  const motion = await motionSeen(page);

  const letGo = path.filter((at) => at.t < release).at(-1)!;
  const rest = (await page.locator('.app-tile[data-job-id="101"]').boundingBox())!;
  const landed = path.filter((at) => at.t > release && at.column === "researching");
  const span = Math.hypot(rest.x - letGo.x, rest.y - letGo.y);
  expect(span, "the card is let go away from its gap").toBeGreaterThan(40);
  // Its first frame in the new column is still nearer the hand than the gap.
  const first = landed[0];
  expect(Math.hypot(first.x - letGo.x, first.y - letGo.y) / span, "the card starts where it was let go").toBeLessThan(0.5);
  expect(landed.length, "and is drawn on its way over several frames").toBeGreaterThan(3);
  const last = landed.at(-1)!;
  expect(Math.hypot(last.x - rest.x, last.y - rest.y), "and rests in its gap").toBeLessThan(1);
  for (const id of after) expect(shifted, `card ${id} closes up by moving, not by a jump`).toContain(id);
  expect(motion.scripted).toBe(true);
  expect(motion.props).toContain("transform");
  for (const prop of motion.props) expect(motionProps, `${prop} never animates`).toContain(prop);
  await expect.poll(() => stageWrites).toEqual([{ jobId: 101, stage: "researching" }]);

  // A card let go over its own column glides home from the hand.
  const home = (await page.locator('.app-tile[data-job-id="404"]').boundingBox())!;
  await pressAndCarry(page, 404, home.x + home.width / 2 + 40, home.y + home.height / 2 + 70);
  await followCard(page, 404);
  await frames(page, 2);
  const back = await now(page);
  await page.mouse.up();
  await expect.poll(() => leftMoving(page, ".app-board", ".app-tile")).toEqual(still);
  const homeward = (await cardSeen(page)).path.filter((at) => at.t > back);
  expect(Math.hypot(homeward[0].x - home.x, homeward[0].y - home.y), "it leaves the hand's place, not its own").toBeGreaterThan(20);
  expect(Math.hypot(homeward.at(-1)!.x - home.x, homeward.at(-1)!.y - home.y), "and rests at home").toBeLessThan(1);
  expect(stageWrites).toHaveLength(1);
});

test("a move the server refuses glides the card back from its new place to its old one", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  await installPipeline(page);
  await mockApi(page, "PUT", "/api/jobs/*/pursuit", (route) => route.fulfill({ status: 500, json: { detail: "refused" } }));
  await page.goto("/pipeline/board");
  const home = (await page.locator('.app-tile[data-job-id="101"]').boundingBox())!;

  const to = await middleOf(page, msg("taxonomy-stage-researching"));
  await pressAndCarry(page, 101, to.x, to.y);
  await followCard(page, 101);
  await page.mouse.up();
  await expect(column(page, msg("taxonomy-stage-saved")).locator('.app-tile[data-job-id="101"]')).toBeVisible();
  await expect.poll(() => leftMoving(page, ".app-board", ".app-tile")).toEqual(still);
  const { path } = await cardSeen(page);
  const away = path.findIndex((at) => at.column === "researching");
  const back = path.slice(away).filter((at) => at.column === "saved");
  expect(away, "the card first takes its new place").toBeGreaterThanOrEqual(0);
  expect(Math.hypot(back[0].x - home.x, back[0].y - home.y), "it starts back from the new place, not at home").toBeGreaterThan(40);
  expect(back.length, "and is drawn on its way over several frames").toBeGreaterThan(3);
  expect(Math.hypot(back.at(-1)!.x - home.x, back.at(-1)!.y - home.y), "and rests at home").toBeLessThan(1);
});

for (const theme of ["light", "dark"] as const) {
  test(`the message that a move failed lets nothing of the page through it, in ${theme}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await installPipeline(page);
    await mockApi(page, "PUT", "/api/jobs/*/pursuit", (route) => route.fulfill({ status: 500, json: { detail: "refused" } }));
    await page.goto("/pipeline/board");
    await menuButton(page, cards[0].title).click();
    await menu(page, cards[0].title).getByRole("button", { name: msg("taxonomy-stage-researching") }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const failed = page.getByRole("alert").filter({ hasText: msg("applications-move-failed", { title: cards[0].title }) });
    await expect(failed).toBeVisible();
    await expect(menu(page, cards[0].title)).toHaveCount(0);
    expect(await showsThrough(page, failed)).toBe(0);
    // Still the danger tone: its words and its edge are one colour, which the plain toast's are not.
    const { ink, edge } = await failed.evaluate((el) => {
      const style = getComputedStyle(el);
      return { ink: style.color, edge: style.borderTopColor };
    });
    expect(edge).toBe(ink);
  });
}

test("a move refused while the card is still on its way turns back from where the card is drawn, with no jump", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The pipeline has no phone layout; a touch moves cards from the menu.");
  await installPipeline(page);
  // The refusal is held until the card is on its way, so it meets the card in
  // flight however fast the host draws.
  let refuse = false;
  await mockApi(page, "PUT", "/api/jobs/*/pursuit", async (route) => {
    while (!refuse) await new Promise((resolve) => setTimeout(resolve, 10));
    await route.fulfill({ status: 500, json: { detail: "refused" } });
  });
  await page.goto("/pipeline/board");
  await slowMotion(page, 5);
  const home = (await page.locator('.app-tile[data-job-id="101"]').boundingBox())!;

  // Let go well below its gap, so it has a long way to go when refused.
  const to = await middleOf(page, msg("taxonomy-stage-researching"));
  await pressAndCarry(page, 101, to.x, to.y + 200);
  await followCard(page, 101);
  // Each frame, how far the card in Researching still has to go to its gap,
  // and where that gap is; then, the moment the card is drawn anew in
  // Considering, where its way back starts.
  await page.evaluate(() => {
    const seen = {
      gap: null as { x: number; y: number } | null, first: 0, left: 0, start: null as { x: number; y: number } | null,
    };
    (window as unknown as { turnSeen: typeof seen }).turnSeen = seen;
    const tick = () => {
      const tile = document.querySelector('[data-drop-column="researching"] .app-tile[data-job-id="101"]');
      if (tile) {
        const box = tile.getBoundingClientRect();
        const transform = getComputedStyle(tile).transform;
        const shift = transform === "none" ? new DOMMatrixReadOnly() : new DOMMatrixReadOnly(transform);
        seen.gap = { x: box.left - shift.m41, y: box.top - shift.m42 };
        seen.left = Math.hypot(shift.m41, shift.m42);
        seen.first ||= seen.left;
      }
      if (!seen.start) requestAnimationFrame(tick);
    };
    tick();
    new MutationObserver(() => {
      const tile = document.querySelector('[data-drop-column="saved"] .app-tile[data-job-id="101"]');
      if (!tile || !seen.gap || seen.start) return;
      const box = tile.getBoundingClientRect();
      seen.start = { x: box.left, y: box.top };
    }).observe(document.querySelector(".app-board")!, { childList: true, subtree: true });
  });
  await page.mouse.up();
  // The card has set off for its gap: the refusal goes out now.
  await expect.poll(() => page.evaluate(() => {
    const seen = (window as unknown as { turnSeen: { first: number; left: number } }).turnSeen;
    return seen.first > 0 && seen.left < seen.first;
  }), { intervals: [10] }).toBe(true);
  refuse = true;
  await expect(column(page, msg("taxonomy-stage-saved")).locator('.app-tile[data-job-id="101"]')).toBeVisible();
  await expect.poll(() => leftMoving(page, ".app-board", ".app-tile")).toEqual(still);
  const { path } = await cardSeen(page);
  const turned = await page.evaluate(() => (window as unknown as {
    turnSeen: { gap: { x: number; y: number }; first: number; left: number; start: { x: number; y: number } };
  }).turnSeen);
  expect(turned.left, "the refusal meets the card still well short of its gap").toBeGreaterThan(turned.first / 4);
  // Turned from its gap, it would start there: the jump the eye sees.
  expect(Math.hypot(turned.start.x - turned.gap.x, turned.start.y - turned.gap.y), "it turns back from where it is drawn, not from its gap")
    .toBeGreaterThan(turned.left / 2);
  const turn = path.findIndex((at, n) => n > 0 && at.column === "saved" && path[n - 1].column === "researching");
  expect(turn, "the card first takes its new place, and is refused there").toBeGreaterThan(0);
  const back = path.slice(turn);
  expect(back.length, "and is drawn on its way over several frames").toBeGreaterThan(3);
  expect(Math.hypot(back.at(-1)!.x - home.x, back.at(-1)!.y - home.y), "and rests at home").toBeLessThan(1);
});

/** Frame by frame from now under `selector`: how opaque the copies of
 *  finished rows were at their most in a frame where any `rows` element slid
 *  (more than 3 px from where it stood at the start, and still moving: the
 *  copy and the row sliding into its place both readable); each moment the
 *  copies became all but gone; and each moment the rows set off, from still
 *  to sliding. A row held still part way, as one met mid-slide by a second
 *  tick is, is not sliding, and sets off again later. */
async function watchFold(page: Page, selector: string, rows: string) {
  await page.evaluate(([selector, rows]) => {
    const root = document.querySelector(selector)!;
    const start = new Map<Element, number>();
    for (const row of root.querySelectorAll(rows)) if (!row.closest("[data-ghost]")) start.set(row, row.getBoundingClientRect().top);
    const last = new Map(start);
    const seen = { overlap: 0, copies: false, fades: [] as number[], starts: [] as number[], on: true };
    (window as unknown as { foldSeen: typeof seen }).foldSeen = seen;
    let before = 0;
    let sliding = false;
    const tick = () => {
      const t = performance.now();
      const copies = [...root.querySelectorAll("[data-ghost]")].map((copy) => Number(getComputedStyle(copy).opacity));
      const copy = Math.max(0, ...copies);
      if (copies.length > 0) seen.copies = true;
      if (before >= 0.1 && copy < 0.1) seen.fades.push(t);
      let moved = false;
      for (const [row, top] of last) {
        if (!row.isConnected) continue;
        const now = row.getBoundingClientRect().top;
        if (Math.abs(now - start.get(row)!) > 3 && Math.abs(now - top) > 0.25) moved = true;
        last.set(row, now);
      }
      // A row moved under a copy only if the copy was readable at both ends
      // of the step: a copy that comes in between two frames came in after a
      // row already on its way, which then holds.
      if (moved) seen.overlap = Math.max(seen.overlap, Math.min(before, copy));
      if (moved && !sliding) seen.starts.push(t);
      sliding = moved;
      before = copy;
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, [selector, rows]);
}
const foldSeen = (page: Page) => page.evaluate(() => {
  const seen = (window as unknown as { foldSeen: { overlap: number; copies: boolean; fades: number[]; starts: number[]; on: boolean } }).foldSeen;
  seen.on = false;
  return { overlap: seen.overlap, copies: seen.copies, fades: seen.fades, starts: seen.starts };
});
/** The copy is all but gone before a row under it has moved, and the rows
 *  set off as it goes, each time, with no gap the eye reads as a stop. */
function foldsClean(fold: Awaited<ReturnType<typeof foldSeen>>, where: string) {
  expect(fold.copies, `${where}: a copy plays`).toBe(true);
  expect(fold.overlap, `${where}: no row moves under a copy still readable`).toBeLessThan(0.1);
  expect(fold.starts.length, `${where}: the rows set off`).toBeGreaterThan(0);
  for (const start of fold.starts) {
    const fade = fold.fades.filter((at) => at <= start).at(-1);
    expect(fade, `${where}: rows set off at ${start} only once a copy has gone`).toBeDefined();
    expect(start - fade!, `${where}: with no pause between`).toBeLessThan(150);
  }
  for (const fade of fold.fades) {
    expect(fold.starts.some((start) => start >= fade && start - fade < 150), `${where}: the copy gone at ${fade} sets rows off`).toBe(true);
  }
}

/** Motion at `times` its usual pace, so a second press reliably lands while
 *  the first still plays, on any machine. */
const slowMotion = (page: Page, times: number) => page.evaluate((times) => {
  const root = document.documentElement;
  for (const name of ["--app-duration-fast", "--app-duration-medium", "--app-duration-slow"]) {
    // A registered time: the page may read it in seconds or milliseconds.
    const value = getComputedStyle(root).getPropertyValue(name).trim();
    const ms = parseFloat(value) * (value.endsWith("ms") ? 1 : 1000);
    root.style.setProperty(name, `${ms * times}ms`);
  }
}, times);
/** The centre of `locator` on the screen, to press with the pointer later
 *  without waiting for it to hold still. */
const centreOf = async (locator: Locator) => {
  const box = (await locator.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
};

const twoSteps = () => ({
  ...cards[1],
  steps: [
    stepFixture({ id: 2021, text: "Email the recruiter" }),
    stepFixture({ id: 2022, text: "Send the portfolio" }),
    stepFixture({ id: 2023, text: "Book the reference call" }),
  ],
});
const tickOf = (page: Page, step: string) => posting(page).getByRole("button", { name: msg("applications-upnext-done-label", { step }) });

test("a ticked next step fills its tick and fades while the steps under it close up, and a second tick at once is kept", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const { stepWrites } = await installPipeline(page, [cards[0], twoSteps(), cards[2]]);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  const open = cover.locator(".app-ws-steps > .app-ws-step-list .app-ws-step-words");
  await expect(open).toHaveText(["Email the recruiter", "Send the portfolio", "Book the reference call"]);
  const steps = ".app-ws:has(.app-ws-steps)";
  const movable = ".app-ws-step-list > li, .app-ws-step-add, .app-ws-done-toggle";

  // Two ticks a person makes in a row: the second while the first still plays.
  const firstTick = await centreOf(tickOf(page, "Email the recruiter"));
  const secondTick = await centreOf(tickOf(page, "Send the portfolio"));
  await page.evaluate(() => {
    const seen = { copies: -1, hit: "" };
    (window as unknown as { pressSeen: typeof seen }).pressSeen = seen;
    document.addEventListener("pointerdown", () => {
      seen.copies = document.querySelectorAll("[data-ghost]").length;
    });
    document.addEventListener("click", (event) => {
      seen.hit = (event.target as Element).closest("button")?.getAttribute("aria-label") ?? "";
    });
  });
  await watchMotion(page, steps);
  await watchFold(page, steps, movable);
  await page.mouse.click(firstTick.x, firstTick.y);
  await page.mouse.click(secondTick.x, secondTick.y);
  const press = await page.evaluate(() => (window as unknown as { pressSeen: { copies: number; hit: string } }).pressSeen);
  expect(press.copies, "the second tick lands while the first one plays").toBeGreaterThan(0);
  expect(press.hit, "and the pointer reaches it through the copy").toBe(msg("applications-upnext-done-label", { step: "Send the portfolio" }));
  await expect(open).toHaveText(["Book the reference call"]);
  await expect(tickOf(page, "Book the reference call")).toBeFocused();
  await expect.poll(() => leftMoving(page, steps, movable)).toEqual(still);
  const motion = await motionSeen(page);
  foldsClean(await foldSeen(page), "two ticks");
  expect(motion.ghosts, "each finished row plays out as a copy").toBe(2);
  expect(motion.props).toContain("transform");
  for (const prop of motion.props) expect(motionProps, `${prop} never animates`).toContain(prop);
  await expect.poll(() => stepWrites).toEqual([{ 2021: { done: true } }, { 2022: { done: true } }]);
  const fold = cover.locator(".app-ws-done-toggle");
  await expect(fold).toHaveText(msg("applications-ws-next-done-fold", { count: 2 }));
  await expect(tickOf(page, "Book the reference call")).toBeFocused();

  // Opened again, a done step leaves the done list and takes its place among the open ones.
  await fold.click();
  await watchMotion(page, steps);
  await watchFold(page, steps, movable);
  await cover.locator(".app-ws-done").getByRole("button", { name: msg("applications-upnext-done-label", { step: "Send the portfolio" }) }).click();
  await expect(open).toHaveText(["Send the portfolio", "Book the reference call"]);
  await expect.poll(() => leftMoving(page, steps, movable)).toEqual(still);
  expect((await motionSeen(page)).ghosts, "the reopened row leaves the done list as a fading copy").toBeGreaterThan(0);
  foldsClean(await foldSeen(page), "a step opened again");
  await expect(fold).toHaveText(msg("applications-ws-next-done-fold", { count: 1 }));
  await expect.poll(() => stepWrites.at(-1)).toEqual({ 2022: { done: false } });
});

/** Forces a role's read to race the next write to it: the first read of
 *  `readPath` from now on (the one that follows the first tick's write) waits
 *  until the write of `secondStep` is in the air, and that write waits until
 *  the read has been answered and the page has drawn it. */
async function raceReadWithWrite(page: Page, readPath: string, secondStep: number) {
  const race = { readHeld: false, writeSent: false, readAnswered: false };
  page.on("requestfinished", (request) => {
    if (race.readHeld && request.method() === "GET" && new URL(request.url()).pathname === readPath) race.readAnswered = true;
  });
  await mockGet(page, readPath, async (route) => {
    if (!race.readHeld) {
      race.readHeld = true;
      await expect.poll(() => race.writeSent, { timeout: 15_000 }).toBe(true);
    }
    return route.fallback();
  });
  await mockApi(page, "PATCH", `/api/jobs/*/pursuit/steps/${secondStep}`, async (route) => {
    race.writeSent = true;
    await expect.poll(() => race.readAnswered, { timeout: 15_000 }).toBe(true);
    await frames(page, 6);
    return route.fallback();
  });
  return race;
}

/** Records the texts of `selector` on every change to the page from now on,
 *  leaving out the fading copies a finished row plays out as. */
async function watchTexts(page: Page, selector: string) {
  await page.evaluate((selector) => {
    const seen: string[][] = [];
    (window as unknown as { textsSeen: string[][] }).textsSeen = seen;
    const read = () => seen.push(Array.from(document.querySelectorAll(selector))
      .filter((one) => !one.closest("[data-ghost]"))
      .map((one) => one.textContent ?? ""));
    read();
    new MutationObserver(read).observe(document.body, { childList: true, subtree: true, characterData: true });
  }, selector);
}

/** Whether `text` showed again after it first left the texts `watchTexts` saw. */
async function cameBack(page: Page, text: string) {
  const seen = await page.evaluate(() => (window as unknown as { textsSeen: string[][] }).textsSeen);
  const shows = (texts: string[]) => texts.some((one) => one.includes(text));
  expect(shows(seen[0]), `${text} shows when the watch starts`).toBe(true);
  const left = seen.findIndex((texts) => !shows(texts));
  expect(left, `${text} leaves`).toBeGreaterThan(0);
  return seen.slice(left).some(shows);
}

test("a step ticked while the role's read after the first tick is out stays gone when that read is answered before its write lands", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const { stepWrites } = await installPipeline(page, [cards[0], twoSteps(), cards[2]]);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  const list = ".app-ws-steps > .app-ws-step-list .app-ws-step-words";
  const open = cover.locator(list);
  await expect(open).toHaveText(["Email the recruiter", "Send the portfolio", "Book the reference call"]);
  const race = await raceReadWithWrite(page, "/api/applications/202", 2022);
  await watchTexts(page, list);

  await tickOf(page, "Email the recruiter").click();
  await expect.poll(() => race.readHeld, "the role is read again once the first write lands").toBe(true);
  await tickOf(page, "Send the portfolio").click();
  await expect.poll(() => stepWrites).toEqual([{ 2021: { done: true } }, { 2022: { done: true } }]);
  expect(race.readAnswered, "the read was answered while the second write was in flight").toBe(true);
  await expect(open).toHaveText(["Book the reference call"]);
  await expect(cover.locator(".app-ws-done-toggle")).toHaveText(msg("applications-ws-next-done-fold", { count: 2 }));
  expect(await cameBack(page, "Send the portfolio"), "the read answered under the second write never brings its step back").toBe(false);
});

test("a row ticked in Up next while the board's read after the first tick is out stays gone when that read is answered before its write lands", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
  const { stepWrites } = await installPipeline(page, [
    { ...cards[1], steps: [
      stepFixture({ id: 2021, text: "Email the recruiter", due: tomorrow }),
      stepFixture({ id: 2022, text: "Send the portfolio", due: tomorrow }),
      stepFixture({ id: 2023, text: "Book the reference call", due: tomorrow }),
    ] },
    cards[2],
  ]);
  await page.goto("/pipeline/up-next");
  const list = ".app-upnext-item[data-kind='step']";
  const rows = page.locator(list);
  await expect(rows).toHaveCount(3);
  const race = await raceReadWithWrite(page, "/api/applications", 2022);
  await watchTexts(page, list);
  const tick = (step: string) => page.getByRole("button", { name: msg("applications-upnext-done-label", { step }) });

  await tick("Email the recruiter").click();
  await expect.poll(() => race.readHeld, "the board is read again once the first write lands").toBe(true);
  await tick("Send the portfolio").click();
  await expect.poll(() => stepWrites).toEqual([{ 2021: { done: true } }, { 2022: { done: true } }]);
  expect(race.readAnswered, "the read was answered while the second write was in flight").toBe(true);
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Book the reference call");
  expect(await cameBack(page, "Send the portfolio"), "the read answered under the second write never brings its row back").toBe(false);
});

test("under reduced motion a ticked step is a cut: nothing plays, and the steps and the focus end where they do with motion", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  await page.emulateMedia({ reducedMotion: "reduce" });
  const { stepWrites } = await installPipeline(page, [cards[0], twoSteps(), cards[2]]);
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  const open = cover.locator(".app-ws-steps > .app-ws-step-list .app-ws-step-words");
  await expect(open).toHaveText(["Email the recruiter", "Send the portfolio", "Book the reference call"]);
  const steps = ".app-ws:has(.app-ws-steps)";

  await watchMotion(page, steps);
  await tickOf(page, "Email the recruiter").click();
  await expect(open).toHaveText(["Send the portfolio", "Book the reference call"]);
  await expect(tickOf(page, "Send the portfolio")).toBeFocused();
  await frames(page, 6);
  expect(await motionSeen(page)).toEqual({ props: [], scripted: false, ghosts: 0 });
  expect(await leftMoving(page, steps, ".app-ws-step-list > li, .app-ws-step-add, .app-ws-done-toggle")).toEqual(still);
  await expect(cover.locator(".app-ws-done-toggle")).toHaveText(msg("applications-ws-next-done-fold", { count: 1 }));
  await expect.poll(() => stepWrites).toEqual([{ 2021: { done: true } }]);
});

/** Frame by frame from now: where each of `blocks` is drawn, the most
 *  opacity among the copies a finished row plays out as (-1 while none), and
 *  where each copy is drawn, by the order it came in. */
async function watchColumn(page: Page, blocks: Record<string, string>) {
  await page.evaluate((blocks) => {
    const seen = { tops: {} as Record<string, number[]>, copies: [] as number[], copyTops: [] as number[][], on: true };
    (window as unknown as { columnSeen: typeof seen }).columnSeen = seen;
    const ids = new Map<Element, number>();
    const tick = () => {
      for (const [name, selector] of Object.entries(blocks)) {
        (seen.tops[name] ??= []).push(document.querySelector(selector)!.getBoundingClientRect().top);
      }
      const copies = [...document.querySelectorAll("[data-ghost]")];
      seen.copies.push(copies.length > 0 ? Math.max(...copies.map((copy) => Number(getComputedStyle(copy).opacity))) : -1);
      for (const copy of copies) {
        if (!ids.has(copy)) ids.set(copy, ids.size);
        (seen.copyTops[ids.get(copy)!] ??= []).push(copy.getBoundingClientRect().top);
      }
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, blocks);
}
const columnSeen = (page: Page) => page.evaluate(() => {
  const seen = (window as unknown as { columnSeen: { tops: Record<string, number[]>; copies: number[]; copyTops: number[][]; on: boolean } }).columnSeen;
  seen.on = false;
  return seen;
});

/** The role with three open steps, and `more` after them, on its Workspace
 *  at a desktop width, where the steps stand in the side column over the
 *  Pipeline and the CV and letter blocks. */
async function openSideSteps(page: Page, more: string[] = []) {
  const role = twoSteps();
  role.steps = [...role.steps, ...more.map((text, n) => stepFixture({ id: 2041 + n, text }))];
  await installPipeline(page, [cards[0], role, cards[2]]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  await expect(cover.locator(".app-ws-steps > .app-ws-step-list .app-ws-step-words")).toHaveText(role.steps.map((step) => step.text));
  await expect(cover.locator(".jd-aside .jd-pipeline-facts")).toBeVisible();
  return cover;
}
const sideMoving = ".app-ws-step-list > li, .app-ws-step-add, .app-ws-done-toggle, .app-ws-head, .jd-aside .section-title, .jd-pipeline-facts, .app-docs";

test("ticked next steps in the side column close up the Pipeline and the CV and letter blocks under them too, a second tick at once included", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const cover = await openSideSteps(page);
  const blocks = { pipeline: ".jd-aside .jd-pipeline-facts", documents: ".jd-aside .app-docs" };
  const firstTick = await centreOf(tickOf(page, "Email the recruiter"));
  const secondTick = await centreOf(tickOf(page, "Send the portfolio"));

  await watchMotion(page, ".jd-aside");
  await watchColumn(page, blocks);
  await page.mouse.click(firstTick.x, firstTick.y);
  await page.mouse.click(secondTick.x, secondTick.y);
  await expect(cover.locator(".app-ws-steps > .app-ws-step-list .app-ws-step-words")).toHaveText(["Book the reference call"]);
  await expect.poll(() => leftMoving(page, ".jd-aside", sideMoving)).toEqual(still);
  const seen = await columnSeen(page);
  for (const [name, selector] of Object.entries(blocks)) {
    glides(seen.tops[name], (await cover.locator(selector).boundingBox())!.y, name);
  }
  // It rises with the steps above it: only once the copy over them is all but gone.
  const rises = seen.tops.pipeline.findIndex((top) => Math.abs(top - seen.tops.pipeline[0]) > 0.5);
  expect(seen.copies[rises], "nothing rises while a copy is still readable").toBeLessThan(0.1);
  const motion = await motionSeen(page);
  expect(motion.ghosts, "each finished row plays out as a copy").toBe(2);
  for (const prop of motion.props) expect(motionProps, `${prop} never animates`).toContain(prop);
  await expect(tickOf(page, "Book the reference call")).toBeFocused();
});

test("at zoom 1.3, with the side column held at its foot, a tick brings what is above the step down and its copy stays where the step was, a second tick included", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  // Enough steps that the side column is taller than the window.
  const more = ["Ask about the team's size", "Read the engineering blog", "Find a referral", "Check the salary band",
    "Draft questions for the panel", "Look up the interviewers", "Plan the travel", "Prepare the system design"];
  const cover = await openSideSteps(page, more);
  await page.addStyleTag({ content: "@supports (zoom: 1) { html { --page-zoom: 1.3; zoom: 1.3; } }" });
  // The page scrolled to its foot: the side column ends where its grid does.
  await page.evaluate(() => {
    let at = document.querySelector(".jd-aside")!.parentElement;
    while (at && !(at.scrollHeight > at.clientHeight && /auto|scroll/.test(getComputedStyle(at).overflowY))) at = at.parentElement;
    (at ?? document.scrollingElement!).scrollTop = 1e6;
  });
  await frames(page, 4);
  // The step above the two ticked, in view; the block the steps stand in,
  // whose top edge draws the hairline over them; and the block under them.
  const blocks = {
    above: `.app-ws-step-list > li[data-step-id="${2041 + more.length - 3}"]`,
    card: ".app-ws-card:has(.app-ws-steps)",
    pipeline: ".jd-aside .jd-pipeline-facts",
  };
  const last = tickOf(page, more.at(-1)!);
  const lastRow = cover.locator(".app-ws-steps > .app-ws-step-list > li").last();
  const lastAt = (await lastRow.boundingBox())!.y;
  const middle = tickOf(page, more.at(-2)!);
  const middleAt = (await cover.locator(".app-ws-steps > .app-ws-step-list > li").nth(-2).boundingBox())!.y;

  await watchMotion(page, ".jd-aside");
  await watchColumn(page, blocks);
  const lastTick = await centreOf(last);
  await page.mouse.click(lastTick.x, lastTick.y);
  // The second while the first still plays, where the step is drawn now.
  const middleTick = await centreOf(middle);
  await page.mouse.click(middleTick.x, middleTick.y);
  await expect(cover.locator(".app-ws-steps > .app-ws-step-list .app-ws-step-words")).toHaveCount(more.length + 1);
  await expect.poll(() => leftMoving(page, ".jd-aside", sideMoving)).toEqual(still);
  const seen = await columnSeen(page);
  glides(seen.tops.above, (await cover.locator(blocks.above).boundingBox())!.y, "the step above them");
  const apart = seen.tops.card[0] - seen.tops.above[0];
  for (const [n, top] of seen.tops.card.entries()) {
    expect(Math.abs(top - seen.tops.above[n] - apart), "the hairline over the steps travels with them").toBeLessThan(1);
  }
  const pipelineMoved = Math.max(...seen.tops.pipeline) - Math.min(...seen.tops.pipeline);
  expect(pipelineMoved, "the column is held at its foot: what is under the steps stays").toBeLessThan(2);
  expect(seen.copyTops.length, "each ticked step plays out as a copy").toBe(2);
  const [firstCopy, secondCopy] = seen.copyTops;
  for (const top of firstCopy) expect(Math.abs(top - lastAt), "the first copy stays where its step was drawn").toBeLessThan(1);
  expect(Math.abs(secondCopy[0] - middleAt), "the second copy starts where its step was drawn").toBeLessThan(5);
  for (const top of secondCopy) expect(Math.abs(top - secondCopy[0]), "and stays there").toBeLessThan(1);
  for (const prop of (await motionSeen(page)).props) expect(motionProps, `${prop} never animates`).toContain(prop);
});

/** A role with one open step, two done ones and a run of three changes in
 *  its history, opened on its Workspace at a desktop width, where the next
 *  steps stand in the side column over the Pipeline and the CV and letter blocks. */
async function openFolds(page: Page) {
  await installPipeline(page, [cards[0], { ...cards[1], steps: [stepFixture({ id: 2021, text: "Email the recruiter" })] }, cards[2]]);
  // The history's minutes all fall in one month whenever the suite runs: the
  // feed parts its months before it folds runs, so in a month's first hour
  // they are set an hour before it began.
  const now = Date.now();
  const monthBegan = new Date(new Date(now).getFullYear(), new Date(now).getMonth(), 1).getTime();
  const at = now - monthBegan < 3_600_000 ? monthBegan - 3_600_000 : now;
  const ago = (minutes: number) => new Date(at - minutes * 60_000).toISOString();
  await mockGet(page, "/api/applications/202", (route) => route.fulfill({ json: applicationDetailFixture({
    application: { ...cards[1], steps: [stepFixture({ id: 2021, text: "Email the recruiter" })] },
    done_steps: [
      stepFixture({ id: 2031, text: "Send the portfolio", done_at: ago(60) }),
      stepFixture({ id: 2032, text: "Book the reference call", done_at: ago(120) }),
    ],
  }) }));
  const change = (id: number, minutes: number) => ({
    kind: "event", id, created_at: ago(minutes), actor: "user", source: "app", event_type: "updated",
    from_stage: "applied", to_stage: "applied", changed: ["priority"],
  });
  const comment = (id: number, minutes: number, body: string) => ({
    kind: "comment", id, created_at: ago(minutes), actor: "user", source: "app", body, edited_at: null,
  });
  await mockGet(page, "/api/applications/202/activity", (route) => route.fulfill({ json: { items: [
    comment(1, 1, "Called the recruiter."), change(2, 2), change(3, 3), change(4, 4),
    comment(5, 5, "Sent a thank-you note."), comment(6, 6, "Read the team's blog."),
  ] } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/company/stripe/job/202?tab=workspace");
  const cover = posting(page);
  await expect(cover.locator(".app-ws-done-toggle")).toHaveText(msg("applications-ws-next-done-fold", { count: 2 }));
  await expect(cover.locator(".app-event-toggle")).toHaveText(msg("applications-feed-fold", { count: 3 }));
  return cover;
}

/** The two folds: the toggle, the rows it opens, what stands under them,
 *  the arrow that turns, and the part of the page they all lie in. */
const FOLDS = {
  done: { toggle: ".app-ws-done-toggle", rows: ".app-ws-done .app-ws-step-list > li", under: ".jd-pipeline-facts", arrow: ".app-ws-done-toggle > svg", root: ".jd-aside" },
  run: { toggle: ".app-event-toggle", rows: ".app-event-changes > li", under: ".app-event-run + li", arrow: ".app-event-fold > svg:last-child", root: ".jd-main" },
} as const;
type Fold = (typeof FOLDS)[keyof typeof FOLDS];

/** Frame by frame from now: where `under` is drawn, the least opacity among
 *  the fold's rows on show (-1 while none is; a folded run keeps its rows on
 *  the page, hidden), the most among the copies (-1 while none), and whether
 *  its arrow is turned. */
async function watchUnfold(page: Page, fold: Fold) {
  await page.evaluate((fold) => {
    const seen = { tops: [] as number[], rows: [] as number[], copies: [] as number[], turned: false, on: true };
    (window as unknown as { unfoldSeen: typeof seen }).unfoldSeen = seen;
    const tick = () => {
      seen.tops.push(document.querySelector(fold.under)!.getBoundingClientRect().top);
      const rows = [...document.querySelectorAll(fold.rows)].filter((row) => !row.closest("[data-ghost]") && row.checkVisibility())
        .map((row) => Number(getComputedStyle(row).opacity));
      seen.rows.push(rows.length > 0 ? Math.min(...rows) : -1);
      const copies = [...document.querySelectorAll("[data-ghost]")].map((copy) => Number(getComputedStyle(copy).opacity));
      seen.copies.push(copies.length > 0 ? Math.max(...copies) : -1);
      const arrow = document.querySelector(fold.arrow);
      if (arrow && getComputedStyle(arrow).transform !== "none") seen.turned = true;
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  }, fold);
}
const unfoldSeen = (page: Page) => page.evaluate(() => {
  const seen = (window as unknown as { unfoldSeen: { tops: number[]; rows: number[]; copies: number[]; turned: boolean; on: boolean } }).unfoldSeen;
  seen.on = false;
  return seen;
});

/** What stands under the fold glides from where it stood to where it rests:
 *  it starts where it was, never passes either end, is seen part way, and is
 *  not already at its end the first frame it has moved. */
function glides(tops: number[], to: number, where: string) {
  const from = tops[0];
  expect(Math.abs(to - from), `${where}: the fold moves what is under it`).toBeGreaterThan(10);
  const [low, high] = [Math.min(from, to), Math.max(from, to)];
  for (const top of tops) expect(top, `${where}: never past either end`).toBeGreaterThanOrEqual(low - 0.5);
  for (const top of tops) expect(top, `${where}: never past either end`).toBeLessThanOrEqual(high + 0.5);
  const first = tops.findIndex((top) => Math.abs(top - from) > 0.5);
  expect(first, `${where}: it moves`).toBeGreaterThan(0);
  expect(Math.abs(tops[first] - to), `${where}: the first frame it has moved is not already its end`).toBeGreaterThan(2);
  expect(tops.some((top) => Math.abs(top - from) > 2 && Math.abs(top - to) > 2), `${where}: it is seen part way`).toBe(true);
}

for (const [name, fold] of Object.entries(FOLDS)) {
  const what = name === "done" ? "the done steps" : "a run of changes";
  test(`${what} open with what is under them moving down and their rows coming in, and fold back the same way, by pointer and by key`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "phones are not supported");
    const cover = await openFolds(page);
    const toggle = cover.locator(fold.toggle).first();
    const under = cover.locator(fold.under).first();
    const rest = async () => (await under.boundingBox())!.y;

    // Opened by pointer.
    await watchMotion(page, fold.root);
    await watchUnfold(page, fold);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(cover.locator(fold.rows).first()).toBeVisible();
    await expect.poll(() => leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
    let seen = await unfoldSeen(page);
    glides(seen.tops, await rest(), "opening");
    expect(seen.copies.every((copy) => copy < 0), "opening: nothing leaves, so no copy").toBe(true);
    // The rows come in once what stood in their place has mostly made room.
    const opening = seen.tops.map((top, n) => ({ moved: Math.abs(top - seen.tops[0]) / Math.abs((seen.tops.at(-1) ?? top) - seen.tops[0]), rows: seen.rows[n] }));
    expect(opening.some(({ rows }) => rows > 0 && rows < 0.9), "opening: the rows fade in").toBe(true);
    for (const { moved, rows } of opening) if (rows > 0.1) expect(moved, "opening: no row reads over what still stands in its place").toBeGreaterThan(0.5);
    expect(seen.turned, "opening: the arrow turns").toBe(true);
    for (const prop of (await motionSeen(page)).props) expect(motionProps, `${prop} never animates`).toContain(prop);

    // Folded by Enter, the focus staying on the toggle.
    await toggle.focus();
    await watchMotion(page, fold.root);
    await watchUnfold(page, fold);
    await page.keyboard.press("Enter");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(toggle).toBeFocused();
    await expect.poll(() => leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
    seen = await unfoldSeen(page);
    glides(seen.tops, await rest(), "folding");
    expect(Math.max(...seen.copies), "folding: the rows play out as a copy").toBeGreaterThan(0.5);
    // The copy is all but gone before what was under it rises into its place.
    seen.tops.forEach((top, n) => {
      if (Math.abs(top - seen.tops[0]) > 3) expect(seen.copies[n], "folding: nothing rises under a copy still readable").toBeLessThan(0.1);
    });
    expect(seen.turned, "folding: the arrow turns").toBe(true);
    expect((await motionSeen(page)).ghosts, "folding: one copy").toBe(1);

    // Opened by Space: the same fold.
    await watchUnfold(page, fold);
    await page.keyboard.press("Space");
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(toggle).toBeFocused();
    await expect.poll(() => leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
    glides((await unfoldSeen(page)).tops, await rest(), "opening by key");
  });

  test(`${what}: a second press while the first fold plays lands in its end at once`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "phones are not supported");
    const cover = await openFolds(page);
    await slowMotion(page, 5);
    const pressed = await page.evaluate(async (fold) => {
      const root = document.querySelector(fold.root)!;
      const toggle = document.querySelector<HTMLElement>(fold.toggle)!;
      const playing = () => root.getAnimations({ subtree: true }).filter((one) => !(one instanceof CSSTransition)).length;
      // motion starts what it plays once the press's own work is done, before
      // the page is drawn: a task later, all of it is under way.
      const settled = () => new Promise((resolve) => setTimeout(resolve));
      toggle.click();
      await settled();
      const first = playing();
      toggle.click();
      await settled();
      return {
        first,
        playing: playing(),
        copies: document.querySelectorAll("[data-ghost]").length,
        expanded: toggle.getAttribute("aria-expanded"),
        rows: [...document.querySelectorAll(fold.rows)].filter((row) => row.checkVisibility()).length,
        under: getComputedStyle(document.querySelector(fold.under)!).transform,
      };
    }, fold);
    expect(pressed.first, "the first press sets a fold playing").toBeGreaterThan(0);
    expect(pressed, "the second lands folded, with nothing left playing, no copy, nothing moved").toEqual({
      first: pressed.first, playing: 0, copies: 0, expanded: "false", rows: 0, under: "none",
    });
    await expect(cover.locator(fold.toggle).first()).toHaveAttribute("aria-expanded", "false");
    expect(await leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
  });

  test(`${what}: under reduced motion the fold that plays with motion is a cut to the same end, either way`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "phones are not supported");
    const cover = await openFolds(page);
    const toggle = cover.locator(fold.toggle).first();
    const press = () => page.evaluate(async (fold) => {
      const root = document.querySelector(fold.root)!;
      const toggle = document.querySelector<HTMLElement>(fold.toggle)!;
      toggle.click();
      // A frame later: under reduced motion every style change still passes
      // through a transition that ends at the next frame.
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return {
        playing: root.getAnimations({ subtree: true }).filter((one) => !(one instanceof CSSTransition)).length,
        copies: document.querySelectorAll("[data-ghost]").length,
        rows: [...document.querySelectorAll(fold.rows)].filter((row) => row.checkVisibility()).length,
        // How far under the toggle it is drawn, whatever the page's scroll.
        under: document.querySelector(fold.under)!.getBoundingClientRect().top - toggle.getBoundingClientRect().top,
      };
    }, fold);
    // With motion, opening plays.
    const moving = await press();
    expect(moving.playing, "with motion the fold plays").toBeGreaterThan(0);
    await expect.poll(() => leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
    const openRest = (await cover.locator(fold.under).first().boundingBox())!.y - (await toggle.boundingBox())!.y;
    await toggle.click();
    await expect.poll(() => leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);

    await page.emulateMedia({ reducedMotion: "reduce" });
    await watchMotion(page, fold.root);
    const opened = await press();
    expect(opened.playing, "opening plays nothing").toBe(0);
    expect(opened.rows, "the rows are there at once").toBe(moving.rows);
    expect(opened.under, "what is under them is in its place at once").toBeCloseTo(openRest, 0);
    const folded = await press();
    expect(folded).toMatchObject({ playing: 0, copies: 0, rows: 0 });
    await frames(page, 6);
    expect(await motionSeen(page)).toEqual({ props: [], scripted: false, ghosts: 0 });
    expect(await leftMoving(page, fold.root, `${fold.rows}, ${fold.under}`)).toEqual(still);
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
  });
}

test("a step ticked in Up next fades in its place while the rows under it close up, and leaves nothing moved", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
  const { stepWrites } = await installPipeline(page, [
    { ...cards[0], steps: [stepFixture({ id: 1011, text: "Ask for an intro", due: tomorrow })] },
    { ...cards[1], steps: [
      stepFixture({ id: 2021, text: "Email the recruiter", due: tomorrow }),
      stepFixture({ id: 2022, text: "Send the portfolio", due: tomorrow }),
    ] },
    cards[2],
  ]);
  await page.goto("/pipeline/up-next");
  const rows = page.locator(".app-upnext-item[data-kind='step']");
  await expect(rows).toHaveCount(3);
  const words = await rows.allInnerTexts();
  const first = words.findIndex((text) => text.includes("Email the recruiter"));
  const under = rows.nth(first + 1);
  await expect(under).toBeVisible();
  await under.evaluate((row) => {
    const seen = { moved: false, on: true };
    (window as unknown as { underSeen: typeof seen }).underSeen = seen;
    const tick = () => {
      if (row.isConnected && getComputedStyle(row).transform !== "none") seen.moved = true;
      if (seen.on) requestAnimationFrame(tick);
    };
    tick();
  });

  await watchMotion(page, ".app-upnext-list");
  await watchFold(page, ".app-upnext-list", ".app-upnext-day-name, .app-upnext-item");
  await page.getByRole("button", { name: msg("applications-upnext-done-label", { step: "Email the recruiter" }) }).click();
  await expect(rows).toHaveCount(2);
  await expect.poll(() => leftMoving(page, ".app-upnext-list", ".app-upnext-day-name, .app-upnext-item")).toEqual(still);
  const motion = await motionSeen(page);
  foldsClean(await foldSeen(page), "Up next");
  expect(motion.ghosts, "the ticked row plays out as a copy").toBe(1);
  for (const prop of motion.props) expect(motionProps, `${prop} never animates`).toContain(prop);
  expect(await page.evaluate(() => (window as unknown as { underSeen: { moved: boolean } }).underSeen.moved), "the row under it closes up by moving").toBe(true);
  await expect.poll(() => stepWrites).toEqual([{ 2021: { done: true } }]);
});

test("two rows ticked in Up next one after the other: the keyboard goes on to the row left between them, never to a fading copy", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
  const { stepWrites } = await installPipeline(page, [
    { ...cards[1], steps: [
      stepFixture({ id: 2021, text: "Email the recruiter", due: tomorrow }),
      stepFixture({ id: 2022, text: "Send the portfolio", due: tomorrow }),
      stepFixture({ id: 2023, text: "Book the reference call", due: tomorrow }),
    ] },
  ]);
  await page.goto("/pipeline/up-next");
  const rows = page.locator(".app-upnext-list .app-upnext-item[data-kind='step']:not(.app-row-ghosts *)");
  await expect(rows).toHaveCount(3);
  const [first, between, last] = await rows.allInnerTexts();
  const stepOf = (text: string) => ["Email the recruiter", "Send the portfolio", "Book the reference call"].find((step) => text.includes(step))!;
  const tick = (text: string) => page.getByRole("button", { name: msg("applications-upnext-done-label", { step: stepOf(text) }) });
  await slowMotion(page, 5);
  const firstTick = await centreOf(tick(first));
  const lastTick = await centreOf(tick(last));
  // What the pointer meets as the second press goes down.
  await page.evaluate(() => {
    const seen = { copies: -1, hit: "" };
    (window as unknown as { pressSeen: typeof seen }).pressSeen = seen;
    document.addEventListener("pointerdown", () => {
      seen.copies = document.querySelectorAll("[data-ghost]").length;
    });
    document.addEventListener("click", (event) => {
      seen.hit = (event.target as Element).closest("button")?.getAttribute("aria-label") ?? "";
    });
  });

  await page.mouse.click(firstTick.x, firstTick.y);
  await page.mouse.click(lastTick.x, lastTick.y);
  const press = await page.evaluate(() => (window as unknown as { pressSeen: { copies: number; hit: string } }).pressSeen);
  expect(press.copies, "the second press lands while the first row's copy plays").toBeGreaterThan(0);
  expect(press.hit, "and reaches the row's own tick through it").toBe(msg("applications-upnext-done-label", { step: stepOf(last) }));
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText(stepOf(between));
  const focused = page.locator(":focus");
  await expect(focused).toHaveCount(1);
  expect(await focused.evaluate((element) => element.closest(".app-row-ghosts") == null), "the focus is on a live row").toBe(true);
  expect(await focused.evaluate((element) => element.closest(".app-upnext-item")?.textContent ?? ""), "the one left between the two").toContain(stepOf(between));
  await expect.poll(() => stepWrites.length).toBe(2);
});

/** An application with `length` entries a day apart, newest now, whose move
 *  to Applied (event 201) is the entry 201 days back. */
async function installHistory(page: Page, length: number) {
  await installPipeline(page);
  const day = 86_400_000;
  const now = Date.now();
  const items = Array.from({ length }, (_, n) => n % 3 === 0
    ? { kind: "event", id: n, created_at: new Date(now - n * day).toISOString(), actor: "user", source: "app",
      event_type: "updated", from_stage: "networking", to_stage: n === 201 ? "applied" : "networking", changed: n === 201 ? ["stage"] : ["priority"] }
    : { kind: "comment", id: n, created_at: new Date(now - n * day).toISOString(), actor: "user", source: "app", body: `Note ${n}`, edited_at: null });
  await mockGet(page, "/api/applications/*/activity", (route) => route.fulfill({ json: { items } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({
    application: cards[0],
    stages_reached: [{ stage: "applied", at: new Date(now - 201 * day).toISOString() }],
  }) }));
}

test("a long history keeps its month in view while it scrolls, and a jump lands its entry in view with focus", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there a history this long does not draw in the time a test allows");
  // 300 entries a day apart, so the feed spans ten months.
  await installHistory(page, 300);
  await page.goto("/pipeline/101?tab=workspace");
  await expect(page.getByText("Note 299")).toBeAttached();

  // Scrolled deep into the feed, the divider of the month being read is the
  // one pinned at the top of the scroll, and nothing of the feed shows above it.
  await page.getByText("Note 100").scrollIntoViewIfNeeded();
  // A month's divider holds under the role's tabs.
  const top = await page.locator(".jd-tabs").evaluate((tabs) => tabs.getBoundingClientRect().bottom);
  const pinned = await page.locator(".app-feed-divider").evaluateAll((dividers, scrollTop) =>
    dividers.filter((divider) => Math.abs(divider.getBoundingClientRect().top - scrollTop) < 2).map((divider) => divider.textContent), top);
  expect(pinned, "one month's divider is held under the tabs").toHaveLength(1);

  await page.getByRole("button", { name: msg("applications-feed-jump-month", { month: pinned[0]! }) }).click();
  const menu = page.getByRole("dialog", { name: msg("applications-feed-jump-label") });
  await menu.getByRole("button", { name: new RegExp(msg("applications-feed-jump-applied")) }).click();

  const landed = page.locator('[data-feed~="event-201"]');
  await expect(landed).toBeFocused();
  await expect(landed).toBeInViewport();
  // It lands below its month's pinned divider, not under it.
  const [landedBox, dividerBox] = await Promise.all([
    landed.boundingBox(),
    landed.locator("xpath=ancestor::section[1]").locator(".app-feed-divider").boundingBox(),
  ]);
  expect(landedBox!.y).toBeGreaterThanOrEqual(dividerBox!.y + dividerBox!.height - 1);
});

test("under reduced motion a jump's ring holds still for a moment, then goes", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there a history this long does not draw in the time a test allows");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await installHistory(page, 240);
  await page.clock.install();
  await page.goto("/pipeline/101?tab=workspace");
  const [, tail] = msg("applications-feed-jump-month", { month: "\u0000" }).split("\u0000");
  const dividers = page.getByRole("button", { name: new RegExp(`${tail.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`) });
  await expect(dividers.first()).toBeVisible();
  // The page's clock stops here, so only runFor moves the ring's timer.
  await page.clock.pauseAt(new Date(Date.now() + 60_000));
  await dividers.first().click();
  await page.getByRole("dialog", { name: msg("applications-feed-jump-label") })
    .getByRole("button", { name: new RegExp(msg("applications-feed-jump-applied")) }).click();

  const landed = page.locator('[data-feed~="event-201"]');
  await expect(landed).toBeFocused();
  // The ring's opacity, or 0 once it is gone.
  const ring = () => landed.evaluate((entry) => {
    const after = getComputedStyle(entry, "::after");
    return after.content === "none" ? 0 : Number(after.opacity);
  });
  expect(await ring(), "the ring is there on landing").toBe(1);
  await page.clock.runFor(2_000);
  expect(await ring(), "the ring holds still for two seconds").toBe(1);
  await page.clock.runFor(500);
  await expect.poll(ring).toBe(0);
  await expect(landed).toBeFocused();
});

test("Up next lists what is due by day, overdue first, and a row opens its application", async ({ page }) => {
  const day = 86_400_000;
  await installPipeline(page, [
    { ...cards[0], next_action: "Ask for an intro", next_action_due: new Date(Date.now() - 2 * day).toISOString() },
    { ...cards[1], next_interview: {
      id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: new Date(Date.now() + 5 * day).toISOString(), all_day: false,
      format: "video", link: null,
    } },
    cards[2],
  ]);
  await page.goto("/pipeline/board");
  await page.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }).click();
  await expect(page).toHaveURL(/\/pipeline\/up-next$/);

  const days = page.getByRole("region");
  await expect(days.first()).toHaveAccessibleName(msg("applications-upnext-overdue"));
  await expect(days.first().getByText("Ask for an intro")).toBeVisible();
  await expect(days.nth(1).getByText("Hiring manager call")).toBeVisible();

  // A day's heading is a date the person reads: title size, in its own case,
  // and the role under a step reads in the step's own ink.
  const look = await days.first().evaluate((day) => {
    const heading = getComputedStyle(day.querySelector("h2")!);
    return {
      size: heading.fontSize, title: heading.getPropertyValue("--app-type-title").trim(), transform: heading.textTransform,
      role: getComputedStyle(day.querySelector(".app-upnext-title")!).color,
      step: getComputedStyle(day.querySelector(".app-upnext-name")!).color,
    };
  });
  expect(look.size, "the day's heading is at title size").toBe(look.title);
  expect(look.transform, "in its own case").toBe("none");
  expect(look.role, "the role's name in the text's ink").toBe(look.step);

  await days.nth(1).getByRole("link").click();
  // From Up next a role opens on its Workspace, over Up next, and Back says so.
  await expect(page).toHaveURL(/\/company\/stripe\/job\/202\?tab=workspace$/);
  await expect(posting(page).getByRole("heading", { level: 1 })).toHaveText("Principal Engineering Manager");
  await expect(posting(page).getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-up-next") }) }))
    .toBeVisible();
});

test("Up next stands beside its month: a day says what is on it, and picking one brings it into view in Up next, marked", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 700 });
  // A fixed clock: the month and its days are the test's, whatever day it runs.
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  // A week of steps fills Up next past the window's foot, so a later day has
  // to be scrolled to.
  const filler = Array.from({ length: 7 }, (_, i) => applicationCardFixture({
    job_id: 600 + i, pursuit_id: 60 + i, stage: "researching", title: `Role ${i + 1}`, company: "notion",
    next_action: `Step ${i + 1}`, next_action_due: new Date(2026, 10, 8 + i, 23, 59).toISOString(),
  }));
  const intro = applicationCardFixture({
    job_id: 101, title: "Staff Product Manager, API", company: "openai",
    next_action: "Ask for an intro", next_action_due: new Date(2026, 10, 7, 23, 59).toISOString(),
  });
  await installPipeline(page, [
    intro,
    { ...cards[1], next_interview: {
      id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: new Date(2026, 10, 20, 14, 0).toISOString(), all_day: false,
      format: "video", link: null,
    } },
    cards[2],
    ...filler,
  ]);
  // The month's read, with a round already held: that one is the month's
  // alone, since Up next lists what is ahead.
  await mockGet(page, "/api/applications/calendar**", (route) => route.fulfill({ json: { items: [
    {
      kind: "interview", job_id: 202, at: new Date(2026, 10, 2, 15, 0).toISOString(), interview_id: 3,
      label: "Recruiter screen", all_day: false, format: "video", outcome: "passed",
    },
    // Each open step as the server sends it, by the id its card lists.
    ...[intro, ...filler].map((card) => ({
      kind: "step", job_id: card.job_id, at: card.steps[0].due, step: card.steps[0].text, step_id: card.steps[0].id,
    })),
    {
      kind: "interview", job_id: 202, at: new Date(2026, 10, 20, 14, 0).toISOString(), interview_id: 5,
      label: "Hiring manager call", all_day: false, format: "video", outcome: null,
    },
  ] } }));
  await page.goto("/pipeline/up-next");

  const month = page.getByRole("region", { name: msg("applications-month-label") });
  await expect(month.getByRole("heading", { level: 2 })).toHaveText(/November 2026/i);
  const target = month.getByRole("button", { name: `Fri, Nov 20: ${msg("applications-month-interviews", { count: 1 })}` });
  await expect(target).toBeVisible();
  await expect(month.getByRole("button", { name: `Sat, Nov 7: ${msg("applications-month-steps", { count: 1 })}` })).toBeVisible();
  await expect(month.getByRole("button", { name: /^Wed, Nov 4/ })).toHaveAttribute("aria-current", "date");

  // The month takes the right side the list left empty, level with it.
  const list = page.getByRole("region", { name: "Sat, Nov 7" });
  const [listBox, monthBox] = [await list.boundingBox(), await month.boundingBox()];
  expect(monthBox!.x, "the month stands right of the list").toBeGreaterThan(listBox!.x + listBox!.width);
  expect(monthBox!.x + monthBox!.width, "and inside the window").toBeLessThanOrEqual(1440);
  expect(await page.evaluate(() => document.documentElement.scrollWidth), "the page never widens").toBeLessThanOrEqual(1440);

  const day = page.locator("section.app-upnext-day").filter({ hasText: "Hiring manager call" });
  const row = day.locator(".app-upnext-item");
  await expect(day, "the day starts below the window").not.toBeInViewport();
  await target.click();
  await expect(target).toHaveAttribute("aria-pressed", "true");
  // The picked day and today are circles, as in the interview form: the
  // ring round today is the circle itself, and a day's marks stay inside it.
  for (const button of [target, month.getByRole("button", { name: /^Wed, Nov 4/ })]) {
    const shape = await button.evaluate((el) => {
      const box = el.getBoundingClientRect();
      const num = el.querySelector(".app-month-num")!.getBoundingClientRect();
      const marks = [...el.querySelectorAll(".app-month-mark")].map((mark) => mark.getBoundingClientRect());
      return {
        width: box.width, height: box.height, radius: parseFloat(getComputedStyle(el).borderTopLeftRadius),
        ring: Math.abs(num.width - box.width) <= 2 && Math.abs(num.height - box.height) <= 2,
        marks: marks.length,
        inside: marks.every((mark) => mark.top >= box.top && mark.bottom <= box.bottom && mark.left >= box.left && mark.right <= box.right),
      };
    });
    expect(Math.abs(shape.width - shape.height), "as tall as it is wide").toBeLessThanOrEqual(0.5);
    expect(shape.radius, "and round").toBeGreaterThanOrEqual(shape.width / 2);
    expect(shape.ring, "the number's ring is the circle").toBe(true);
    expect(shape.inside, "its marks inside it").toBe(true);
  }
  await expect(day).toBeInViewport();
  await expect(row).toHaveAttribute("data-picked", "true");
  await expect(page.locator(".app-upnext-item[data-picked]")).toHaveCount(1);
  // Marked with the chosen wash, as a picked day in the grid is.
  expect(await row.evaluate((el) => getComputedStyle(el).backgroundColor)).not.toBe("rgba(0, 0, 0, 0)");
  // Up next answers the day, so the grid lists nothing under it.
  await expect(month.getByRole("heading", { level: 3 })).toHaveCount(0);
  // The month stays beside the list while it scrolls.
  await expect(target).toBeInViewport();

  // A past round is the month's alone: it is listed under the grid, with its outcome.
  await month.getByRole("button", { name: /^Mon, Nov 2: / }).click();
  await expect(page.locator(".app-upnext-item[data-picked]")).toHaveCount(0);
  await expect(month.getByText(msg("applications-upnext-interview", { label: "Recruiter screen" }))).toBeVisible();
  await expect(month.getByText(msg("applications-interview-outcome-passed"))).toBeVisible();
  await month.getByRole("link", { name: /Principal Engineering Manager/ }).click();
  await expect(page).toHaveURL(/\/job\/202\?tab=workspace$/);
});

test("the month pages to the next one with its own read, and a filter leaves the same roles out of it", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  await installPipeline(page, [
    { ...cards[0], next_action: "Ask for an intro", next_action_due: new Date(2026, 11, 3, 23, 59).toISOString() },
    { ...cards[1], next_interview: {
      id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: new Date(2026, 11, 8, 14, 0).toISOString(), all_day: false,
      format: "video", link: null,
    } },
    cards[2],
  ]);
  const spans: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/applications/calendar") spans.push(url.searchParams.get("start")!);
  });
  await page.goto("/pipeline/up-next");
  const month = page.getByRole("region", { name: msg("applications-month-label") });
  await expect(month.getByRole("button", { name: /^Wed, Nov 4/ })).toBeVisible();

  await month.getByRole("button", { name: msg("applications-month-next") }).click();
  await expect(month.getByRole("heading", { level: 2 })).toHaveText(/December 2026/i);
  await expect(month.getByRole("button", { name: `Tue, Dec 8: ${msg("applications-month-interviews", { count: 1 })}` })).toBeVisible();
  // Each month reads its own grid: November's from 26 October, December's from 30 November.
  await expect.poll(() => [...new Set(spans.map((at) => new Date(at).getDate()))]).toEqual([26, 30]);

  // The search narrows the month as it narrows the list: only Stripe's round stays.
  await page.getByRole("searchbox").fill("stripe");
  await expect(month.getByRole("button", { name: "Thu, Dec 3", exact: true })).toBeVisible();
  await expect(month.getByRole("button", { name: `Tue, Dec 8: ${msg("applications-month-interviews", { count: 1 })}` })).toBeVisible();
});

/** Whether a field's edge is the danger colour of the surface it sits on. */
const dangerEdge = (field: Locator) => field.evaluate((el) => {
  const probe = document.createElement("span");
  probe.style.color = "var(--app-danger)";
  el.parentElement!.appendChild(probe);
  const danger = getComputedStyle(probe).color;
  probe.remove();
  return getComputedStyle(el).borderTopColor === danger;
});

test("moving into Interviewing asks when the interview is, and records it with the move", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: there the form's Save does not land");
  // A fixed clock: the month the form opens on is the test's.
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const { stageWrites, interviews } = await installPipeline(page);
  await page.goto("/pipeline/board");

  await menuButton(page, "Principal Engineering Manager").click();
  await menu(page, "Principal Engineering Manager").getByRole("button", { name: "Interviewing" }).click();
  const dialog = page.getByRole("dialog", { name: msg("applications-interview-title") });
  await expect(dialog).toBeVisible();
  expect(stageWrites).toEqual([]);

  await dialog.getByRole("button", { name: "Thu, Nov 12", exact: true }).click();
  // Only the picked day wears a circle; today, the 4th, is marked by its
  // number alone, so the month never looks as if two days were picked.
  // Polled: the picked day's wash fades in.
  await expect.poll(() => dialog.locator(".app-month-day").evaluateAll((days) => days
    .filter((day) => [day, day.querySelector(".app-month-num")!].some((part) => {
      const style = getComputedStyle(part);
      const clear = (colour: string) => colour === "transparent" || /rgba\(.*,\s*0\)$/.test(colour);
      return !clear(style.backgroundColor) || !clear(style.borderTopColor);
    }))
    .map((day) => day.getAttribute("aria-label")))).toEqual(["Thu, Nov 12"]);
  const today = dialog.locator('.app-month-day[aria-current="date"] .app-month-num');
  await expect(today).toHaveText("4");
  await expect(today).toHaveCSS("text-decoration-line", "underline");

  // A time it cannot read and a link with no scheme hold the move, and each
  // field's own edge says which: the form's field style does not hide it.
  const save = dialog.getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) });
  const time = dialog.getByLabel(msg("applications-interview-time"), { exact: true });
  await time.fill("25:00");
  await dialog.getByRole("button", { name: msg("applications-interview-format-video"), exact: true }).click();
  const link = dialog.getByLabel(msg("applications-interview-link"), { exact: true });
  await link.fill("meet.google.com/abc-defg-hij");
  await save.click();
  await expect(dialog.getByText(msg("applications-interview-link-invalid"))).toBeVisible();
  for (const field of [time, link]) {
    await expect(field).toHaveAttribute("aria-invalid", "true");
    await expect.poll(() => dangerEdge(field)).toBe(true);
  }
  expect(stageWrites).toEqual([]);
  expect(interviews).toEqual([]);
  await link.fill("https://meet.google.com/abc-defg-hij");

  const times = dialog.getByRole("group", { name: msg("applications-interview-times") });
  await times.getByRole("button", { name: "2:00 PM", exact: true }).click();
  await expect(dialog.locator(".app-interview-summary")).toHaveText("Thu, Nov 12 · 2:00 PM");
  await save.click();

  await expect(column(page, "Interviewing").getByText("Principal Engineering Manager")).toBeVisible();
  await expect.poll(() => interviews.length).toBe(1);
  expect(stageWrites).toEqual([{ jobId: 202, stage: "interviewing" }]);
  expect(interviews[0]).toMatchObject({
    label: msg("applications-interview-default-label"),
    all_day: false,
    format: "video",
    link: "https://meet.google.com/abc-defg-hij",
  });
  const sent = new Date(interviews[0].scheduled_at!);
  expect([sent.getFullYear(), sent.getMonth(), sent.getDate(), sent.getHours()]).toEqual([2026, 10, 12, 14]);
});

test("the interview form fits the window: the times beside the month on a laptop, under it on a phone, and Save always in view", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported: on the phone device the form's opening never settles");
  // A running clock, set in November so the form opens on November's six
  // weeks: a fixed one would hold the dialog's opening animation still.
  await page.clock.setSystemTime(new Date(2026, 10, 4, 10, 0));
  await installPipeline(page);
  const openForm = async () => {
    await page.goto("/pipeline/board");
    await menuButton(page, "Principal Engineering Manager").click();
    await menu(page, "Principal Engineering Manager").getByRole("button", { name: "Interviewing" }).click();
    const dialog = page.getByRole("dialog", { name: msg("applications-interview-title") });
    await expect(dialog).toBeVisible();
    // It opens with a small scale-in: measure once it has settled.
    await expect.poll(() => dialog.evaluate((el) => el.getAnimations().every((one) => one.playState === "finished"))).toBe(true);
    return dialog;
  };
  // The 15% zoom leaves edges on fractions of a pixel, and WebKit reports a
  // button flush with the window as 0.9999 inside it.
  const inView = (target: Locator) => expect(target).toBeInViewport({ ratio: 0.99 });
  const parts = (dialog: Locator) => ({
    month: dialog.locator(".app-month-grid"),
    times: dialog.getByRole("group", { name: msg("applications-interview-times") }),
    save: dialog.getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) }),
  });

  // A laptop: the form drawn 15% larger, whole in view, the times as tall as the month beside it.
  await page.setViewportSize({ width: 1440, height: 900 });
  let dialog = await openForm();
  let { month, times, save } = parts(dialog);
  const box = (await dialog.boundingBox())!;
  expect(box.width, "the dialog's width, 560 drawn 15% larger").toBeCloseTo(644, 0);
  const [monthBox, timesBox] = [(await month.boundingBox())!, (await times.boundingBox())!];
  expect(timesBox.x, "the times stand right of the month").toBeGreaterThan(monthBox.x + monthBox.width);
  expect(timesBox.y + timesBox.height, "and end with it").toBeLessThanOrEqual(monthBox.y + monthBox.height + 2);
  await inView(save);
  expect(box.y + box.height, "nothing to scroll to reach Save").toBeLessThanOrEqual(900);

  // One shape per kind: a day is a circle, the plus a chip as tall as the
  // rounds beside it, and the time's label shares a line with the month's name.
  const day = (await dialog.locator(".app-month-day").first().boundingBox())!;
  expect(day.width, "a day is as wide as it is tall").toBeCloseTo(day.height, 0);
  const rounds = dialog.getByRole("group", { name: msg("applications-interview-round") });
  const chip = (await rounds.getByRole("button", { name: msg("applications-interview-round-final") }).boundingBox())!;
  const plus = (await rounds.getByRole("button", { name: msg("applications-interview-round-add") }).boundingBox())!;
  expect(plus.height, "the plus is as tall as a chip").toBeCloseTo(chip.height, 0);
  expect(plus.width, "and round").toBeCloseTo(plus.height, 0);
  const centre = (b: { y: number; height: number }) => b.y + b.height / 2;
  const monthName = (await dialog.locator(".app-daypicker-title").boundingBox())!;
  const timeLabel = (await dialog.getByText(msg("applications-interview-time"), { exact: true }).boundingBox())!;
  expect(Math.abs(centre(timeLabel) - centre(monthName)), "the time's label is level with the month's name").toBeLessThanOrEqual(2);

  // Paging the months moves nothing: a month of four or five weeks takes as
  // much room as one of six. A year of pages always holds both kinds, whatever
  // month the real clock opens on.
  const heightOf = async () => (await month.boundingBox())!.height;
  const opening = await heightOf();
  const title = dialog.locator(".app-daypicker-title");
  for (let step = 1; step <= 12; step++) {
    const shown = await title.textContent();
    await dialog.getByRole("button", { name: msg("applications-month-next") }).click();
    await expect(title).not.toHaveText(shown ?? "");
    expect(await heightOf(), `the grid ${step} months on`).toBe(opening);
    expect((await dialog.boundingBox())!.height, `the dialog's height ${step} months on`).toBe(box.height);
  }

  // A short window: the middle scrolls, the head and Save hold still.
  await page.setViewportSize({ width: 1280, height: 520 });
  ({ save } = parts(dialog));
  await inView(save);
  const body = dialog.locator(".app-interview-body");
  expect(await body.evaluate((el) => el.scrollHeight > el.clientHeight), "the middle scrolls").toBe(true);
  await body.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  await inView(save);
  await inView(dialog.locator(".app-interview-summary"));

  // A phone: the times under the month, nothing wider than the screen, Save in reach.
  await page.setViewportSize({ width: 375, height: 667 });
  dialog = await openForm();
  ({ month, times, save } = parts(dialog));
  const [phoneMonth, phoneTimes] = [(await month.boundingBox())!, (await times.boundingBox())!];
  expect(phoneTimes.y, "the times sit under the month").toBeGreaterThan(phoneMonth.y + phoneMonth.height);
  expect((await dialog.boundingBox())!.width, "the dialog keeps a margin").toBeLessThanOrEqual(375 - 32);
  expect(await page.evaluate(() => document.documentElement.scrollWidth), "the page never widens").toBeLessThanOrEqual(375);
  await inView(save);
});

test("a column hidden from its menu takes no room, stays hidden after a reload, and comes back from Columns", async ({ page }) => {
  await installPipeline(page);
  await page.goto("/pipeline/board");
  const closedName = msg("applications-column-closed");

  await page.getByRole("button", { name: msg("applications-column-menu", { column: closedName }) }).click();
  await page.getByRole("button", { name: msg("applications-column-hide") }).click();
  await expect(column(page, closedName)).toHaveCount(0);
  // Nothing stands in for it: Decided is now the board's last column.
  await expect(page.locator(".app-board > :last-child")).toHaveAttribute("aria-labelledby", "app-column-decided");

  await page.reload();
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();
  await expect(page.getByText("Head of Platform")).toHaveCount(0);
  const columns = page.getByRole("button", { name: msg("applications-columns-hidden", { count: 1 }) });
  await columns.click();
  await page.getByRole("dialog", { name: msg("applications-columns") })
    .getByRole("checkbox", { name: new RegExp(`^${closedName}`) }).check();
  await expect(column(page, closedName).getByText("Head of Platform")).toBeVisible();
});

/** Where the shown columns sit against the board's scroller. */
async function columnFit(page: Page) {
  return page.evaluate(() => {
    const scroller = document.querySelector(".app-board-scroll")!;
    const box = scroller.getBoundingClientRect();
    const columns = [...document.querySelectorAll(".app-column")].map((one) => one.getBoundingClientRect());
    return {
      startGap: columns[0].left - box.left,
      endGap: box.right - columns[columns.length - 1].right,
      widths: columns.map((one) => one.width),
      scrolls: scroller.scrollWidth > scroller.clientWidth + 1,
    };
  });
}

test("the columns shown share the board's width, and never shrink below their floor", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "a desktop layout: the phone width is the floor case, checked below at 1280");
  await installPipeline(page);
  await page.setViewportSize({ width: 2000, height: 1000 });
  await viewChoices(page, { "pipeline.board-hidden": ["decided", "closed"] });
  await page.goto("/pipeline/board");
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();

  // Five columns at 2000px: they run from the board's left edge to its right
  // one, all the same width, wider than the floor, with nothing left over.
  const five = await columnFit(page);
  expect(five.widths).toHaveLength(5);
  expect(Math.abs(five.startGap)).toBeLessThanOrEqual(1);
  expect(Math.abs(five.endGap)).toBeLessThanOrEqual(1);
  expect(Math.max(...five.widths) - Math.min(...five.widths)).toBeLessThanOrEqual(1);
  expect(Math.min(...five.widths)).toBeGreaterThan(300);
  expect(five.scrolls).toBe(false);

  // Showing a column back takes its share from the others.
  await page.getByRole("button", { name: msg("applications-columns-hidden", { count: 2 }) }).click();
  await page.getByRole("dialog", { name: msg("applications-columns") })
    .getByRole("checkbox", { name: msg("applications-column-decided") }).check();
  await page.keyboard.press("Escape");
  const six = await columnFit(page);
  expect(six.widths).toHaveLength(6);
  expect(Math.abs(six.endGap)).toBeLessThanOrEqual(1);
  expect(Math.max(...six.widths)).toBeLessThan(Math.min(...five.widths));

  // Every column at 1280px: the floor holds and the board scrolls instead.
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByRole("button", { name: msg("applications-columns-hidden", { count: 1 }) }).click();
  await page.getByRole("button", { name: msg("applications-columns-show-all") }).click();
  await page.keyboard.press("Escape");
  const seven = await columnFit(page);
  expect(seven.widths).toHaveLength(7);
  expect(seven.widths.every((width) => Math.round(width) === 252)).toBe(true);
  expect(seven.scrolls).toBe(true);
});

test("a filter lives in the address: it survives opening a card and coming back, and / goes to the search", async ({ page }) => {
  await installPipeline(page);
  await page.goto("/pipeline/board");
  await expect(column(page, "Considering").getByText("Staff Product Manager, API")).toBeVisible();

  await page.getByRole("button", { name: msg("shared-filters") }).click();
  await page.getByRole("dialog", { name: msg("applications-filter-menu") })
    .getByRole("checkbox", { name: new RegExp(`^${msg("applications-quick-needs-next")}`) }).click();
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(/\/pipeline\/board\?only=needs_next$/);
  await expect(page.getByText("Staff Product Manager, API")).toHaveCount(0);
  await expect(column(page, "Applied").getByText(msg("applications-column-count-of", { count: 1, total: 1 }))).toBeVisible();

  await page.getByText("Principal Engineering Manager").click();
  await expect(page).toHaveURL(/\/job\/202\?tab=workspace$/);
  await page.goBack();
  await expect(page).toHaveURL(/only=needs_next/);
  await expect(page.getByText("Staff Product Manager, API")).toHaveCount(0);

  await page.getByRole("button", { name: msg("applications-filter-highlight-instead") }).click();
  await expect(page.locator(".app-tile", { hasText: "Staff Product Manager, API" })).toHaveAttribute("data-match", "false");
  await expect(page.locator(".app-tile", { hasText: "Principal Engineering Manager" })).toHaveAttribute("data-match", "true");

  await page.locator("body").press("/");
  await expect(page.getByRole("searchbox", { name: msg("applications-search-label") })).toBeFocused();
});

test("switching between List, Board and Up next keeps the header still and reads the pipeline once", async ({ page }) => {
  await installPipeline(page);
  // A slow read: a tab switch that rebuilt the screen would wait on it with
  // the counts line missing, and the tabs would sit higher until it landed.
  const reads = watchReads(page, "GET", "/api/applications");
  await mockGet(page, "/api/applications", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.fallback();
  });
  await page.goto("/pipeline/list");
  await expect(page.getByRole("link", { name: "Staff Product Manager, API" })).toBeVisible();
  const tabs = page.getByRole("tablist", { name: msg("applications-tabs-label") });
  const resting = (await tabs.boundingBox())!.y;
  const started = reads.started;

  for (const name of [msg("shell-tab-pipeline-board"), msg("shell-tab-pipeline-up-next"), msg("shell-tab-pipeline-list")]) {
    await page.evaluate(() => {
      const w = window as unknown as { tops: number[]; sampler: number };
      w.tops = [];
      w.sampler = window.setInterval(() => {
        const list = document.querySelector('[role="tablist"]');
        w.tops.push(list ? list.getBoundingClientRect().top : -1);
      }, 4);
    });
    await page.getByRole("tab", { name }).click();
    await expect(page.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
    await frames(page, 36);
    const tops = await page.evaluate(() => {
      const w = window as unknown as { tops: number[]; sampler: number };
      window.clearInterval(w.sampler);
      return [...new Set(w.tops.map(Math.round))];
    });
    expect(tops, `the tabs moved while ${name} opened`).toEqual([Math.round(resting)]);
  }
  expect(reads.started, "a tab switch reads the pipeline again").toBe(started);
  expect(reads.answered).toBe(1);
});

test("the Pipeline's views and their tools share one row at the page's top, and the content starts right under it", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "On a phone the views keep a line of their own above the tools.");
  await installPipeline(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  for (const [view, content] of [["board", ".app-board"], ["list", ".app-list-host"], ["up-next", ".app-upnext-split"]] as const) {
    await page.goto(`/pipeline/${view}`);
    await expect(page.locator(content)).toBeVisible();
    const seen = await page.evaluate((content) => {
      const middle = (selector: string) => {
        const box = document.querySelector(selector)!.getBoundingClientRect();
        return Math.round(box.top + box.height / 2);
      };
      const top = (selector: string) => Math.round(document.querySelector(selector)!.getBoundingClientRect().top);
      return {
        tab: middle('[role="tab"][aria-selected="true"]'),
        search: middle(".app-pipeline-search"),
        tools: middle(".app-pipeline-tools"),
        row: top(".app-pipeline-toolbar") - top("main"),
        content: top(content) - top("main"),
      };
    }, content);
    expect([seen.search, seen.tools], `${view}: the views and the tools share one centre line`).toEqual([seen.tab, seen.tab]);
    expect(seen.row, `${view}: nothing stands above the row`).toBe(0);
    expect(seen.content, `${view}: the content starts within 100px of the page's top`).toBeLessThan(100);
  }
});

/** What a plain message says in Spanish, read from the Spanish catalog by
 *  its key: `msg` resolves English alone. For a message that is its words
 *  and nothing else (no term, no variable, no variant). */
const spanish = (key: MessageKey): string => {
  const catalog = readFileSync(new URL("../../src/copy/es/shell.ftl", import.meta.url), "utf8");
  const line = catalog.split("\n").find((one) => one.startsWith(`${key} = `));
  if (!line) throw new Error(`no Spanish message ${key} in shell.ftl`);
  const words = line.slice(key.length + 3).trim();
  if (/[{]/.test(words)) throw new Error(`${key} is not plain words in Spanish`);
  return words;
};

test("the row stays one line where the views' names are long, in a window as narrow as a desktop's gets", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "On a phone the views keep a line of their own above the tools.");
  await installPipeline(page);
  // Spanish names the views at greater length than English does.
  await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language: "es", region: null } }));
  for (const width of [1100, 900]) {
    await page.setViewportSize({ width, height: 700 });
    await page.goto("/pipeline/board");
    await expect(page.locator("html")).toHaveAttribute("lang", "es");
    await expect(page.getByRole("tab", { selected: true })).toHaveText(spanish("shell-tab-pipeline-board"));
    const lines = await page.evaluate(() => [".app-tabbar", ".app-pipeline-search", ".app-pipeline-tools"].map((selector) => {
      const box = document.querySelector(selector)!.getBoundingClientRect();
      return Math.round(box.top + box.height / 2);
    }));
    expect(new Set(lines).size, `${width} wide: the views, the search and the menus share one line (${lines.join(", ")})`).toBe(1);
    const [search, tools] = [(await page.locator(".app-pipeline-search").boundingBox())!, (await page.locator(".app-pipeline-tools").boundingBox())!];
    expect(search.width, `${width} wide: the search keeps room to type in`).toBeGreaterThanOrEqual(120);
    expect(tools.x + tools.width, `${width} wide: nothing runs past the row`).toBeLessThanOrEqual(width);
  }
});

test("a filter takes a line under the row and moves nothing in it, and a word typed fast keeps every letter", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "One desktop geometry is the claim.");
  await installPipeline(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/board");
  const tab = page.getByRole("tab", { name: msg("shell-tab-pipeline-board") });
  const search = page.getByRole("searchbox", { name: msg("applications-search-label") });
  await expect(search).toBeVisible();
  // The views stay where they are and the tools keep their line; along it the
  // search gives room to the two ways out that come beside it.
  const place = async () => {
    const [views, field] = [(await tab.boundingBox())!, (await page.locator(".app-pipeline-search").boundingBox())!];
    return [Math.round(views.x), Math.round(views.y), Math.round(field.y), Math.round(field.height)];
  };
  const resting = await place();

  await page.getByRole("button", { name: msg("shared-filters") }).click();
  await page.getByRole("dialog", { name: msg("applications-filter-menu") })
    .getByRole("checkbox", { name: new RegExp(`^${msg("applications-quick-needs-next")}`) }).click();
  await page.keyboard.press("Escape");
  const chip = page.getByRole("button", { name: msg("applications-filter-remove", { filter: msg("applications-quick-needs-next") }) });
  await expect(chip).toBeVisible();
  expect((await chip.boundingBox())!.y, "the chip stands under the row").toBeGreaterThan((await tab.boundingBox())!.y + (await tab.boundingBox())!.height);
  expect(await place(), "the row moved when the filter came").toEqual(resting);

  // No pause between keys: each arrives before the address has taken the one before.
  await search.pressSequentially("principal");
  await expect(search).toHaveValue("principal");
  await expect(page).toHaveURL(/[?&]q=principal(&|$)/);
  await expect(search, "the address catching up does not rewind the field").toHaveValue("principal");
});

test("Up next scrolls under the row, which stays at the page's top with its views", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Below 860 the row does not dock.");
  const steps = Array.from({ length: 14 }, (_, index) => applicationCardFixture({
    job_id: 700 + index, pursuit_id: 70 + index, title: `Dated role ${index + 1}`, company: "openai", stage: "applied",
    next_action: `Step ${index + 1}`, next_action_due: new Date(Date.now() + (index + 1) * 86_400_000).toISOString(),
  }));
  await installPipeline(page, steps);
  await page.setViewportSize({ width: 1280, height: 520 });
  await page.goto("/pipeline/up-next");
  await expect(page.getByText("Step 1", { exact: true })).toBeVisible();
  const main = page.locator("main");
  const row = page.locator(".app-pipeline-toolbar");
  const top = Math.round((await main.boundingBox())!.y);
  await main.evaluate((node) => node.scrollTo({ top: 400 }));
  await expect.poll(() => main.evaluate((node) => node.scrollTop)).toBeGreaterThan(100);
  expect(Math.round((await row.boundingBox())!.y), "the row left the page's top").toBe(top);
  await expect(page.getByRole("tablist", { name: msg("applications-tabs-label") })).toBeInViewport();
  await expect(page.getByText("Step 1", { exact: true }), "the list scrolled under the row").not.toBeInViewport();
});

/** A control's opacity once any fade on it has landed. */
const seen = (control: Locator) => control.evaluate(async (el) => {
  getComputedStyle(el).opacity;
  await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
  return getComputedStyle(el).opacity;
});

test("the Board's lanes are open: a card is the only box, it comes forward under the pointer, and a card's and a lane's menu wait for the pointer or the keyboard", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Where nothing hovers the menus always show.");
  await installPipeline(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/board");
  const lane = column(page, "Applied");
  const tile = lane.locator(".app-tile").first();
  await expect(tile).toBeVisible();
  await page.mouse.move(0, 0);
  const box = (node: Locator) => node.evaluate((el) => {
    const style = getComputedStyle(el);
    return { fill: style.backgroundColor, edge: style.boxShadow, border: parseFloat(style.borderTopWidth) };
  });
  expect(await box(lane), "a lane has no fill and no edge at rest").toEqual({ fill: "rgba(0, 0, 0, 0)", edge: "none", border: 0 });
  expect((await box(tile)).border, "the card is the box").toBeGreaterThan(0);

  const menu = tile.locator(".app-tile-menu");
  const laneMenu = lane.locator(".app-column-menu");
  expect([await seen(menu), await seen(laneMenu)], "nothing to press on a card or a lane at rest").toEqual(["0", "0"]);
  /** The card's edge and shadow once any fade has landed, and where it stands. */
  const card = () => tile.evaluate(async (el) => {
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
    const style = getComputedStyle(el);
    const { x, y, width, height } = el.getBoundingClientRect();
    return { edge: style.borderTopColor, shadow: style.boxShadow, place: [x, y, width, height] };
  });
  const rest = await card();
  expect(rest.shadow, "a card at rest lies on the page").toBe("none");
  await tile.hover();
  await expect.poll(() => seen(menu), "under the pointer the card's menu shows").toBe("1");
  // The card comes forward: its edge firms and it lifts, in place, at its size.
  const forward = await card();
  expect(forward.edge, "its edge firms").not.toBe(rest.edge);
  expect(forward.shadow, "and it lifts off the page").not.toBe("none");
  expect(forward.place, "without moving or growing").toEqual(rest.place);
  // The pointer is on the card, not on its column: the lane stays plain and keeps its menu away.
  expect(await seen(laneMenu), "the lane's menu waits for its head").toBe("0");
  expect(await box(lane), "and the lane wears no mark").toEqual({ fill: "rgba(0, 0, 0, 0)", edge: "none", border: 0 });
  await lane.locator(".app-column-name").hover();
  await expect.poll(() => seen(laneMenu), "on the lane's head its menu shows").toBe("1");
  await expect.poll(() => card().then((now) => now.shadow), "and the card it left lies down again").toBe("none");
  await page.mouse.move(0, 0);
  await expect.poll(() => seen(menu)).toBe("0");
  await expect.poll(() => seen(laneMenu)).toBe("0");

  // The keyboard reaches it as it reaches any button, and it shows while it holds the focus.
  await menu.focus();
  await expect.poll(() => seen(menu), "focused, the menu shows").toBe("1");
  // Open, it stays while the pointer is elsewhere.
  await menu.click();
  await expect(menu).toHaveAttribute("aria-expanded", "true");
  await page.mouse.move(0, 0);
  await expect.poll(() => seen(menu), "open, it stays").toBe("1");
});

for (const theme of ["light", "dark"] as const) {
  test(`a card whose posting closed is drawn as an open card in its column, at rest, under the pointer and in focus, and says so in its row (${theme})`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "Where nothing hovers there is no pointer state to compare.");
    const pair = (id: number, stage: ApplicationCard["stage"], ended: ApplicationCard["ended_at_stage"]) => [
      applicationCardFixture({ job_id: id, pursuit_id: id, stage, ended_at_stage: ended, title: `Open role ${id}`, company: "stripe" }),
      applicationCardFixture({
        job_id: id + 1, pursuit_id: id + 1, stage, ended_at_stage: ended, title: `Closed role ${id + 1}`, company: "apple",
        posting_status: "closed",
      }),
    ];
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await installPipeline(page, [...pair(400, "offer", null), ...pair(500, "rejected", "offer")]);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/pipeline/board");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);

    /** What draws a card's frame, once any fade has landed. */
    const frame = (tile: Locator) => tile.evaluate(async (el) => {
      await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
      const style = getComputedStyle(el);
      return {
        border: ["top", "right", "bottom", "left"].map((side) =>
          ["width", "style", "color"].map((part) => style.getPropertyValue(`border-${side}-${part}`)).join(" ")),
        outline: `${style.outlineWidth} ${style.outlineStyle} ${style.outlineColor}`,
        shadow: style.boxShadow,
      };
    });
    const says = msg("applications-card-posting-closed");
    for (const [name, open, closed] of [
      [msg("taxonomy-stage-offer"), "Open role 400", "Closed role 401"],
      [msg("applications-column-closed"), "Open role 500", "Closed role 501"],
    ]) {
      const lane = column(page, name);
      const tileOf = (title: string) => lane.locator(".app-tile").filter({ hasText: title });
      await expect(tileOf(closed).getByText(says), `${name}: the closed card says so`).toBeVisible();
      await expect(tileOf(open).getByText(says), `${name}: the open card does not`).toHaveCount(0);
      await expect(tileOf(closed).locator('[data-signal="notice"] svg'), `${name}: with one glyph`).toHaveCount(1);

      await page.mouse.move(0, 0);
      const rest = await frame(tileOf(open));
      expect(await frame(tileOf(closed)), `${name}: the same frame at rest`).toEqual(rest);

      await tileOf(open).hover();
      const forward = await frame(tileOf(open));
      expect(forward.border, `${name}: the open card's edge firms under the pointer`).not.toEqual(rest.border);
      await tileOf(closed).hover();
      expect(await frame(tileOf(closed)), `${name}: the same frame under the pointer`).toEqual(forward);
      await page.mouse.move(0, 0);

      await tileOf(open).getByRole("link").focus();
      const focused = await frame(tileOf(open));
      await tileOf(closed).getByRole("link").focus();
      expect(await frame(tileOf(closed)), `${name}: the same frame with its title in focus`).toEqual(focused);
    }
  });
}

test("the pointer on a column's head marks the whole column, so the person sees which column its menu changes; on a card or in the lane under the cards it marks nothing", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Where nothing hovers the menus always show and no pointer marks a column.");
  await installPipeline(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/board");
  await expect(column(page, "Considering").locator(".app-tile").first()).toBeVisible();
  const names = ["Considering", "Researching", "Applied", "Offer", "Decided"];
  /** Which columns wear the mark once any fade has landed. */
  const marked = () => Promise.all(names.map((name) => column(page, name).evaluate(async (el) => {
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
    return getComputedStyle(el).boxShadow !== "none";
  }))).then((on) => names.filter((_, i) => on[i]));
  /** Which columns show a ring or a menu at this instant, before any fade lands. */
  const showing = () => Promise.all(names.map((name) => column(page, name).evaluate((el) => ({
    ring: getComputedStyle(el).boxShadow !== "none",
    menu: getComputedStyle(el.querySelector(".app-column-menu")!).opacity !== "0",
  })))).then((all) => names.filter((_, i) => all[i].ring || all[i].menu));
  const middle = async (node: Locator) => {
    const at = (await node.boundingBox())!;
    return { x: at.x + at.width / 2, y: at.y + at.height / 2 };
  };
  await page.mouse.move(0, 0);
  expect(await marked(), "at rest no column is marked").toEqual([]);

  // A card is the pointer's, not its column's.
  const card = await middle(column(page, "Considering").locator(".app-tile").first());
  await page.mouse.move(card.x, card.y);
  await expect.poll(() => seen(column(page, "Considering").locator(".app-tile-menu").first()), "the card answers").toBe("1");
  expect(await showing(), "a card under the pointer marks no column").toEqual([]);

  // Decided's menu stands at its far end; low in its empty lane the pointer is on nothing.
  const decided = column(page, "Decided");
  const decidedMenu = decided.locator(".app-column-menu");
  await decided.locator(".app-column-head").scrollIntoViewIfNeeded();
  const lane = (await decided.boundingBox())!;
  await page.mouse.move(lane.x + lane.width / 2, lane.y + lane.height - 24);
  await frames(page, 4);
  expect(await showing(), "the empty lane under the cards marks nothing").toEqual([]);

  // On its head, the column marks and brings its menu out.
  const decidedHead = await middle(decided.locator(".app-column-name"));
  await page.mouse.move(decidedHead.x, decidedHead.y);
  await expect.poll(() => seen(decidedMenu), "the pointer on the head brings its menu out").toBe("1");
  await expect.poll(marked, "and marks that column alone").toEqual(["Decided"]);
  // The mark is the one a drop gives a column, so the two read as one sign.
  const look = (el: Element) => { const style = getComputedStyle(el); return `${style.backgroundColor} ${style.boxShadow}`; };
  const hovered = await decided.evaluate(look);
  // On the menu itself, which stands in the head, the column stays marked.
  const menuAt = await middle(decidedMenu);
  await page.mouse.move(menuAt.x, menuAt.y);
  await expect.poll(marked).toEqual(["Decided"]);

  // One column at a time, at every moment: read the instant the pointer
  // crosses to the next head, before any fade lands, the column it left is already plain.
  const offer = column(page, "Offer");
  const offerHead = await middle(offer.locator(".app-column-name"));
  await page.mouse.move(offerHead.x, offerHead.y);
  expect(await showing(), "the column left goes at once, so two never show together").toEqual(["Offer"]);

  // Open, the menu keeps its column marked while the pointer is elsewhere,
  // and no other column marks under the pointer while it is open.
  await page.mouse.move(menuAt.x, menuAt.y);
  await decidedMenu.click();
  await expect(decidedMenu).toHaveAttribute("aria-expanded", "true");
  // Its one row is the menu: the row fills the glass to its 1px edge on every side.
  const glass = page.locator(".ui-popover-inner").filter({ has: page.locator(".ui-menu-item") });
  const inset = await glass.evaluate(async (el) => {
    await Promise.all(el.getAnimations().map((animation) => animation.finished.catch(() => {})));
    const outer = el.getBoundingClientRect();
    const row = el.querySelector(".ui-menu-item")!.getBoundingClientRect();
    return [row.left - outer.left, outer.right - row.right, row.top - outer.top, outer.bottom - row.bottom].map(Math.round);
  });
  expect(inset, "the menu's one row fills its glass").toEqual([1, 1, 1, 1]);
  await page.mouse.move(offerHead.x, offerHead.y);
  await expect.poll(marked, "open, the menu keeps its column marked, and only it").toEqual(["Decided"]);
  expect(await seen(offer.locator(".app-column-menu")), "and the head under the pointer shows no menu").toBe("0");

  // Closed by a press in the next lane, the menu keeps the focus, as a
  // pressed button does, yet its ⋯ goes: the lane under the pointer marks nothing.
  const offerLane = (await offer.boundingBox())!;
  await page.mouse.click(offerLane.x + offerLane.width / 2, offerLane.y + offerLane.height - 24);
  await expect(decidedMenu).toHaveAttribute("aria-expanded", "false");
  await expect.poll(marked, "the lane under the pointer marks nothing").toEqual([]);
  expect(await seen(decidedMenu), "the pressed menu does not stay out").toBe("0");
  await page.mouse.move(offerHead.x, offerHead.y);
  await expect.poll(marked, "its head marks it").toEqual(["Offer"]);
  await page.mouse.move(0, 0);
  await expect.poll(marked, "left, no column is marked").toEqual([]);

  // A card carried inside its own column leaves that column plain: under a drag only a drop marks.
  await column(page, "Considering").locator(".app-column-head").scrollIntoViewIfNeeded();
  const home = (await column(page, "Considering").boundingBox())!;
  await pressAndCarry(page, 101, home.x + home.width / 2, home.y + home.height - 40);
  await expect(page.locator(".app-board[data-dragging]")).toHaveCount(1);
  await expect.poll(marked, "the column a card leaves never marks").toEqual([]);
  // Carried on, the column it would land in wears the same mark the head gave Decided.
  const to = await middleOf(page, "Researching");
  await page.mouse.move(to.x, to.y, { steps: 8 });
  await expect(column(page, "Researching")).toHaveAttribute("data-drop-target", "");
  await expect.poll(() => column(page, "Researching").evaluate(look)).toBe(hovered);
  await page.mouse.up();
});

test("Up next asks a past interview once, with the three outcomes behind the question, and a row's calendar tool waits for the pointer or the keyboard", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Where nothing hovers the tools always show.");
  const soon = new Date(Date.now() + 3 * 86_400_000);
  soon.setHours(14, 0, 0, 0);
  const past = new Date(Date.now() - 2 * 86_400_000);
  past.setHours(14, 0, 0, 0);
  await installPipeline(page, [
    { ...cards[1], next_interview: { id: 41, position: 41, calendar_uid: "interview-41@roleband", label: "Hiring manager", scheduled_at: soon.toISOString(), all_day: false, format: "video", link: null } },
    applicationCardFixture({
      job_id: 808, pursuit_id: 80, stage: "interviewing", title: "Panel role", company: "openai",
      awaiting_outcome: { id: 42, position: 42, calendar_uid: "interview-42@roleband", label: "Panel", scheduled_at: past.toISOString(), all_day: false, format: null, link: null },
    }),
  ]);
  const outcomes: unknown[] = [];
  await mockApi(page, "PATCH", "/api/jobs/808/pursuit/interviews/42", async (route, request) => {
    outcomes.push(request.postDataJSON());
    await route.fulfill({ json: { interview: { id: 42, position: 42, calendar_uid: "interview-42@roleband", label: "Panel", scheduled_at: past.toISOString(), all_day: false, format: null, link: null,
      notes: null, outcome: "passed", prepared: [], created_at: past.toISOString(), updated_at: new Date().toISOString() } } });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/up-next");
  const row = (text: string) => page.locator(".app-upnext-item", { hasText: text });
  await expect(row("Panel role")).toBeVisible();
  await page.mouse.move(0, 0);

  // The group is named for what it holds, so the question is asked once, in its row.
  await expect(page.getByRole("heading", { name: msg("applications-upnext-outcome") })).toBeVisible();
  expect(msg("applications-upnext-outcome"), "the heading names the group; it does not ask the row's question again").not.toBe(msg("applications-ws-ask-outcome"));
  const ask = row("Panel role").getByRole("button", { name: msg("applications-ws-ask-outcome") });
  await expect(row("Panel role").getByRole("button")).toHaveCount(1);
  expect(await ask.evaluate((el) => getComputedStyle(el).borderTopColor), "a question, with no box at rest").toBe("rgba(0, 0, 0, 0)");

  // A coming interview's way to a calendar file is the row's own tool.
  const calendar = row("Hiring manager").getByRole("button", { name: msg("applications-interview-calendar-label", { label: "Hiring manager" }) });
  expect(await seen(calendar), "unseen at rest").toBe("0");
  await row("Hiring manager").hover();
  await expect.poll(() => seen(calendar), "under the pointer").toBe("1");
  await page.mouse.move(0, 0);
  await calendar.focus();
  await expect.poll(() => seen(calendar), "holding the focus").toBe("1");
  const [when, tool] = [(await row("Hiring manager").locator(".app-upnext-when").boundingBox())!, (await calendar.boundingBox())!];
  expect(tool.x + tool.width, "before the time, so every row's time ends on one edge").toBeLessThanOrEqual(when.x);

  await ask.click();
  const menu = page.getByRole("dialog", { name: msg("applications-upnext-outcome-label", { label: "Panel" }) });
  await expect(menu.getByRole("button")).toHaveText([
    msg("applications-interview-outcome-passed"),
    msg("applications-interview-outcome-not-passed"),
    msg("applications-interview-outcome-cancelled"),
  ]);
  await menu.getByRole("button", { name: msg("applications-interview-outcome-passed") }).click();
  await expect.poll(() => outcomes).toEqual([{ outcome: "passed" }]);
});

test("Considering's star waits with the row's other tools: every role here is starred, so it says nothing at rest", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Where nothing hovers every action shows.");
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/list");
  const row = listRow(page, "Staff Product Manager, API");
  await expect(row).toBeVisible();
  await page.mouse.move(0, 0);
  const star = row.locator(".star-btn");
  await expect(star).toHaveAttribute("aria-pressed", "true");
  expect(await seen(star), "unseen at rest").toBe("0");
  await row.hover();
  await expect.poll(() => seen(star), "under the pointer").toBe("1");
  await page.mouse.move(0, 0);
  await expect.poll(() => seen(star)).toBe("0");
  await star.focus();
  await expect.poll(() => seen(star), "holding the focus").toBe("1");
  // A role in compare keeps its mark at rest: that is state the row alone holds.
  await row.hover();
  const compare = row.getByRole("button", { name: msg("jobs-compare") });
  await compare.click();
  await page.mouse.move(0, 0);
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await expect.poll(() => seen(compare), "in compare, the mark stays").toBe("1");
  await expect.poll(() => seen(star)).toBe("0");
});

/** The returned mark on the row `row` matches, read while it shows: every
 *  layer that draws it (one per cell on a table row, the tools cell pinned
 *  over the rest among them) with the box it covers, which edges it draws,
 *  and whatever in the row wears an outline apart from the focused link. */
const rowMark = (page: Page, row: string) => page.locator(`${row}:has(a[data-returned])`).evaluate((row) => {
  const probe = document.createElement("span");
  probe.style.color = "var(--app-action)";
  document.body.append(probe);
  const action = getComputedStyle(probe).color;
  probe.remove();
  const parts = row instanceof HTMLTableRowElement ? [...row.cells].filter((cell) => !cell.classList.contains("app-list-margin")) : [row as HTMLElement];
  const own = row.getBoundingClientRect();
  return {
    row: { top: own.top, bottom: own.bottom },
    layers: parts.map((part) => {
      const layer = getComputedStyle(part, "::after");
      // A stand-in placed as the layer is, to read the box it covers.
      const stand = document.createElement("span");
      Object.assign(stand.style, { position: layer.position, top: layer.top, right: layer.right, bottom: layer.bottom, left: layer.left });
      part.append(stand);
      const box = stand.getBoundingClientRect();
      stand.remove();
      const edge = (side: "Top" | "Right" | "Bottom" | "Left") => layer.getPropertyValue(`border-${side.toLowerCase()}-style`) !== "none"
        && layer.getPropertyValue(`border-${side.toLowerCase()}-color`) === action && parseFloat(layer.getPropertyValue(`border-${side.toLowerCase()}-width`)) >= 2;
      return {
        pinned: part.classList.contains("app-list-actions"),
        drawn: layer.content !== "none" && layer.position === "absolute",
        top: edge("Top"), bottom: edge("Bottom"), left: edge("Left"), right: edge("Right"),
        box: { top: box.top, bottom: box.bottom, left: box.left, right: box.right },
        cell: part.getBoundingClientRect().toJSON() as DOMRect,
      };
    }),
    outlined: [row, ...row.querySelectorAll("*")].filter((el) => el !== document.activeElement && getComputedStyle(el).outlineStyle !== "none").length,
  };
});

/** Back by pointer to the row `row` matches: its link takes the focus with no
 *  ring, and the row's mark lies inside it, over the dividers above and under
 *  it and never beside them, one ring from its first cell to its last (the
 *  pinned tools cell's slice included), then fades a little over a second
 *  after the return. */
async function markedInside(page: Page, row: string) {
  const link = page.locator(`${row} a[data-returned]`);
  await expect(link).toBeFocused();
  expect(await link.evaluate((el) => el.matches(":focus-visible")), "a return by pointer lights no focus ring").toBe(false);
  const mark = await rowMark(page, row);
  expect(mark.outlined, "no outline draws the mark").toBe(0);
  expect(mark.layers.every((layer) => layer.drawn && layer.top && layer.bottom), "every cell carries its slice of the ring's top and bottom").toBe(true);
  expect(mark.layers[0].left, "the first cell closes the ring on the left").toBe(true);
  expect(mark.layers.at(-1)!.right, "the last closes it on the right").toBe(true);
  // A divider is 1 px: a list's row box ends at its own, a table row's at
  // the middle of each (the table's borders collapse).
  for (const layer of mark.layers) {
    expect(layer.box.top, "over the divider above").toBeLessThanOrEqual(mark.row.top - 0.5);
    expect(layer.box.top, "not outside it").toBeGreaterThanOrEqual(mark.row.top - 1);
    expect(layer.box.bottom, "over its own divider").toBeGreaterThanOrEqual(mark.row.bottom);
    expect(layer.box.bottom, "not under it").toBeLessThanOrEqual(mark.row.bottom + 0.5);
    expect(layer.box.left, "level with its cell").toBeCloseTo(layer.cell.left, 0);
    expect(layer.box.right, "level with its cell").toBeCloseTo(layer.cell.right, 0);
  }
  await returnShort(page);
  await expect(page.locator(`${row} a[data-returned]`)).toHaveCount(0);
}

/** Back by the keyboard to `host` (a card or a row): frame by frame for longer
 *  than a mark lasts, its link holds the focus and its ring, and nothing else
 *  draws a ring there: no mark's layer on it or its cells, no outline but the
 *  link's own. One ring, the focus ring. */
async function ringAlone(page: Page, host: string) {
  const seen = await page.evaluate((host) => new Promise<{ frames: number; marked: number; outlined: number; ringless: number }>((resolve) => {
    const seen = { frames: 0, marked: 0, outlined: 0, ringless: 0 };
    const from = performance.now();
    const element = document.querySelector(host)!;
    const tick = () => {
      const focused = document.activeElement;
      const parts = element instanceof HTMLTableRowElement ? [...element.cells] : [element];
      seen.frames += 1;
      if (element.querySelector("[data-returned]") || parts.some((part) => getComputedStyle(part, "::after").content !== "none")) seen.marked += 1;
      if ([element, ...element.querySelectorAll("*")].some((el) => el !== focused && getComputedStyle(el).outlineStyle !== "none")) seen.outlined += 1;
      if (!(focused && element.contains(focused) && focused.matches(":focus-visible"))) seen.ringless += 1;
      if (performance.now() - from < 1_500) requestAnimationFrame(tick);
      else resolve(seen);
    };
    tick();
  }), host);
  expect(seen.frames, "watched over the mark's whole time").toBeGreaterThan(10);
  expect(seen.marked, "no mark beside the focus ring").toBe(0);
  expect(seen.outlined, "no outline of its own").toBe(0);
  expect(seen.ringless, "the focus ring stays through and after").toBe(0);
}

test("back from a role to its List row: by pointer the row wears the mark inside its dividers, across the pinned tools; by the keyboard the focus ring alone", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/list");
  const title = "Group Product Manager";
  const open = async () => {
    await listRow(page, title).getByRole("link", { name: title }).click();
    await expect(posting(page)).toBeVisible();
  };
  await open();
  await watchReturn(page, ".app-list-row:has(a[data-returned])");
  await posting(page).getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-list") }) }).click();
  await expect(posting(page)).toHaveCount(0);
  const mark = await rowMark(page, ".app-list-row");
  expect(mark.layers.some((layer) => layer.pinned), "the pinned tools cell carries its own slice").toBe(true);
  await markedInside(page, ".app-list-row");

  await open();
  await page.keyboard.press("Escape");
  await expect(posting(page)).toHaveCount(0);
  await expect(listRow(page, title).getByRole("link", { name: title })).toBeFocused();
  await ringAlone(page, `.app-list-row:has(a[href*="/job/404"])`);
});

test("back from a role to its Up next row: by pointer the row wears the mark inside its dividers; by the keyboard the focus ring alone", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
  await installPipeline(page, [
    { ...cards[0], steps: [stepFixture({ id: 1011, text: "Ask for an intro", due: tomorrow })] },
    { ...cards[1], steps: [stepFixture({ id: 2021, text: "Email the recruiter", due: tomorrow })] },
    cards[2],
  ]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/up-next");
  const rows = page.locator(".app-upnext-item[data-kind='step']");
  await expect(rows).toHaveCount(2);
  const open = async () => {
    await rows.nth(1).getByRole("link").first().click();
    await expect(posting(page)).toBeVisible();
  };
  await open();
  await watchReturn(page, ".app-upnext-item:has(a[data-returned])");
  await posting(page).getByRole("button", { name: msg("role-job-detail-back-to", { view: msg("shell-tab-pipeline-up-next") }) }).click();
  await expect(posting(page)).toHaveCount(0);
  await markedInside(page, ".app-upnext-item");

  await open();
  await page.keyboard.press("Escape");
  await expect(posting(page)).toHaveCount(0);
  await expect(rows.nth(1).getByRole("link").first()).toBeFocused();
  await ringAlone(page, ".app-upnext-item:has(a:focus)");
});

test("back from a role to its Board card by the keyboard, the card shows the focus ring alone, no mark beside it", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "phones are not supported");
  await installPipeline(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/pipeline/board");
  const link = page.locator('.app-tile[data-job-id="202"] a[href]');
  await link.click();
  await expect(posting(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(posting(page)).toHaveCount(0);
  await expect(link, "focus lands on the card that was open").toBeFocused();
  await ringAlone(page, '.app-tile[data-job-id="202"]');
});

test("each tab keeps its own filter: the board's stays off Up next, and both come back as they were left", async ({ page }) => {
  await installPipeline(page, [
    { ...cards[0], next_action: "Ask for an intro", next_action_due: new Date(Date.now() - 2 * 86_400_000).toISOString() },
    cards[1],
    cards[2],
  ]);
  await page.goto("/pipeline/board?only=needs_next");
  await expect(page.getByText("Staff Product Manager, API")).toHaveCount(0);
  const search = page.getByRole("searchbox", { name: msg("applications-search-label") });

  await page.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }).click();
  await expect(page).toHaveURL(/\/pipeline\/up-next$/);
  await expect(search).toHaveValue("");
  await expect(page.getByRole("button", { name: msg("applications-filter-reset") })).toHaveCount(0);
  await expect(page.getByText("Ask for an intro")).toBeVisible();
  await search.fill("zzz");
  await expect(page.getByText(msg("applications-no-matches"))).toBeVisible();

  await page.getByRole("tab", { name: msg("shell-tab-pipeline-board") }).click();
  await expect(page).toHaveURL(/\/pipeline\/board\?only=needs_next$/);
  await expect(page.getByText("Staff Product Manager, API")).toHaveCount(0);

  await page.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }).click();
  await expect(page).toHaveURL(/\/pipeline\/up-next\?q=zzz$/);
  await expect(search).toHaveValue("zzz");

  // Back walks the tabs as they were, each with its own filter.
  await page.goBack();
  await expect(page).toHaveURL(/\/pipeline\/board\?only=needs_next$/);
  await expect(page.getByText("Staff Product Manager, API")).toHaveCount(0);
});

/** The postings behind the List's rows, as the jobs list answers them. */
test("the board fills the window under the row and scrolls in its frame: an edge with more fades and steps one column, and each head stays over its cards", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "The step buttons are for a pointer; a phone swipes the board.");
  const many = Array.from({ length: 9 }, (_, index) =>
    applicationCardFixture({ job_id: 900 + index, pursuit_id: 90 + index, title: `Considered role ${index + 1}`, company: "openai" }));
  await installPipeline(page, [...cards, ...many]);
  await page.setViewportSize({ width: 1280, height: 640 });
  await page.goto("/pipeline/board");
  await expect(column(page, "Considering").getByText("Considered role 9")).toBeAttached();
  const frame = page.locator(".app-board-frame");
  const scroller = page.locator(".app-board-scroll");
  const back = page.getByRole("button", { name: msg("applications-board-scroll-back") });
  const on = page.getByRole("button", { name: msg("applications-board-scroll-on") });

  // The row leads the page: nothing stands above it, so it is at the page's
  // top from the start, the frame fills the window under it, and a wheel over
  // the board scrolls the columns at once.
  const main = page.locator("main");
  const toolbar = page.locator(".app-pipeline-toolbar");
  const top = (await main.boundingBox())!.y;
  expect(Math.round((await toolbar.boundingBox())!.y), "the row is at the page's top").toBe(Math.round(top));
  await expect(page.getByRole("tablist", { name: msg("applications-tabs-label") })).toBeInViewport();
  expect(await main.evaluate((node) => node.scrollHeight - node.clientHeight), "the page has nothing to scroll").toBeLessThan(1);
  const docked = (await toolbar.boundingBox())!;
  const framed = (await frame.boundingBox())!;
  expect(framed.y, "the frame starts under the row").toBeGreaterThanOrEqual(docked.y + docked.height - 1);
  expect(Math.round(framed.y + framed.height), "the frame reaches the window's foot").toBe(640);
  // At rest nothing has passed under a column's name, and it paints nothing.
  await expect(frame).not.toHaveAttribute("data-under");
  const resting = (await scroller.boundingBox())!;
  await page.mouse.move(resting.x + resting.width / 2, resting.y + 120);
  await page.mouse.wheel(0, 100);
  await expect.poll(() => scroller.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
  await expect(frame).toHaveAttribute("data-under", "true");
  await expect(frame).toHaveAttribute("data-more-on", "true");
  await expect(frame).not.toHaveAttribute("data-more-back");
  await expect(back).toHaveCount(0);

  // A step lands on the next column's edge, and the way back appears.
  const pitch = await scroller.evaluate((element) => {
    const [first, second] = element.querySelectorAll<HTMLElement>(".app-column");
    return second.offsetLeft - first.offsetLeft;
  });
  await on.click();
  await expect.poll(() => scroller.evaluate((element) => element.scrollLeft)).toBe(pitch);
  await expect(frame).toHaveAttribute("data-more-back", "true");
  await back.click();
  await expect.poll(() => scroller.evaluate((element) => element.scrollLeft)).toBe(0);
  await expect(back).toHaveCount(0);

  // Scrolled down, a column's head stays at the frame's top, over its cards.
  await scroller.evaluate((element) => { element.scrollTop = 300; });
  const head = column(page, "Considering").locator(".app-column-head");
  await expect.poll(async () => Math.round((await head.boundingBox())!.y - (await scroller.boundingBox())!.y)).toBe(0);
  const hidden = await page.evaluate(() => {
    const box = document.querySelector(".app-column-head")!.getBoundingClientRect();
    const under = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return under?.closest(".app-column-head") != null;
  });
  expect(hidden, "the head is drawn over the cards that pass beneath it").toBe(true);

  // A board that fits has nothing to step to.
  await page.setViewportSize({ width: 2000, height: 900 });
  await page.getByRole("button", { name: msg("applications-columns"), exact: true }).click();
  for (const name of [msg("applications-column-decided"), msg("applications-column-closed")]) {
    await page.getByRole("dialog", { name: msg("applications-columns") }).getByRole("checkbox", { name }).uncheck();
  }
  await page.keyboard.press("Escape");
  await expect(frame).not.toHaveAttribute("data-more-on");
  await expect(on).toHaveCount(0);
});

async function installPostings(page: Page) {
  const asked: string[] = [];
  const posting = (over: Partial<Job> & { id: number }): Job => ({ ...jobFixture, ...over });
  await mockGet(page, "/api/jobs?**", (route, request) => {
    const url = new URL(request.url());
    if (!url.searchParams.has("ids")) return route.fallback();
    asked.push(url.search);
    return route.fulfill({ json: { ...jobListFixture, total: 3, limit: 500, items: [
      posting({ id: 101, company: "openai", locations: ["San Francisco, CA", "New York, NY"], level_band: "staff",
        level_basis: "title", posted_base: { min: 240_000, max: 300_000, period: "year", currency: "USD" } }),
      posting({ id: 202, company: "stripe", locations: ["Dublin, Ireland"], posted_base: null, comp_base_median: null }),
      posting({ id: 303, company: "apple", status: "closed", locations: ["Cupertino, CA"], posted_base: null, comp_base_median: null }),
      posting({ id: 404, company: "apple", locations: ["Cupertino, CA"], posted_base: null, comp_base_median: null }),
    ] } });
  });
  // The backlog's own role: the compare tray reads its posting by id.
  await mockGet(page, "/api/jobs/404", (route) => route.fulfill({ json: posting({
    id: 404, company: "apple", title: "Group Product Manager", locations: ["Cupertino, CA"], posted_base: null, comp_base_median: null,
  }) }));
  return asked;
}

const listRow = (page: Page, title: string) => page.getByRole("row").filter({ has: page.getByRole("link", { name: title }) });

/** The List's backlog: three roles still in Considering, and two the List
 *  leaves to the Board, one under way and one ended. */
const backlog: ApplicationCard[] = [
  cards[0],
  { ...cards[1], pursuit_id: null, stage: "saved" },
  applicationCardFixture({ job_id: 404, title: "Group Product Manager", company: "apple" }),
  applicationCardFixture({ job_id: 505, pursuit_id: 50, stage: "applied", title: "Director of Product", company: "notion" }),
  cards[2],
];

test("the List holds only roles in Considering, and starting one from its menu, by keyboard alone, sends it to the Board", async ({ page }) => {
  const { stageWrites } = await installPipeline(page, backlog);
  const asked = await installPostings(page);
  await page.goto("/pipeline/list");

  const first = listRow(page, "Staff Product Manager, API");
  await expect(first).toContainText("San Francisco, CA +1");
  await expect(first).toContainText(/240/);
  expect(new URLSearchParams(asked[0]).get("status")).toBe("");
  await expect(page.locator("table.app-list tbody tr")).toHaveCount(3);
  // Under way and ended: the Board's, not the backlog's.
  await expect(listRow(page, "Director of Product")).toHaveCount(0);
  await expect(listRow(page, "Head of Platform")).toHaveCount(0);
  await expect(page.locator('table.app-list th[data-col="stage"]')).toHaveCount(0);

  await menuButton(page, "Principal Engineering Manager").focus();
  await page.keyboard.press("Enter");
  const moves = menu(page, "Principal Engineering Manager");
  await expect(moves).toBeVisible();
  await moves.getByRole("button", { name: "Researching" }).focus();
  await page.keyboard.press("Enter");

  await expect(listRow(page, "Principal Engineering Manager")).toHaveCount(0);
  await expect.poll(() => stageWrites).toContainEqual({ jobId: 202, stage: "researching" });
  await page.getByRole("tab", { name: msg("shell-tab-pipeline-board") }).click();
  await expect(column(page, "Researching").getByText("Principal Engineering Manager")).toBeVisible();
});

test("the List's filters are its own: only those a role in Considering can match, and one the address carries otherwise is dropped", async ({ page }) => {
  await installPipeline(page, backlog.map((card) => (card.job_id === 404 ? { ...card, priority: 5, priority_set: true } : card)));
  await installPostings(page);
  await page.goto("/pipeline/list?only=quiet");

  // Gone quiet is the Board's: the List ignores it and shows its whole backlog.
  await expect(page.locator("table.app-list tbody tr")).toHaveCount(3);
  await expect(page.getByRole("button", { name: msg("applications-filter-remove", { filter: msg("applications-quick-quiet") }) })).toHaveCount(0);

  await page.getByRole("button", { name: msg("shared-filters") }).click();
  const menu = page.getByRole("dialog", { name: msg("applications-filter-menu") });
  const box = (label: string) => menu.getByRole("checkbox", { name: label, exact: true });
  await expect(menu.getByRole("checkbox")).toHaveCount(4);
  for (const label of [msg("applications-quick-overdue"), msg("applications-quick-due-week"), msg("applications-quick-high-priority"), msg("applications-card-posting-closed")]) {
    await expect(box(label)).toBeVisible();
  }
  await expect(box(msg("applications-quick-quiet"))).toHaveCount(0);
  await expect(box(msg("applications-quick-stalled"))).toHaveCount(0);
  await expect(box(msg("applications-quick-needs-next"))).toHaveCount(0);

  // The box shows the address, which the click changes a moment later.
  await box(msg("applications-quick-high-priority")).click();
  await expect(box(msg("applications-quick-high-priority"))).toBeChecked();
  await page.keyboard.press("Escape");
  await expect(page.locator("table.app-list tbody tr")).toHaveCount(1);
  await expect(listRow(page, "Group Product Manager")).toBeVisible();
  await expect(page).toHaveURL(/\/pipeline\/list\?only=high_priority$/);
});

test("the List says nothing is waiting, and points to the Board, once work has started on every role", async ({ page }) => {
  await installPipeline(page, [cards[1], cards[2]]);
  await page.goto("/pipeline/list");
  await expect(page.getByText(msg("applications-list-clear"))).toBeVisible();
  await page.getByRole("link", { name: msg("applications-list-clear-board") }).click();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
  await expect(column(page, "Applied").getByText("Principal Engineering Manager")).toBeVisible();
});

/** A List header, by its column. */
const listHead = (page: Page, column: string) => page.locator(`table.app-list thead th[data-col="${column}"]`);
const listColumns = (page: Page) =>
  page.locator("table.app-list thead th[data-col]").evaluateAll((cells) => cells.map((cell) => (cell as HTMLElement).dataset.col));

test("the List's sort lives in the address and its hidden columns in the browser, both kept over a reload", async ({ page }) => {
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.goto("/pipeline/list");
  const table = page.getByRole("table");
  const role = listHead(page, "role");

  await role.locator("button.col-sort").click();
  await expect(page).toHaveURL(/\/pipeline\/list\?sort=role&order=asc$/);
  await expect(role).toHaveAttribute("aria-sort", "ascending");
  // Apple, OpenAI, Stripe: by the company's name.
  await expect(table.locator("tbody tr").first()).toContainText("Group Product Manager");

  await page.getByRole("button", { name: /^Columns/ }).click();
  await page.getByRole("dialog", { name: msg("applications-columns") })
    .getByRole("checkbox", { name: msg("jobs-head-location") }).uncheck();
  await page.keyboard.press("Escape");
  await expect(listHead(page, "location")).toHaveCount(0);

  await page.reload();
  await expect(role).toHaveAttribute("aria-sort", "ascending");
  await expect(table.locator("tbody tr").first()).toContainText("Group Product Manager");
  await expect(listHead(page, "location")).toHaveCount(0);
  await expect(listHead(page, "pay")).toBeVisible();
});

test("a List header drags to a new place, and its menu moves or hides it, all kept over a reload", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "A touch moves a column from its header's menu; dragging is the pointer's way.");
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.goto("/pipeline/list");
  await expect(listHead(page, "pay")).toBeVisible();

  // Dropped on the left half of Role: Base becomes the first column.
  const role = await listHead(page, "role").boundingBox();
  await listHead(page, "pay").dragTo(listHead(page, "role"), { targetPosition: { x: 8, y: role!.height / 2 } });
  await expect.poll(() => listColumns(page)).toEqual(["pay", "role", "location", "level", "posting", "saved"]);
  await expect(page.locator("tbody tr").first().locator("[data-col]").first()).toHaveAttribute("data-col", "pay");

  // The menu is the keyboard's way: it shows when its header holds focus.
  const levelMenu = page.getByRole("button", { name: msg("applications-column-menu", { column: msg("applications-fact-level") }) });
  await levelMenu.focus();
  await expect(levelMenu).toHaveCSS("opacity", "1");
  await page.keyboard.press("Enter");
  const menu = page.getByRole("dialog", { name: msg("applications-column-menu", { column: msg("applications-fact-level") }) });
  await menu.getByRole("button", { name: msg("applications-list-column-left") }).click();
  await expect.poll(() => listColumns(page)).toEqual(["pay", "role", "level", "location", "posting", "saved"]);
  await page.getByRole("button", { name: msg("applications-column-menu", { column: msg("applications-facts-posting") }) }).click();
  await page.getByRole("button", { name: msg("applications-column-hide") }).click();

  await page.reload();
  await expect.poll(() => listColumns(page)).toEqual(["pay", "role", "level", "location", "saved"]);
  await page.getByRole("button", { name: /^Columns/ }).click();
  await page.getByRole("button", { name: msg("applications-list-columns-reset") }).click();
  await expect.poll(() => listColumns(page)).toEqual(["role", "pay", "location", "level", "posting", "saved"]);
});

test("a List row's star takes the role off the pipeline, and the read after the write agrees", async ({ page }) => {
  const { unstarred } = await installPipeline(page, backlog);
  await installPostings(page);
  await page.goto("/pipeline/list");

  const considering = listRow(page, "Staff Product Manager, API");
  await considering.hover();
  // The board reads again once the write lands; the role stays off.
  const reread = page.waitForResponse((response) => response.url().endsWith("/api/applications"));
  await considering.getByRole("button", { name: msg("jobs-save") }).click();
  await expect(considering).toHaveCount(0);
  await expect.poll(() => unstarred).toEqual([101]);
  await reread;
  await expect(considering).toHaveCount(0);
});

test("the List's heads stay under its toolbar as its rows scroll, and a posting with no base says so", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "A phone's table scrolls sideways in its frame, where a head scrolls with it.");
  const many = Array.from({ length: 14 }, (_, index) =>
    applicationCardFixture({ job_id: 900 + index, title: `Backlog role ${index + 1}`, company: "openai" }));
  await installPipeline(page, [...backlog, ...many]);
  await installPostings(page);
  await page.setViewportSize({ width: 1440, height: 640 });
  await page.goto("/pipeline/list");
  await expect(page.getByRole("table").getByRole("link", { name: "Backlog role 14" })).toBeAttached();
  await expect(listRow(page, "Principal Engineering Manager").locator('[data-col="pay"]'))
    .toHaveText(msg("applications-fact-pay-none"));
  await expect(listRow(page, "Staff Product Manager, API").locator('[data-col="pay"]'))
    .not.toHaveText(msg("applications-fact-pay-none"));

  const main = page.locator("main");
  await main.evaluate((element) => { element.scrollTop = 400; });
  const head = page.getByRole("columnheader").first();
  const toolbar = page.locator(".app-pipeline-toolbar");
  // The toolbar pins at the page's top, and the heads right under it.
  await expect.poll(async () => Math.round((await toolbar.boundingBox())!.y - (await main.boundingBox())!.y)).toBe(0);
  await expect.poll(async () => {
    const bar = (await toolbar.boundingBox())!;
    return Math.round((await head.boundingBox())!.y - (bar.y + bar.height));
  }).toBe(0);
  const covered = await page.evaluate(() => {
    const box = document.querySelector(".app-list thead th")!.getBoundingClientRect();
    return document.elementFromPoint(box.left + 8, box.top + box.height / 2)?.closest("thead") != null;
  });
  expect(covered, "the head is drawn over the rows that pass beneath it").toBe(true);
});

test("the List never widens the page: a narrow window scrolls the table inside its frame", async ({ page }, testInfo) => {
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.goto("/pipeline/list");
  await expect(page.getByRole("table").getByRole("link", { name: "Group Product Manager" })).toBeVisible();
  const fit = await page.evaluate(() => {
    const frame = document.querySelector(".app-list-scroll")!;
    return {
      pageScrolls: document.documentElement.scrollWidth > window.innerWidth + 1,
      tableScrolls: frame.scrollWidth > frame.clientWidth + 1,
    };
  });
  expect(fit.pageScrolls).toBe(false);
  // At a desktop width the default columns fit without a sideways scroll.
  if (testInfo.project.name !== "mobile") expect(fit.tableScrolls).toBe(false);
  // The pinned actions draw their edge exactly while columns pass beneath them.
  const frame = page.locator(".app-list-scroll");
  if (fit.tableScrolls) await expect(frame).toHaveAttribute("data-overflowing", "true");
  else await expect(frame).not.toHaveAttribute("data-overflowing");
  // Wherever the columns scroll, a row's star stays on screen at the right edge.
  const star = await listRow(page, "Group Product Manager").getByRole("button", { name: msg("jobs-save") }).boundingBox();
  const width = page.viewportSize()!.width;
  expect(star!.x + star!.width).toBeLessThanOrEqual(width);
  expect(star!.x).toBeGreaterThan(width / 2);
});

/* The row belongs to the place, not to the view on screen: Considering and
   the Board, which offer the same tools, put each one at the same point, and
   the row spans the same width in all three views, so switching moves
   nothing. */
for (const width of [1440, 1920]) {
  test(`switching views moves none of the row's tools at ${width}`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "one desktop geometry is the claim");
    await page.setViewportSize({ width, height: 900 });
    await installPipeline(page, backlog);
    const row = page.locator(".app-pipeline-toolbar");
    const at = async (view: string) => {
      await page.goto(`/pipeline/${view}`);
      await expect(row.getByRole("button", { name: msg("shared-filters") })).toBeVisible();
      const box = async (locator: ReturnType<typeof row.locator>) => {
        // Up next has no Columns: a tool a view lacks is "none", not a wait.
        const b = (await locator.count()) ? await locator.boundingBox() : null;
        return b ? `${Math.round(b.x)}+${Math.round(b.width)}` : "none";
      };
      const edges = async (locator: ReturnType<typeof row.locator>) => {
        const b = (await locator.count()) ? await locator.boundingBox() : null;
        return b ? { left: Math.round(b.x), width: Math.round(b.width) } : null;
      };
      // Columns carries its view's own hidden count ("Columns 3"), so its
      // width follows the data: its right edge is the fixed point, and each
      // tool before it keeps its distance from Columns' left edge.
      const columns = await edges(row.getByRole("button", { name: new RegExp(msg("applications-columns")) }));
      const before = async (locator: ReturnType<typeof row.locator>) => {
        const e = await edges(locator);
        return e && columns ? `${columns.left - e.left}+${e.width}` : e ? `${e.left}+${e.width}` : "none";
      };
      return {
        row: await box(row),
        search: await before(row.getByRole("searchbox")),
        filters: await before(row.getByRole("button", { name: msg("shared-filters") })),
        columnsEnd: columns ? columns.left + columns.width : "none",
      };
    };
    const list = await at("list");
    const board = await at("board");
    const upNext = await at("up-next");
    expect(list).toEqual(board);
    expect(upNext.row).toBe(board.row);
  });
}

test("the List's compare beacon stands in Radar's margin, level with the role picked last and clear of every star", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "the margin exists from 1100px; a phone docks the beacon");
  await page.setViewportSize({ width: 1440, height: 900 });
  await installPipeline(page, backlog);
  await installPostings(page);
  await page.goto("/pipeline/list");
  for (const title of ["Staff Product Manager, API", "Group Product Manager"]) {
    const row = listRow(page, title);
    await row.hover();
    await row.getByRole("button", { name: msg("jobs-compare") }).click();
  }
  const pill = page.getByRole("button", { name: "2 in compare. Compare 2 roles" });
  await expect(pill).toBeVisible();
  // It scales in: measure once it has settled.
  await expect.poll(() => pill.evaluate((el) =>
    (el.closest(".job-beacon") ?? el).getAnimations({ subtree: true }).every((one) => one.playState === "finished"))).toBe(true);

  const table = (await page.locator(".app-list-scroll").boundingBox())!;
  const toolbar = (await page.locator(".app-pipeline-toolbar").boundingBox())!;
  const filters = (await page.getByRole("button", { name: msg("shared-filters") }).boundingBox())!;
  const lastRow = listRow(page, "Group Product Manager");
  const last = (await lastRow.boundingBox())!;
  const actions = (await lastRow.locator(".app-list-actions").boundingBox())!;
  const margin = lastRow.locator(".app-list-margin");
  const box = (await pill.boundingBox())!;
  // One right edge for the toolbar and the list, and the row's hairline runs
  // through the margin to it.
  expect(Math.abs(toolbar.x + toolbar.width - (table.x + table.width))).toBeLessThanOrEqual(1);
  const reach = (await margin.boundingBox())!;
  expect(Math.abs(reach.x + reach.width - (table.x + table.width))).toBeLessThanOrEqual(1);
  expect(reach.width).toBe(76);
  // The margin is pinned, so it draws its row's line as a 1px shadow in the
  // row's own line colour (a pinned cell leaves a border behind on the grid),
  // and the header's in the header's strong rule.
  const line = (cell: Element) => getComputedStyle(cell).borderBottomColor;
  const shadow = (cell: Element) => getComputedStyle(cell).boxShadow;
  const rowLine = await lastRow.locator("td").first().evaluate(line);
  const headLine = await page.locator("thead th").first().evaluate(line);
  await page.mouse.move(0, 0);
  await expect.poll(() => margin.evaluate(shadow)).toBe(`${rowLine} 0px -1px 0px 0px inset`);
  expect(await page.locator("thead .app-list-margin").evaluate(shadow)).toBe(`${headLine} 0px -1px 0px 0px inset`);
  // A row's hover fills its line to the same edge, and keeps the line.
  await lastRow.hover();
  await expect.poll(() => margin.evaluate(shadow)).toContain(`${rowLine} 0px -1px 0px 0px inset, `);
  // In the margin, never over the pinned stars, and inside the window.
  expect(box.x).toBeGreaterThan(actions.x + actions.width);
  expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize()!.width);
  // Level with the row picked last.
  const centre = box.y + box.height / 2;
  expect(centre).toBeGreaterThan(last.y);
  expect(centre).toBeLessThan(last.y + last.height);
  // A control of the page's own height, as the toolbar's buttons are.
  expect(Math.round(box.height)).toBe(Math.round(filters.height));

  // Scrolled down, the margin's head stays pinned with the other heads, so
  // no column head passes under the margin's place. The fixture's few rows
  // fit any window, so the frame is made shorter than the list.
  const scroller = page.locator(".app-list-scroll");
  expect(await scroller.evaluate((el) => {
    el.style.maxHeight = "150px";
    el.scrollTop = 60;
    return el.scrollTop;
  }), "the list scrolls down in its frame").toBeGreaterThan(0);
  const tops = () => page.evaluate(() => [...document.querySelectorAll("thead tr > *")].map((cell) => Math.round(cell.getBoundingClientRect().top)));
  await expect.poll(async () => new Set(await tops()).size, "every head, the margin's too, on one line").toBe(1);
});

test("the Pipeline and Radar each keep their own comparison, through a visit to the other and a reload", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "the rail is a desktop control");
  await installPipeline(page, backlog);
  await installPostings(page);
  const rail = page.getByRole("navigation").first();
  const pipelinePill = page.getByRole("button", { name: "2 in compare. Compare 2 roles" });
  const compareOf = (row: ReturnType<typeof listRow>) => row.getByRole("button", { name: msg("jobs-compare") });
  await page.goto("/pipeline/list");
  for (const title of ["Staff Product Manager, API", "Group Product Manager"]) {
    await listRow(page, title).hover();
    await compareOf(listRow(page, title)).click();
  }
  await expect(pipelinePill).toBeVisible();
  await expect(page.getByRole("link", { name: msg("shell-compare-chip-aria", { count: 2 }) })).toBeVisible();

  // Radar holds none of the Pipeline's picks: no beacon, no count, no row pressed.
  await rail.getByRole("link", { name: msg("shell-nav-radar") }).click();
  const radarRow = (title: string) => page.getByRole("article").filter({ hasText: title });
  await expect(radarRow("Staff Product Manager, API")).toBeVisible();
  await expect(page.getByRole("button", { name: /in compare\. Compare/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /roles in compare$/ })).toHaveCount(0);
  await expect(compareOf(radarRow("Staff Product Manager, API"))).toHaveAttribute("aria-pressed", "false");

  // Role 202 is in the Pipeline too, unpicked there; picked here it stays Radar's.
  await compareOf(radarRow("Principal Engineer, Platform")).click();
  await expect(compareOf(radarRow("Principal Engineer, Platform"))).toHaveAttribute("aria-pressed", "true");

  await openPipelineView(page, msg("shell-tab-pipeline-list"));
  await expect(pipelinePill).toBeVisible();
  await expect(compareOf(listRow(page, "Principal Engineering Manager"))).toHaveAttribute("aria-pressed", "false");
  await page.reload();
  await expect(pipelinePill).toBeVisible();
  await expect(compareOf(listRow(page, "Staff Product Manager, API"))).toHaveAttribute("aria-pressed", "true");
  await expect(compareOf(listRow(page, "Principal Engineering Manager"))).toHaveAttribute("aria-pressed", "false");

  await page.goto("/");
  await expect(compareOf(radarRow("Principal Engineer, Platform"))).toHaveAttribute("aria-pressed", "true");
  await expect(compareOf(radarRow("Staff Product Manager, API"))).toHaveAttribute("aria-pressed", "false");
});

test("on a phone the tabs keep their row, and Up next takes the tap", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 664 });
  await installPipeline(page);
  await page.goto("/pipeline/board");
  const upNext = page.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") });
  await expect(upNext).toBeVisible();
  const look = await upNext.evaluate((tab) => {
    const row = tab.parentElement!.getBoundingClientRect();
    const box = tab.getBoundingClientRect();
    return {
      row: row.height, tab: box.height,
      hit: document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === tab,
    };
  });
  expect(look.row, "the tab row is as tall as its tabs").toBeGreaterThanOrEqual(look.tab);
  expect(look.hit, "nothing lies over Up next").toBe(true);
  await upNext.click();
  await expect(page).toHaveURL(/\/pipeline\/up-next$/);
});

test("the interview form names its chip groups in its own field-label type, and keeps those names out of a copy", async ({ page, isMobile }) => {
  /* The dialog form owns its labels: a `label` names one field, and the text
     that names a group of chips takes the form's group label, so Round and
     Format read exactly as Time does. A name over a row of chips names a
     control, so it stays out of a copy (docs/ui.md, "Text selection"). */
  test.skip(isMobile, "phones are not supported: on the phone device the form's opening never settles");
  await installPipeline(page);
  await page.goto("/pipeline/board");
  await menuButton(page, "Principal Engineering Manager").click();
  await menu(page, "Principal Engineering Manager").getByRole("button", { name: "Interviewing" }).click();
  const dialog = page.getByRole("dialog", { name: msg("applications-interview-title") });
  await expect(dialog).toBeVisible();

  const type = (target: Locator) => target.evaluate((element) => {
    const css = getComputedStyle(element);
    return {
      color: css.color, family: css.fontFamily, size: css.fontSize, weight: css.fontWeight,
      tracking: css.letterSpacing, transform: css.textTransform,
    };
  });
  const field = await type(dialog.getByText(msg("applications-interview-time"), { exact: true }));
  expect(field.transform, "the field label is the form's uppercase label").toBe("uppercase");
  for (const name of [msg("applications-interview-round"), msg("applications-interview-format")]) {
    const group = dialog.getByText(name, { exact: true });
    await expect(dialog.getByRole("group", { name })).toBeVisible();
    expect(await type(group), `${name} reads as the field label does`).toEqual(field);
    expect(
      await group.evaluate((element) => getComputedStyle(element).userSelect),
      `${name} names a row of chips, so a copy leaves it out`,
    ).toBe("none");
  }
});

/* The stage menu is one shape wherever it opens: no heading over a group, no
   date on a row, every name on one left edge with its key after it as a plain
   faint character, and the rows standing inside the glass by the difference
   of their corners, so the first row and the last sit as far from the edge. */
async function stageMenuShape(dialog: Locator) {
  return dialog.locator(".ui-popover-inner").evaluate(async (glass) => {
    await Promise.all(glass.getAnimations({ subtree: true }).map((animation) => animation.finished.catch(() => {})));
    const box = glass.getBoundingClientRect();
    const rows = [...glass.querySelectorAll<HTMLElement>(".ui-menu-item")];
    const ink = (element: Element) => {
      const range = document.createRange();
      range.selectNodeContents(element);
      return range.getBoundingClientRect();
    };
    const first = rows[0].getBoundingClientRect();
    const last = rows[rows.length - 1].getBoundingClientRect();
    const keys = [...glass.querySelectorAll<HTMLElement>(".ui-menu-item .kbd")];
    return {
      headings: [...glass.querySelectorAll(".ui-menu-heading")].length,
      groups: [...glass.querySelectorAll("[role=group]")].map((group) => group.getAttribute("aria-label")),
      undated: rows.every((row) => [...row.querySelectorAll(".ui-menu-detail")].every((detail) => detail.querySelector(".kbd"))),
      nameEdges: [...new Set(rows.map((row) => Math.round(ink(row.querySelector(".ui-menu-label")!).left - box.left)))],
      keysAfterNames: keys.every((key) => {
        const row = key.closest(".ui-menu-item")!;
        return key.getBoundingClientRect().left > ink(row.querySelector(".ui-menu-label")!).right;
      }),
      keyColumn: [...new Set(keys.map((key) => Math.round(key.getBoundingClientRect().right)))].length,
      keys: keys.map((key) => {
        const css = getComputedStyle(key);
        return `${css.borderTopWidth} ${css.backgroundColor} ${css.fontWeight}`;
      }),
      inset: [first.top - box.top, box.bottom - last.bottom, first.left - box.left, box.right - first.right].map(Math.round),
      corners: [parseFloat(getComputedStyle(glass).borderTopLeftRadius), parseFloat(getComputedStyle(rows[0]).borderTopLeftRadius)],
    };
  });
}

test("the stage menu is one shape at the board card, the List row, the role's star and its Stage row", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  await installPipeline(page, backlog);
  await installPostings(page);
  const stageMenu = (title: string) => page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title }) });
  const places: Array<[string, () => Promise<Locator>, string[]]> = [
    ["the board card", async () => {
      await page.goto("/pipeline/board");
      await menuButton(page, "Staff Product Manager, API").click();
      return menu(page, "Staff Product Manager, API");
    }, ["", msg("applications-menu-move-to"), msg("applications-menu-endings"), ""]],
    ["the List row", async () => {
      await page.goto("/pipeline/list");
      await menuButton(page, "Group Product Manager").click();
      return menu(page, "Group Product Manager");
    }, ["", msg("applications-menu-move-to"), msg("applications-menu-endings"), ""]],
    ["the role's star", async () => {
      await page.goto("/company/notion/job/505");
      await posting(page).locator(".cover-bar")
        .getByRole("button", { name: msg("applications-stage-star", { stage: msg("taxonomy-stage-applied") }), exact: true }).click();
      return stageMenu("Director of Product");
    }, [msg("applications-menu-move-to"), msg("applications-menu-endings"), ""]],
    ["the role's Stage row", async () => {
      await page.goto("/company/notion/job/505");
      await posting(page).getByRole("button", { name: msg("applications-posting-stage-pick", { stage: msg("taxonomy-stage-applied") }), exact: true }).click();
      return stageMenu("Director of Product");
    }, [msg("applications-menu-move-to"), msg("applications-menu-endings"), ""]],
  ];
  for (const [where, open, groups] of places) {
    const dialog = await open();
    await expect(dialog, where).toBeVisible();
    const shape = await stageMenuShape(dialog);
    expect(shape.headings, `${where}: no heading is drawn`).toBe(0);
    expect(shape.groups.map((name) => name ?? ""), `${where}: the stages and the endings keep their names for a screen reader`).toEqual(groups);
    expect(shape.undated, `${where}: no row says a date`).toBe(true);
    // The glass's edge and padding, then the row's edge and inset: 1 + 10 + 1 + 10.
    expect(shape.nameEdges, `${where}: every name starts on one edge, inside the row's inset`).toEqual([22]);
    expect(shape.keysAfterNames, `${where}: each key follows its name`).toBe(true);
    expect(shape.keyColumn, `${where}: the keys stand in one column`).toBe(1);
    expect(new Set(shape.keys), `${where}: a key is a plain character, no edge and no ground, at the body weight`)
      .toEqual(new Set(["0px rgba(0, 0, 0, 0) 400"]));
    expect(shape.inset, `${where}: the first row and the last stand as far from the glass, top, bottom and side`).toEqual([11, 11, 11, 11]);
    expect(shape.corners[0] - shape.inset[0], `${where}: a row's corner runs parallel to the glass's`).toBe(shape.corners[1]);
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  }
});

/* The Pipeline block is supporting information: its Stage and Priority read
   as the rows' words, in the text's ink and weight, starting where the other
   values start, and take the ghost button's frame only under the pointer, on
   keyboard focus and while their menu is open. */
test("the Stage and Priority values read as plain words at rest, and frame themselves on hover, focus and while open", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  await installPipeline(page);
  await page.goto("/company/stripe/job/202");
  const facts = posting(page).locator(".jd-pipeline-facts");
  const stage = facts.getByRole("button", { name: msg("applications-posting-stage-pick", { stage: msg("taxonomy-stage-applied") }), exact: true });
  const priority = facts.getByRole("button", { name: new RegExp(`^${msg("applications-fact-priority")}`) });
  const plain = facts.locator("dt").filter({ hasText: msg("applications-fact-days") }).locator("xpath=following-sibling::dd[1]/span").first();
  await expect(stage).toBeVisible();

  const look = (target: Locator) => target.evaluate((element) => {
    const css = getComputedStyle(element);
    const alpha = (colour: string) => (colour === "transparent" ? 0 : Number(colour.match(/rgba?\([^)]*?,\s*[^,]+,\s*[^,)]+(?:,\s*([\d.]+))?\)/)?.[1] ?? 1));
    const text = [...element.childNodes].find((node) => node.nodeType === Node.TEXT_NODE && node.textContent?.trim()) ?? element;
    const range = document.createRange();
    range.selectNodeContents(text);
    return {
      edge: alpha(css.borderTopColor), ground: alpha(css.backgroundColor), ink: css.color, weight: css.fontWeight,
      start: Math.round(range.getBoundingClientRect().left),
    };
  });
  const words = await look(plain);
  // The priority's bars lead its word, so its mark is what starts on the edge.
  const priorityMark = await priority.evaluate((element) => {
    const mark = element.querySelector("svg")!.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents([...element.childNodes].find((node) => node.nodeType === Node.TEXT_NODE)!);
    return Math.round(range.getBoundingClientRect().left - mark.left);
  });
  for (const [name, value] of [["Stage", stage], ["Priority", priority]] as const) {
    const rest = await look(value);
    expect(rest.edge, `${name} at rest draws no edge`).toBe(0);
    expect(rest.ground, `${name} at rest has no ground`).toBe(0);
    expect(rest.ink, `${name} reads in the rows' ink`).toBe(words.ink);
    expect(rest.weight, `${name} reads at the rows' weight`).toBe(words.weight);
    expect(rest.start - (name === "Priority" ? priorityMark : 0), `${name}'s word starts where the other values start`).toBe(words.start);

    await value.hover();
    await expect.poll(async () => (await look(value)).edge, `${name} under the pointer takes the frame`).toBeGreaterThan(0);
    expect((await look(value)).weight, "the weight never changes with the state").toBe(words.weight);
    await page.mouse.move(5, 5);
    await expect.poll(async () => (await look(value)).edge, `${name} gives the frame back`).toBe(0);

    await value.focus();
    expect(await value.evaluate((element) => element.matches(":focus-visible")), "a focus from the keyboard").toBe(true);
    await expect.poll(async () => (await look(value)).edge, `${name} on keyboard focus takes the frame`).toBeGreaterThan(0);

    await page.keyboard.press("Enter");
    await expect(value).toHaveAttribute("aria-expanded", "true");
    await page.mouse.move(5, 5);
    await expect.poll(async () => (await look(value)).edge, `${name} keeps the frame while its menu is open`).toBeGreaterThan(0);
    await page.keyboard.press("Escape");
    await expect(value).toHaveAttribute("aria-expanded", "false");
    await value.evaluate((element) => (element as HTMLElement).blur());
    await expect.poll(async () => (await look(value)).edge, `${name} rests plain again`).toBe(0);
  }
});

test("a move from the Stage row is the star's move: Interviewing asks for its date first, and another stage moves at once", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  const { stageWrites } = await installPipeline(page);
  await page.goto("/company/stripe/job/202");
  const value = (name: string) => posting(page).getByRole("button", { name: msg("applications-posting-stage-pick", { stage: name }), exact: true });
  const stageMenu = page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Principal Engineering Manager" }) });

  await value(msg("taxonomy-stage-applied")).click();
  await stageMenu.getByRole("button", { name: msg("taxonomy-stage-interviewing"), exact: true }).click();
  const ask = page.getByRole("dialog", { name: msg("applications-interview-title") });
  await expect(ask).toBeVisible();
  expect(stageWrites, "no move before the date").toEqual([]);
  await ask.getByRole("button", { name: msg("applications-interview-cancel") }).click();
  await expect(ask).toHaveCount(0);

  await value(msg("taxonomy-stage-applied")).click();
  await stageMenu.getByRole("button", { name: msg("taxonomy-stage-offer"), exact: true }).click();
  await expect(value(msg("taxonomy-stage-offer"))).toBeVisible();
  await expect.poll(() => stageWrites).toEqual([{ jobId: 202, stage: "offer" }]);
  // An ended role keeps the control: its row names how it ended.
  await page.goto("/company/apple/job/303");
  const ended = msg("applications-card-ended", { ending: msg("taxonomy-stage-rejected"), stage: msg("taxonomy-stage-interviewing") });
  await value(ended).click();
  await expect(page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Head of Platform" }) })
    .getByRole("button", { name: msg("taxonomy-stage-rejected"), exact: true })).toHaveAttribute("aria-current", "true");
});

test("a long stage name wraps inside the side column and never runs past it", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.setViewportSize({ width: 1440, height: 900 });
  await installPipeline(page);
  await page.goto("/company/apple/job/303");
  const facts = posting(page).locator(".jd-pipeline-facts");
  const value = facts.getByRole("button", { name: new RegExp(`^${msg("applications-posting-stage")}`) });
  await expect(value).toBeVisible();
  for (const words of [
    "Rechazada en la fase de entrevistas con el equipo de contratación y la dirección",
    "Rechazadaenlafasedeentrevistasconelequipodecontrataciónyladirección",
  ]) {
    const fit = await value.evaluate((element, text) => {
      element.textContent = text;
      const dd = element.closest("dd")!.getBoundingClientRect();
      const column = element.closest(".jd-pipeline-facts")!.getBoundingClientRect();
      const box = element.getBoundingClientRect();
      return { right: box.right - dd.right, past: box.right - column.right, height: box.height, scroll: element.scrollWidth - element.clientWidth };
    }, words);
    expect(fit.right, `${words}: the frame ends at the value's edge`).toBeLessThanOrEqual(0.5);
    expect(fit.past, "nothing runs past the column").toBeLessThanOrEqual(0.5);
    expect(fit.scroll, "the words stay inside the frame").toBeLessThanOrEqual(0);
    expect(fit.height, "it wraps to more lines").toBeGreaterThan(40);
  }
});

/* The posting's side column under a whole scroll, frame by frame.

   The column stops under the bar (or the held tabs) and stays there while the
   text scrolls. More like this stays open while the column travels to its
   stop line and folds once it is held, as the pay panel's small copy grows at
   the top in its place, so the column never outgrows its room. These tests scroll a posting from its
   top to its end and back in small steps, with motion allowed and nothing
   finished early, and check every frame: the column is where a held column
   is, the copy is whole and in view whenever it shows, the scroll stays where
   it was put, and nothing moves once the scroll has stopped. At the end the
   panel has wholly left and its copy is whole.

   Short texts are the case that breaks: a column about as tall as the text
   has no room to grow the copy while More like this is still open. */

import type { Page } from "@playwright/test";
import { expect, mockGet, test } from "./fixtures";
import { applicationCardFixture, applicationDetailFixture, compPackageFixture, jobFixture } from "../../src/test/fixtures";
import { appleJobFixture, detail, installBoardRoutes } from "./boardHarness";

test.beforeEach(async ({ page }) => {
  await installBoardRoutes(page);
});

/** The synthetic seed's posting text (backend/scripts/seed_synthetic.py), as the API serves it, for this role. */
const SEED_TEXT = [
  "Apple is hiring a Head of Product, Global AI Learning Platform on the Learning team. This posting is synthetic sample data and describes no real vacancy.",
  "What you will do",
  "Own a surface end to end, from problem framing to launch.",
  "Partner with engineering, design and data on quarterly bets.",
  "Set the technical direction for a team of senior practitioners.",
  "What we look for",
  "Eight or more years of relevant experience.",
  "A track record of shipping at scale.",
  "Pay",
  "The base salary range for this role is $250,800 to $376,300 per year, plus equity and benefits.",
].join("\n");

const paragraph = (n: number) =>
  `Paragraph ${n}. You will set the direction for a platform that many teams build on, and explain what it leaves out to the people who depend on it.`;

type Text = { kind: "seed" } | { kind: "paragraphs"; count: number; summary?: boolean };
type Opening = {
  size: { width: number; height: number };
  inPipeline: boolean;
  text: Text;
  pay?: boolean;
  reducedMotion?: boolean;
  /** Similar roles whose titles take two lines in the side column, for a taller column. */
  longTitles?: boolean;
};

const DAY = 86_400_000;

async function openPosting(page: Page, { size, inPipeline, text, pay = true, reducedMotion = false, longTitles = false }: Opening) {
  await page.setViewportSize(size);
  const sections = text.kind === "seed" ? [] : [
    ...(text.summary === false ? [] : [{ key: "summary", title: "Summary", content: SEED_TEXT.split("\n")[0] }]),
    { key: "responsibilities", title: "Responsibilities", content: Array.from({ length: text.count }, (_, i) => paragraph(i + 1)).join("\n\n") },
  ];
  await mockGet(page, "/api/jobs/303", (route) => route.fulfill({ json: {
    ...appleJobFixture,
    description_text: SEED_TEXT,
    description_sections: sections,
    comp_package: pay ? compPackageFixture() : compPackageFixture({ state: "none_stated", estimate: null }),
    is_favorite: inPipeline,
    pursuit: inPipeline ? {
      id: 10, job_id: 303, stage: "applied", priority: 3, notes: null, next_action: null,
      next_action_due: null, created_at: "2026-10-20T09:00:00Z", updated_at: "2026-10-29T09:00:00Z",
    } : null,
  } }));
  if (inPipeline) {
    await mockGet(page, "/api/applications/303", (route) => route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({ job_id: 303, pursuit_id: 10, stage: "applied", company: "apple", stage_since: new Date(Date.now() - 3 * DAY).toISOString() }),
    }) }));
  }
  await mockGet(page, "/api/jobs/303/similar**", (route) => route.fulfill({ json: {
    scope: "cross", items: [1, 2, 3].map((n) => ({
      ...jobFixture, id: 900 + n, score: 0.9,
      title: longTitles ? `Principal Product Manager, Developer Platform and Infrastructure Experience ${n}` : `Principal Product Manager, Platform ${n}`,
    })),
  } }));
  await page.emulateMedia({ reducedMotion: reducedMotion ? "reduce" : "no-preference" });
  await page.goto("/company/apple/job/303");
  const panel = detail(page);
  await expect(panel.locator(".similar-row")).toHaveCount(4);
  await expect(panel.locator(".jd-tabs")).toHaveCount(inPipeline ? 1 : 0);
  // A case with pay has the panel and its copy, or the hand-over checks would pass on nothing.
  if (pay) {
    await expect(panel.locator(".pkg-panel")).toBeVisible();
    await expect(panel.locator(".jd-aside .jd-dock .pkg-mini")).toHaveCount(1);
  }
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
}

type Sweep = {
  /** The column's stop line and its room, from the scroll box's top. */
  stop: number;
  room: number;
  /** The column with More like this shut and no copy, plus the whole copy. */
  least: number;
  copy: number;
  /** The text column and the open side column, at the top of the page. */
  text: number;
  open: number;
  steps: number;
  problems: string[];
};

/** Scrolls the posting from its top to its end and back in `step` px steps,
 *  two frames per step, finishing nothing, and lists every frame where the
 *  column or the copy is not where a held column puts it. */
const sweep = (page: Page, step = 10) => page.evaluate(async (step): Promise<Sweep> => {
  const box = document.querySelector<HTMLElement>(".cover-scroll")!;
  const column = document.querySelector<HTMLElement>(".jd-aside")!;
  const grid = column.parentElement!;
  const main = grid.querySelector<HTMLElement>(".jd-main")!;
  const dock = column.querySelector<HTMLElement>(".jd-dock");
  const fold = column.querySelector<HTMLElement>(".similar-fold")!;
  const frames = () => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())));
  const rel = (el: Element) => el.getBoundingClientRect().top - box.getBoundingClientRect().top;

  box.scrollTop = 0;
  await frames();
  const stop = parseFloat(getComputedStyle(column).top);
  const natural = rel(column);
  const open = column.getBoundingClientRect().height;
  const least = open - fold.getBoundingClientRect().height - (dock?.getBoundingClientRect().height ?? 0);
  const copy = dock?.querySelector(".pkg-mini") ? dock.firstElementChild!.scrollHeight : 0;
  // What the page holds below the columns' row: a held column's room ends there.
  const below = box.scrollHeight - (grid.getBoundingClientRect().bottom - box.getBoundingClientRect().top + box.scrollTop);
  const room = box.clientHeight - stop - below;
  const end = () => box.scrollHeight - box.clientHeight;

  const problems: string[] = [];
  let steps = 0;
  const check = (target: number) => {
    const at = box.scrollTop;
    const top = rel(column);
    const held = Math.max(stop, natural - at);
    const where = `scroll ${Math.round(at)}`;
    // Folding a column that sets the page's length shortens the page; it never pulls the scroll back.
    if (Math.abs(at - target) > 0.5) problems.push(`${where}: asked for ${Math.round(target)}, the page went to ${Math.round(at)}`);
    if (Math.abs(top - held) > 1) problems.push(`${where}: the column's top is ${Math.round(top)}, a held column's is ${Math.round(held)}`);
    const copyBox = dock?.getBoundingClientRect();
    if (dock && copyBox && copyBox.height > 0.5) {
      const copyTop = rel(dock);
      if (copyTop < stop - 0.5 || copyTop + copyBox.height > box.clientHeight + 0.5) {
        problems.push(`${where}: the pay copy (${Math.round(copyBox.height)}px) stands at ${Math.round(copyTop)}, out of view under the stop line ${stop}`);
      }
    }
  };
  const go = async (target: number) => {
    box.scrollTop = target;
    await frames();
    check(target);
    steps++;
  };
  // Down to the page's end as it stands at each step, then back to the top.
  for (let y = 0; y < end(); y = Math.min(y + step, end())) await go(y);
  await go(end());
  // Stopped at the end: nothing moves once the scroll has.
  const before = rel(column);
  await new Promise((done) => setTimeout(done, 300));
  await frames();
  if (Math.abs(rel(column) - before) > 0.5) problems.push(`at the end: the column moved ${Math.round(rel(column) - before)}px after the scroll stopped`);
  // At the end the handover is over: the panel has wholly left under the bar
  // or the held tabs, and its copy stands whole. A page that ends sooner
  // leaves a strip of the panel showing beside a half-grown copy.
  const panel = main.querySelector<HTMLElement>(".pkg-panel");
  if (panel && dock && dock.offsetParent !== null) {
    const tabs = document.querySelector<HTMLElement>(".jd-tabs");
    const line = tabs ? Math.max(0, rel(tabs) + tabs.getBoundingClientRect().height) : 0;
    const strip = rel(panel) + panel.getBoundingClientRect().height - line;
    if (strip > 0.5) problems.push(`at the end: ${Math.round(strip)}px of the pay panel still shows under the bar`);
    const grown = dock.getBoundingClientRect().height;
    if (grown < copy - 0.5) problems.push(`at the end: the pay copy has grown ${Math.round(grown)} of its ${Math.round(copy)}px`);
  }
  for (let y = box.scrollTop - step; y > 0; y -= step) await go(y);
  await go(0);
  return { stop, room, least, copy, text: main.getBoundingClientRect().height, open, steps, problems };
}, step);

/** Asserts the case is the one it is meant to be, then that every frame held. */
function expectHeld(result: Sweep) {
  expect(result.least + result.copy, `the folded column and its copy fit their room (${result.room}px)`).toBeLessThanOrEqual(result.room);
  expect(result.steps).toBeGreaterThan(20);
  expect(result.problems.slice(0, 5), `${result.problems.length} frame(s) out of place`).toEqual([]);
}

const WINDOWS = [{ width: 1440, height: 900 }, { width: 1728, height: 837 }];

for (const size of WINDOWS) {
  for (const inPipeline of [false, true]) {
    const where = `${inPipeline ? "a role in the pipeline" : "a posting from the Radar"} at ${size.width}x${size.height}`;

    test(`the side column holds through the whole scroll of a short posting: ${where}`, async ({ page, isMobile }) => {
      test.skip(isMobile, "phones are not supported");
      await openPosting(page, { size, inPipeline, text: { kind: "seed" } });
      expectHeld(await sweep(page));
    });

    /* The hardest text: just as tall as the open column. Built from the
       column the browser draws, so a font that sets a line taller or shorter
       moves the text with it. Similar roles on two lines and a text with no
       summary let the text come down to the column's height. */
    test(`the side column holds through the whole scroll of a text as tall as the column: ${where}`, async ({ page, isMobile }) => {
      test.skip(isMobile, "phones are not supported");
      await openPosting(page, { size, inPipeline, text: { kind: "paragraphs", count: 30, summary: false }, longTitles: true });
      const count = await page.evaluate(() => {
        const column = document.querySelector<HTMLElement>(".jd-aside")!;
        const main = column.parentElement!.querySelector<HTMLElement>(".jd-main")!;
        const top = main.getBoundingClientRect().top;
        const tail = main.getBoundingClientRect().bottom;
        const lines = Array.from(main.querySelectorAll<HTMLElement>(".jd-sections *"))
          .filter((el) => el.children.length === 0 && /^Paragraph \d+\./.test(el.textContent ?? ""));
        const last = lines[lines.length - 1].getBoundingClientRect().bottom;
        const open = column.getBoundingClientRect().height;
        // The text's height with n paragraphs: up to the nth, plus what follows the last.
        const fit = lines.findIndex((line) => line.getBoundingClientRect().bottom - top + (tail - last) >= open);
        return fit + 1;
      });
      expect(count, "some paragraphs short of the 30 drawn").toBeGreaterThan(0);
      await openPosting(page, { size, inPipeline, text: { kind: "paragraphs", count, summary: false }, longTitles: true });
      const result = await sweep(page);
      expect(result.text - result.open, "the text leads the open column by less than a paragraph").toBeLessThan(120);
      expectHeld(result);
    });

    test(`the side column holds through the whole scroll of a long posting: ${where}`, async ({ page, isMobile }) => {
      test.skip(isMobile, "phones are not supported");
      await openPosting(page, { size, inPipeline, text: { kind: "paragraphs", count: 30 } });
      expectHeld(await sweep(page, 25));
    });
  }
}

test("the side column holds through the whole scroll of a short posting in a small window", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await openPosting(page, { size: { width: 1024, height: 768 }, inPipeline: false, text: { kind: "seed" } });
  expectHeld(await sweep(page));
});

/* A window taller than the page: the page's foot first stands above the
   window's, and the floor that lets the panel leave is measured again once
   the page reaches past it. */
for (const inPipeline of [false, true]) {
  test(`the side column holds through the whole scroll of a short posting in a tall window: ${inPipeline ? "a role in the pipeline" : "a posting from the Radar"}`, async ({ page, isMobile }) => {
    test.skip(isMobile, "phones are not supported");
    await openPosting(page, { size: { width: 1440, height: 1400 }, inPipeline, text: { kind: "seed" } });
    expectHeld(await sweep(page));
  });
}

test("the side column holds through the whole scroll of a short posting under reduced motion", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await openPosting(page, { size: { width: 1728, height: 837 }, inPipeline: true, text: { kind: "seed" }, reducedMotion: true });
  expectHeld(await sweep(page));
});

test("a short posting with no pay figure still folds More like this once the column is held", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await openPosting(page, { size: { width: 1728, height: 837 }, inPipeline: true, text: { kind: "seed" }, pay: false });
  expectHeld(await sweep(page));
  // Folded by the time the column holds, and open again back at the top.
  const panel = detail(page);
  const box = panel.locator(".cover-scroll");
  await box.evaluate((el) => { el.scrollTop = el.scrollHeight; });
  await expect(panel.locator(".jd-fold")).toHaveAttribute("aria-expanded", "false");
  await expect(panel.locator(".similar-row").first()).toBeHidden();
  await box.evaluate((el) => { el.scrollTop = 0; });
  await expect(panel.locator(".jd-fold")).toHaveAttribute("aria-expanded", "true");
  await expect(panel.locator(".similar-row").first()).toBeVisible();
});

type Views = {
  /** Rows whose foot stands below the window's edge at the top of the page. */
  below: number;
  /** Each row's best view on the way down: the share of it inside the window
   *  and the fold, times the fold's opacity. */
  best: number[];
  /** Whether the open column, at the top of the page, fits its room once held. */
  fits: boolean;
  /** Whether the fold was shut before the scroll ran out. */
  shut: boolean;
};

/** Scrolls the posting down in `step` px steps until More like this has shut,
 *  and gives each of its rows the best view it had on the way. */
const rowViews = (page: Page, step = 5) => page.evaluate(async (step): Promise<Views> => {
  const box = document.querySelector<HTMLElement>(".cover-scroll")!;
  const fold = document.querySelector<HTMLElement>(".similar-fold")!;
  const rows = Array.from(fold.querySelectorAll<HTMLElement>(".similar-row"));
  const frames = () => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())));
  box.scrollTop = 0;
  await frames();
  const edge = () => box.getBoundingClientRect().bottom;
  const below = rows.filter((row) => row.getBoundingClientRect().bottom > edge() + 0.5).length;
  const column = fold.closest<HTMLElement>(".jd-aside")!;
  const fits = column.getBoundingClientRect().height <= box.clientHeight - parseFloat(getComputedStyle(column).top);
  const best = rows.map(() => 0);
  let shut = false;
  for (let y = 0; y <= box.scrollHeight - box.clientHeight; y += step) {
    box.scrollTop = y;
    await frames();
    const clip = fold.getBoundingClientRect();
    const seen = parseFloat(getComputedStyle(fold).opacity);
    rows.forEach((row, i) => {
      const r = row.getBoundingClientRect();
      const inside = Math.max(0, Math.min(r.bottom, clip.bottom, edge()) - Math.max(r.top, clip.top, box.getBoundingClientRect().top));
      best[i] = Math.max(best[i], (inside / r.height) * seen);
    });
    if (clip.height < 0.5) { shut = true; break; }
  }
  return { below, fits, best: best.map((v) => Math.round(v * 100) / 100), shut };
}, step);

/* The case that broke: at the top of the page the list's last rows stand
   below the window's edge. The scroll that brings them up must not be the one
   that folds them: the list stays open until the column is held, where every
   row is in view, and only then hands its place to the pay copy. */
/* The case that broke: at the top of the page the list's last rows stand
   below the window's edge. The scroll that brings them up must not be the one
   that folds them: the list stays open until the column is held, where every
   row is in view, and only then hands its place to the pay copy. Each window
   is short enough for rows to start below its edge and tall enough for the
   held column to show them all; a role in the pipeline has its stage above
   the facts, so its column is taller. */
for (const pay of [true, false]) {
  for (const inPipeline of [false, true]) {
    test(`every row of More like this is seen whole before it folds: ${pay ? "with" : "without"} pay, ${inPipeline ? "a role in the pipeline" : "a posting from the Radar"}`, async ({ page, isMobile }) => {
      test.skip(isMobile, "phones are not supported");
      const size = { width: 1024, height: inPipeline ? 840 : 640 };
      await openPosting(page, { size, inPipeline, pay, text: { kind: "paragraphs", count: 30 } });
      const views = await rowViews(page);
      expect(views.below, "some rows start below the window's edge").toBeGreaterThan(0);
      expect(views.fits, "the open column fits its room once held").toBe(true);
      expect(views.shut, "the list folds on the way down").toBe(true);
      for (const [i, view] of views.best.entries()) expect(view, `row ${i + 1} is seen whole and unfaded`).toBe(1);
    });
  }
}

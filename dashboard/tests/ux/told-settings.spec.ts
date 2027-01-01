/* Settings › AI: What you told your assistant. Drawn while anything is kept,
   with or without Top picks; it deletes nothing before the person answers, and
   Top picks' Remove deletes it only with its own tick. What a browser alone can
   say is here (the requests, the layout, the contrast); what each control does
   is in features/intelligence/ToldCard.test.tsx. */

import AxeBuilder from "@axe-core/playwright";
import type { ToldEverything, ToldItem } from "../../src/api";
import { agentAccessFixture, picksStateFixture, toldItemFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { expect, mockApi, mockGet, test, type Page } from "./fixtures";
import { laidOut, overlapping } from "./geometry";
import { installSettingsRoutes } from "./settingsHarness";
import { healthyState } from "./topPicksHarness";

const TEAM = "I managed 12 engineers in two teams at my last job.";
const LONG = `${"I led the move of our billing system to the cloud, with a budget I answered for. ".repeat(6)}`
  // No space and no hyphen: a browser breaks it only where the style allows a break inside a word.
  + "unbroken".repeat(30);

/** One entry in each state the card draws. */
const EVERY_STATE: ToldItem[] = [
  toldItemFixture({
    id: 1, pinned: true, made_by: "person", host: null,
    earlier: [{ words: "I managed ten people.", told_at: "2026-12-01T12:00:00Z" }],
  }),
  toldItemFixture({ id: 2, words: LONG, host: "codex" }),
  toldItemFixture({ id: 3, words: "I can't relocate before next summer.", told_at_exact: false, role: null }),
  toldItemFixture({ id: 4, words: "My notice period is three months.", hidden: true, role: { job_id: null, title: "Staff Engineer", company: "stripe" } }),
];

/** The AI tab with `items` kept; every write is recorded, and a delete takes
 *  effect as the engine's does. */
async function openWith(page: Page, items: ToldItem[], { picks = false } = {}) {
  let held = items;
  const writes: string[] = [];
  const all = (): ToldEverything => ({ items: held });
  const record = (request: { method: () => string; url: () => string }) => {
    const url = new URL(request.url());
    writes.push(`${request.method()} ${url.pathname}${url.search}`);
  };
  await installSettingsRoutes(page);
  await mockGet(page, "/api/told", (route) => route.fulfill({ json: all() }));
  await mockApi(page, "DELETE", "/api/told/*", (route) => {
    record(route.request());
    const id = Number(new URL(route.request().url()).pathname.split("/").pop());
    held = held.filter((one) => one.id !== id);
    return route.fulfill({ json: all() });
  });
  let state = picks ? healthyState() : picksStateFixture();
  await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: state }));
  await mockApi(page, "DELETE", "/api/picks/setup**", (route) => {
    record(route.request());
    const told = new URL(route.request().url()).searchParams.get("with_told") === "true" ? held.length : 0;
    if (told > 0) held = [];
    state = picksStateFixture();
    return route.fulfill({ json: { briefs: 1, readings: 2, documents: 1, verdicts: 18, told } });
  });
  await page.goto("/settings/intelligence");
  return { writes };
}

const toldCard = (page: Page) => page.getByRole("region", { name: msg("ai-told-card-title") });

test("the list stands on the AI tab without Top picks, and deletes one entry once asked", async ({ page }) => {
  const { writes } = await openWith(page, EVERY_STATE);
  const card = toldCard(page);
  await expect(card.getByText(TEAM)).toBeVisible();
  await expect(page.getByRole("region", { name: msg("shell-nav-top-picks") })).toHaveCount(0);

  const row = card.getByRole("listitem").filter({ hasText: TEAM }).first();
  const dialog = page.getByRole("dialog", { name: msg("ai-told-card-delete-title") });
  await row.getByRole("button", { name: msg("ai-told-card-delete") }).click();
  // A question that must be answered: a press outside does not close it.
  await page.mouse.click(5, 5);
  await expect(dialog.getByText(TEAM)).toBeVisible();
  await dialog.getByRole("button", { name: msg("ai-aim-line-cancel") }).click();
  await expect(dialog).toHaveCount(0);
  expect(writes).toEqual([]);

  await row.getByRole("button", { name: msg("ai-told-card-delete") }).click();
  await dialog.getByRole("button", { name: msg("ai-told-card-delete") }).click();
  await expect(card.getByText(TEAM)).toHaveCount(0);
  expect(writes).toEqual(["DELETE /api/told/1"]);
});

for (const ticked of [false, true]) {
  test(`Remove on Top picks ${ticked ? "deletes" : "leaves"} the list with its tick ${ticked ? "on" : "off"}`, async ({ page }) => {
    const { writes } = await openWith(page, EVERY_STATE, { picks: true });
    await expect(toldCard(page)).toBeVisible();
    const picks = page.getByRole("region", { name: msg("shell-nav-top-picks") });
    await picks.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();
    const dialog = page.getByRole("dialog", { name: msg("ai-top-picks-card-remove-confirm-title") });
    const tick = dialog.getByRole("checkbox", { name: msg("ai-top-picks-card-remove-told") });
    await expect(tick).not.toBeChecked();
    if (ticked) await tick.check();
    await dialog.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();

    await expect(picks).toHaveCount(0);
    await expect(toldCard(page)).toHaveCount(ticked ? 0 : 1);
    expect(writes).toEqual([`DELETE /api/picks/setup${ticked ? "?with_told=true" : ""}`]);
  });
}

test("what a shared kind of data includes is said across the grid, not down the column of its name", async ({ page }) => {
  await openWith(page, EVERY_STATE);
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({
    json: { ...agentAccessFixture, enabled: true, allow_writes: true },
  }));
  await page.reload();
  await page.getByRole("button", { name: msg("ai-access-dialog-title") }).click();
  const dialog = page.getByRole("dialog", { name: msg("ai-access-dialog-title") });
  for (const said of [msg("ai-access-dialog-progress-and-notes-note"), msg("ai-access-dialog-profile-note"), msg("ai-access-dialog-keeping-findings-note")]) {
    const note = dialog.getByRole("cell", { name: said });
    await note.scrollIntoViewIfNeeded();
    await expect(note).toBeVisible();
    const spare = await note.evaluate((el) => el.closest("table")!.clientWidth - el.clientWidth);
    expect(spare, said).toBeLessThan(4);
  }
});

for (const width of [375, 1440, 2000]) {
  test(`long words wrap inside the card and nothing overlaps at ${width}`, async ({ page, isMobile }) => {
    test.skip(isMobile, "the widths are set here");
    await page.setViewportSize({ width, height: 1000 });
    await openWith(page, EVERY_STATE);
    const card = toldCard(page);
    await expect(card.getByText(LONG)).toBeVisible();
    await card.getByRole("button", { name: msg("ai-told-card-earlier", { count: 1 }) }).click();
    await expect(card.getByText("I managed ten people.")).toBeVisible();

    const widths = await card.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
    expect(widths.scroll).toBeLessThanOrEqual(widths.client);
    expect(overlapping(await laidOut(card, ".intel-told-copy, .intel-told-acts > .ui-btn, .intel-told-foot > .ui-btn"))).toEqual([]);
  });
}

for (const theme of ["light", "dark"] as const) {
  test(`the card, its field and its question meet contrast and naming rules (${theme})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await openWith(page, EVERY_STATE);
    const card = toldCard(page);
    const serious = async (scope: string) => (await new AxeBuilder({ page }).include(scope).analyze()).violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("; ")}`);

    await card.getByRole("button", { name: msg("ai-told-card-correct") }).nth(1).click();
    await expect(card.getByRole("textbox", { name: msg("ai-told-card-field") })).toBeFocused();
    expect(await serious("[data-testid='told-card']")).toEqual([]);

    await card.getByRole("button", { name: msg("ai-told-card-delete"), exact: true }).first().click();
    const dialog = page.getByRole("dialog", { name: msg("ai-told-card-delete-title") });
    await expect(dialog).toBeVisible();
    // It fades in: contrast is read once it has settled.
    await expect.poll(() => dialog.evaluate((el) => el.getAnimations({ subtree: true }).every((one) => one.playState === "finished"))).toBe(true);
    expect(await serious("[role='dialog']")).toEqual([]);
  });
}

/* The Features page and the side bar it arranges (docs/decisions/0032).

   What a unit test cannot see: the drag itself, measured against the boxes the
   browser lays out, the launch that opens on Features when nothing else is
   listed, and the one short shake that says the entries can move, which is
   an animation the browser runs or, under reduced motion, does not. */

import type { Locator } from "@playwright/test";
import { expect, test, viewChoices, type Page } from "./fixtures";
import { msg } from "../../src/test/msg";
import { installBoardRoutes } from "./boardHarness";

test.beforeEach(async ({ page, isMobile }) => {
  test.skip(isMobile, "the dock is a strip of places, not the side bar the page arranges");
  await installBoardRoutes(page);
});

const rail = (page: Page) => page.getByRole("navigation", { name: msg("shell-rail-aria") });

/** The names the side bar shows in each group, in the order it draws them. */
async function railNames(page: Page) {
  const names = (group: string) =>
    rail(page)
      .locator(`[data-group="${group}"] .rail-item:visible`)
      .evaluateAll((items) => items.map((item) => item.getAttribute("aria-label")));
  return { top: await names("top"), foot: await names("foot") };
}

const NEW_INSTALL = {
  top: [
    msg("shell-nav-radar"), msg("shell-nav-top-picks"), msg("shell-nav-pipeline"), msg("shell-nav-features"),
  ],
  foot: [msg("shell-nav-profile"), msg("shell-nav-settings"), msg("shell-theme-aria")],
};

const DEFAULT_ORDER = {
  top: ["radar", "top-picks", "pipeline", "insights", "companies", "duplicates", "notifications"],
  foot: ["profile", "settings", "theme"],
};

const inMenu = (page: Page, name: string) =>
  page.getByRole("checkbox", { name: msg("features-in-menu", { name }) });

/** Drags one side bar entry by the pointer and drops it in the gap above
 *  another, the way a person does: press, travel past the lift distance,
 *  release. `grip` is where the press lands when it is not the entry's own
 *  control. */
async function dragAbove(page: Page, entry: string, target: string, grip?: Locator) {
  const from = await (grip ?? rail(page).locator(`[data-handle="${entry}"]`)).boundingBox();
  const to = await rail(page).locator(`[data-handle="${target}"]`).boundingBox();
  expect(from && to, `${entry} or ${target} is not on the side bar`).toBeTruthy();
  await page.mouse.move(from!.x + from!.width / 2, from!.y + from!.height / 2);
  await page.mouse.down();
  await page.mouse.move(from!.x + from!.width / 2, from!.y + from!.height / 2 + 12, { steps: 3 });
  await page.mouse.move(to!.x + to!.width / 2, to!.y + 3, { steps: 12 });
  await expect(rail(page).locator(".rail-drop")).toBeVisible();
  await page.mouse.up();
}

test("a new install's side bar lists the work, the person at the foot, and Features last in the top group", async ({ page }) => {
  await viewChoices(page);
  await page.goto("/");
  await expect(rail(page).getByRole("link", { name: msg("shell-nav-features"), exact: true })).toBeVisible();
  expect(await railNames(page)).toEqual(NEW_INSTALL);
  // Research and upkeep wait on the Features page, switched off.
  await page.goto("/features");
  await expect(inMenu(page, "Insights")).not.toBeChecked();
  await expect(inMenu(page, "Companies")).not.toBeChecked();
  await expect(inMenu(page, "Duplicates")).not.toBeChecked();
  await expect(inMenu(page, "Notifications")).not.toBeChecked();
  await expect(inMenu(page, "Radar")).toBeChecked();
});

test("the Features page's switches change the side bar at once and still hold after a reload", async ({ page }) => {
  const held = await viewChoices(page);
  await page.goto("/features");
  await inMenu(page, "Duplicates").check();
  await inMenu(page, "Radar").uncheck();
  const duplicates = rail(page).getByRole("link", { name: msg("shell-nav-duplicates"), exact: true });
  await expect(duplicates).toBeVisible();
  await expect(rail(page).getByRole("link", { name: msg("shell-nav-radar"), exact: true })).toHaveCount(0);
  await expect.poll(() => [held["sidebar.duplicates"], held["sidebar.radar"]]).toEqual([true, false]);

  await page.reload();
  await expect(duplicates).toBeVisible();
  const names = await railNames(page);
  expect(names.top).not.toContain(msg("shell-nav-radar"));
  expect(names.top.slice(-1)[0]).toBe(msg("shell-nav-features"));
  expect(names.top).toContain(msg("shell-nav-duplicates"));
});

test("with every entry off the app opens on Features, and the side bar still holds the way back", async ({ page }) => {
  const off = Object.fromEntries(
    ["radar", "top-picks", "pipeline", "insights", "companies", "duplicates", "notifications", "profile", "settings", "theme"]
      .map((id) => [`sidebar.${id}`, false]),
  );
  await viewChoices(page, off);
  await page.goto("/");
  await expect(page).toHaveURL(/\/features$/);
  await expect(page.getByRole("heading", { level: 1, name: msg("shell-nav-features") })).toBeVisible();
  expect(await railNames(page)).toEqual({ top: [msg("shell-nav-features")], foot: [] });
  // No rule over nothing: the short rule only closes a top group that has entries.
  await expect(rail(page).locator(".rail-sep")).toHaveCount(0);
});

test("with only the Radar off, a launch opens the Radar", async ({ page }) => {
  await viewChoices(page, { "sidebar.radar": false });
  await page.goto("/");
  await expect(rail(page).getByRole("link", { name: msg("shell-nav-features"), exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
});

test("a place off the side bar still opens from its row on the page and from its address", async ({ page }) => {
  await viewChoices(page);
  await page.goto("/features");
  await page.getByRole("link", { name: msg("features-open-place", { name: "Duplicates" }) }).click();
  await expect(page).toHaveURL(/\/review$/);
  await expect(rail(page).getByRole("link", { name: msg("shell-nav-duplicates"), exact: true })).toHaveCount(0);

  await page.goto("/notifications");
  await expect(page.getByRole("heading", { level: 1, name: msg("shell-nav-notifications") })).toBeVisible();
});

test("arrange mode moves an entry by dragging, across the two groups too, and the order holds after a reload", async ({ page }) => {
  const held = await viewChoices(page, { "sidebar.insights": true, "sidebar.companies": true });
  await page.goto("/features");
  await page.getByRole("button", { name: msg("features-arrange") }).click();
  await expect(rail(page)).toHaveClass(/arranging/);

  await dragAbove(page, "insights", "radar");
  await expect.poll(() => (held["sidebar.order"] as typeof DEFAULT_ORDER | undefined)?.top.slice(0, 2)).toEqual(["insights", "radar"]);
  await dragAbove(page, "settings", "radar");
  await expect.poll(() => held["sidebar.order"]).toEqual({
    top: ["insights", "settings", "radar", "top-picks", "pipeline", "companies", "duplicates", "notifications"],
    foot: ["profile", "theme"],
  });
  // Still on the page: a press that became a drag opened nothing.
  await expect(page).toHaveURL(/\/features$/);

  await page.getByRole("button", { name: msg("features-arrange-done") }).click();
  await expect(rail(page)).not.toHaveClass(/arranging/);
  await page.reload();
  expect(await railNames(page)).toEqual({
    top: [
      msg("shell-nav-insights"), msg("shell-nav-settings"), msg("shell-nav-radar"), msg("shell-nav-top-picks"),
      msg("shell-nav-pipeline"), msg("shell-nav-companies"), msg("shell-nav-features"),
    ],
    foot: [msg("shell-nav-profile"), msg("shell-theme-aria")],
  });
});

test("arrange mode works on the expanded side bar, by drag and by the arrow keys", async ({ page }) => {
  const held = await viewChoices(page, { "sidebar.expanded": true, "sidebar.companies": true });
  await page.goto("/features");
  await expect(rail(page)).toHaveClass(/expanded/);
  await page.getByRole("button", { name: msg("features-arrange") }).click();
  await expect(rail(page).locator(".rail-grip").first()).toBeVisible();

  await dragAbove(page, "companies", "top-picks");
  await expect.poll(() => (held["sidebar.order"] as typeof DEFAULT_ORDER | undefined)?.top.slice(0, 3))
    .toEqual(["radar", "companies", "top-picks"]);

  await rail(page).locator('[data-handle="profile"]').focus();
  await page.keyboard.press("ArrowUp");
  await expect.poll(() => (held["sidebar.order"] as typeof DEFAULT_ORDER | undefined)?.foot).toEqual(["settings", "theme"]);
  await expect(rail(page).locator('[data-handle="profile"]')).toBeFocused();
  // Features is the fixed end of the top group: nothing lands after it.
  const top = await railNames(page);
  expect(top.top.slice(-2)).toEqual([msg("shell-nav-profile"), msg("shell-nav-features")]);
});

test("in arrange mode a press on one of the Pipeline's views takes hold of the Pipeline and opens nothing", async ({ page }) => {
  const held = await viewChoices(page, { "sidebar.expanded": true });
  await page.goto("/features");
  await page.getByRole("button", { name: msg("features-arrange") }).click();
  const board = rail(page).getByRole("link", { name: msg("shell-tab-pipeline-board"), exact: true });
  await board.click();
  await expect(page).toHaveURL(/\/features$/);
  await expect(rail(page)).toHaveClass(/arranging/);

  // The views hang under the star, so the group moves by any of its rows.
  await dragAbove(page, "pipeline", "radar", board);
  await expect.poll(() => (held["sidebar.order"] as typeof DEFAULT_ORDER | undefined)?.top.slice(0, 3))
    .toEqual(["pipeline", "radar", "top-picks"]);
  await expect(page).toHaveURL(/\/features$/);

  // Out of the mode a view opens as it always does.
  await page.getByRole("button", { name: msg("features-arrange-done") }).click();
  await board.click();
  await expect(page).toHaveURL(/\/pipeline\/board$/);
});

/** Watches the side bar for the arrange cue, from before the press that opens
 *  arrange mode, and keeps the animation it ran. */
async function watchCue(page: Page) {
  await page.evaluate(() => {
    const nav = document.querySelector(".nav-rail")!;
    const seen = { cued: false, animation: "" };
    (window as unknown as { cue: typeof seen }).cue = seen;
    new MutationObserver(() => {
      if (!nav.classList.contains("cue-settle") || seen.cued) return;
      seen.cued = true;
      const item = nav.querySelector(".rail-item.can-move");
      seen.animation = item ? getComputedStyle(item).animationName : "";
    }).observe(nav, { attributes: true, attributeFilter: ["class"] });
  });
  return () => page.evaluate(() => (window as unknown as { cue: { cued: boolean; animation: string } }).cue);
}

test("arrange mode opens with one short shake of the entries that move", async ({ page }) => {
  await viewChoices(page);
  await page.goto("/features");
  await expect(rail(page)).toBeVisible();
  const cue = await watchCue(page);
  await page.getByRole("button", { name: msg("features-arrange") }).click();
  await expect.poll(cue).toEqual({ cued: true, animation: "rail-settle" });
  // Once: the cue is gone while the mode stays open.
  await expect(rail(page)).not.toHaveClass(/cue-settle/);
  await expect(rail(page)).toHaveClass(/arranging/);
});

test("arrange mode opens without the shake under reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await viewChoices(page);
  await page.goto("/features");
  await expect(rail(page)).toBeVisible();
  const cue = await watchCue(page);
  await page.getByRole("button", { name: msg("features-arrange") }).click();
  await expect(rail(page)).toHaveClass(/arranging/);
  // The cue would have started and ended inside this window.
  await page.waitForTimeout(900);
  expect(await cue()).toEqual({ cued: false, animation: "" });
  const animation = await rail(page).locator(".rail-item.can-move").first().evaluate((item) => getComputedStyle(item).animationName);
  expect(animation).toBe("none");
});

test("restoring the default menu puts back a new install's set and order", async ({ page }) => {
  const held = await viewChoices(page, {
    "sidebar.radar": false,
    "sidebar.duplicates": true,
    "sidebar.order": { top: ["settings", "duplicates"], foot: ["theme", "profile"] },
  });
  await page.goto("/features");
  await expect(inMenu(page, "Duplicates")).toBeChecked();
  await page.getByRole("button", { name: msg("features-restore") }).click();
  await expect(page.getByText(msg("features-restored"))).toBeVisible();
  await expect.poll(() => held["sidebar.order"]).toEqual(DEFAULT_ORDER);
  expect(await railNames(page)).toEqual(NEW_INSTALL);
  await expect(inMenu(page, "Duplicates")).not.toBeChecked();
});

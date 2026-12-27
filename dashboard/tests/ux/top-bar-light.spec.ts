import { expect, test, viewChoices, type Page } from "./fixtures";
import { statusFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { installBoardRoutes, twoJobList } from "./boardHarness";
import { installEveryRoute } from "./routesHarness";

/* The light out of his corner: he jumps into the free part of the top bar and plays there. The bar
   must work as if he were not in it. He is decoration, so these find him by his class. */

const figure = (page: Page) => page.locator(".top-bar-light-figure");
const body = (page: Page) => page.locator(".top-bar-light-body");
const corner = (page: Page) => page.locator(".rail-brand [data-brand-mark]");
const quiet = { ...statusFixture, running: false, jobs: [] };

test.skip(({ isMobile }) => isMobile, "The rail he starts from is not drawn on a phone.");

async function open(page: Page, url = "/", status: unknown = quiet) {
  await installBoardRoutes(page);
  await installEveryRoute(page);
  await page.route("/api/status", (route) => route.fulfill({ json: status }));
  await page.clock.install();
  await page.goto(url);
  await expect(corner(page)).toBeVisible();
  // His code comes after the first screen's own.
  await expect(page.locator(".top-bar-light")).toBeAttached();
}

/** Lets the page's clock run until he stands in the bar. */
async function comesOut(page: Page) {
  await expect.poll(async () => {
    await page.clock.runFor(1_000);
    return figure(page).isVisible();
  }, { timeout: 15_000 }).toBe(true);
  await page.clock.runFor(4_000);
}

/** His light and his lantern against everything the bar says or offers. */
const covers = (page: Page) => page.evaluate(() => {
  const him = document.querySelector(".top-bar-light-figure")!.getBoundingClientRect();
  if (him.width === 0 || him.bottom <= 0) return [];
  return [...document.querySelectorAll(".topbar > :not(.route-spacer):not(.mobile-brand)")]
    .filter((item) => {
      const box = item.getBoundingClientRect();
      return box.width > 0 && box.left < him.right && box.right > him.left && box.top < him.bottom && box.bottom > him.top;
    })
    .map((item) => item.className);
});

test("he jumps from his corner into the bar and never covers its title or its controls", async ({ page }) => {
  // A long title on the narrowest desktop window: the least room he gets.
  await page.setViewportSize({ width: 1024, height: 700 });
  // What he does next is chance: the same chance each run, so that he gets about in the time watched.
  await page.addInitScript(() => {
    let n = 7;
    Math.random = () => (n = (n * 16807) % 2147483647) / 2147483647;
  });
  await open(page, "/settings/companies");
  await expect(corner(page)).not.toHaveAttribute("data-away");
  const widths = () => page.locator(".topbar > *").evaluateAll((items) => items.map((item) => {
    const box = item.getBoundingClientRect();
    return [Math.round(box.left), Math.round(box.width)];
  }));
  const before = await widths();
  await expect.poll(async () => {
    await page.clock.runFor(500);
    return figure(page).isVisible();
  }, { timeout: 15_000 }).toBe(true);

  const places = new Set<string>();
  for (let n = 0; n < 500 && places.size < 30; n++) {
    await page.clock.runFor(n < 60 ? 50 : 400);
    expect(await covers(page)).toEqual([]);
    places.add(await figure(page).evaluate((node) => (node as HTMLElement).style.transform));
  }
  expect(places.size, "he moved about").toBe(30);
  expect(await widths(), "and nothing in the bar moved for him").toEqual(before);
});

test("the bar's controls take a click while he is out, and his layer takes none", async ({ page }) => {
  await open(page);
  await comesOut(page);
  await expect(corner(page)).toHaveAttribute("data-away");
  await page.getByRole("button", { name: msg("shell-palette-open-aria") }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  // Beside his body, where only his glow is, a press goes to the bar.
  const him = (await figure(page).boundingBox())!;
  const under = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.closest(".topbar, .top-bar-light")?.className, [him.x + 1, him.y + 4]);
  expect(under).toBe("topbar");
});

test("a right click keeps him still where he is, and a reload keeps the choice", async ({ page }) => {
  const saved = await viewChoices(page);
  await open(page);
  await comesOut(page);
  await body(page).click({ button: "right" });
  const menu = page.getByRole("dialog", { name: msg("light-menu-aria") });
  // Two choices, never the one in force: he is seen playing.
  await expect(menu.getByRole("button")).toHaveText([msg("light-still"), msg("light-corner")]);
  await menu.getByRole("button", { name: msg("light-still") }).click();
  await expect(menu).toHaveCount(0);
  await expect.poll(() => saved["top-bar.light"]).toBe("still");
  await page.clock.runFor(1_000);
  const at = await figure(page).evaluate((node) => (node as HTMLElement).style.transform);
  await page.clock.runFor(120_000);
  expect(await figure(page).evaluate((node) => (node as HTMLElement).style.transform)).toBe(at);

  await page.reload();
  await expect(page.locator(".top-bar-light")).toBeAttached();
  // Sooner than he would jump: he is there as the page opens.
  await expect.poll(async () => {
    await page.clock.runFor(100);
    return figure(page).isVisible();
  }, { timeout: 5_000, intervals: [100] }).toBe(true);
  await expect(corner(page)).toHaveAttribute("data-away");
});

test("back to the icon: he is in his corner after a reload too, and the menu there lets him out again", async ({ page }) => {
  const saved = await viewChoices(page);
  await open(page);
  await comesOut(page);
  await body(page).click({ button: "right" });
  await page.getByRole("button", { name: msg("light-corner") }).click();
  await expect.poll(() => saved["top-bar.light"]).toBe("corner");
  await page.clock.runFor(4_000);
  await expect(figure(page)).toBeHidden();
  await expect(corner(page)).not.toHaveAttribute("data-away");

  await page.reload();
  await expect(page.locator(".top-bar-light")).toBeAttached();
  await page.clock.runFor(120_000);
  await expect(figure(page)).toBeHidden();

  // At once: sooner than he leaves by himself, on a clock that only this test moves.
  await page.clock.pauseAt(new Date(Date.now() + 3_600_000));
  await corner(page).click({ button: "right" });
  await page.getByRole("button", { name: msg("light-plays") }).click();
  await expect.poll(() => saved["top-bar.light"]).toBe("plays");
  await page.clock.runFor(1_000);
  await expect(figure(page)).toBeVisible();
});

test("under reduced motion he stays the still icon", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page);
  await page.clock.runFor(120_000);
  await expect(figure(page)).toBeHidden();
  await expect(corner(page)).not.toHaveAttribute("data-away");
});

test("there is one of him: while a page shows him he keeps to his corner", async ({ page }) => {
  await open(page, "/compare");
  await expect(page.locator(".empty .ui-light")).toBeVisible();
  await page.clock.runFor(120_000);
  await expect(figure(page)).toBeHidden();
});

test("beside an open role he is in his corner, also when his code comes after the role", async ({ page }) => {
  await page.route(/TopBarLight/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    await route.continue();
  });
  await installBoardRoutes(page);
  await installEveryRoute(page);
  await page.route("/api/status", (route) => route.fulfill({ json: quiet }));
  await page.route("/api/jobs?**", (route) => route.fulfill({ json: twoJobList }));
  await page.clock.install();
  await page.goto("/");
  await page.getByText(twoJobList.items[0].title).first().click();
  await expect(page.locator(".workspace")).toHaveAttribute("inert", "");
  await expect(page.locator(".top-bar-light")).toBeAttached({ timeout: 10_000 });
  await page.clock.runFor(60_000);
  await expect(figure(page)).toBeHidden();
  await expect(corner(page)).not.toHaveAttribute("data-away");
});

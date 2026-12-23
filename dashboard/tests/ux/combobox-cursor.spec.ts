/* THE KEYBOARD'S PLACE IN A LIST WEARS THE ONE RING. In the command
   palette and in FilterSelect, focus stays in the field (or, with no field,
   on the list) and the option a keyboard user is on is marked by `aria-activedescendant` (FilterSelect) or
   `aria-selected` (the palette). Enter acts on that option, so it is the
   keyboard's position. A tint (a hover grey, a gold wash) sits far under the
   3:1 against the list that a focus indicator needs (WCAG 1.4.11), so it
   wears the app's one ring, drawn inside, and no other option does. */

import type { Locator } from "@playwright/test";
import { levelGuideFixture } from "../../src/test/fixtures";
import { expect, test, type Page } from "./fixtures";
import { installEveryRoute } from "./routesHarness";
import { installSettingsRoutes } from "./settingsHarness";

test.beforeEach(async ({ page }) => {
  await installEveryRoute(page);
  await installSettingsRoutes(page);
});

async function ring(page: Page, option: Locator) {
  const gold = await page.evaluate(() => {
    const probe = document.body.appendChild(document.createElement("span"));
    probe.style.color = "var(--app-action)";
    const value = getComputedStyle(probe).color;
    probe.remove();
    return value;
  });
  const cs = await option.evaluate((el) => {
    const s = getComputedStyle(el);
    return { style: s.outlineStyle, width: parseFloat(s.outlineWidth), color: s.outlineColor, offset: parseFloat(s.outlineOffset) };
  });
  return { ...cs, gold };
}

for (const theme of ["light", "dark"] as const) {
  test(`the palette's active option wears the one ring, and only it does (${theme})`, async ({ page, isMobile }) => {
    test.skip(isMobile, "the palette is a keyboard surface");
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    await page.goto("/");
    // The shell listens once it has rendered (the palette readiness rule).
    await expect(page.getByRole("article").first()).toBeVisible({ timeout: 15_000 });
    await page.keyboard.press("ControlOrMeta+k");
    const palette = page.getByRole("dialog", { name: "Command palette" });
    await expect(palette).toBeVisible();
    await page.keyboard.press("ArrowDown");
    const active = palette.getByRole("option", { selected: true });
    await expect(active).toHaveCount(1);
    await expect.poll(async () => (await ring(page, active)).style).toBe("solid");
    const r = await ring(page, active);
    expect(r.width).toBeGreaterThanOrEqual(2);
    expect(r.color).toBe(r.gold);
    expect(r.offset).toBeLessThan(0);
    const other = palette.getByRole("option", { selected: false }).first();
    expect((await ring(page, other)).style).toBe("none");
    // Focus stays in the field, and the field draws no ring of its own: the
    // dialog shows one ring, on the option Enter runs.
    await expect(page.getByLabel("Command query")).toBeFocused();
    const ringed = await palette.evaluate((root) =>
      [root, ...root.querySelectorAll("*")]
        .filter((el) => getComputedStyle(el).outlineStyle !== "none")
        .map((el) => el.getAttribute("role") ?? el.tagName.toLowerCase()));
    expect(ringed).toEqual(["option"]);
  });

  test(`FilterSelect's active option wears the one ring, and only it does (${theme})`, async ({ page, isMobile }) => {
    test.skip(isMobile, "the list is a keyboard surface");
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    await page.goto("/statistics/overview");
    const trigger = page.locator(".ui-filterselect-trigger").first();
    await expect(trigger).toBeVisible();
    await trigger.click();
    const list = page.getByRole("listbox").first();
    await expect(list).toBeVisible();
    // The focused element names the active option: the search box when there
    // is one, else the list. The arrows move it.
    const focused = page.locator(":focus");
    await expect(focused).toHaveAttribute("aria-activedescendant", /.+/);
    const first = await focused.getAttribute("aria-activedescendant");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowDown");
    await expect(focused).not.toHaveAttribute("aria-activedescendant", first!);
    const id = await focused.getAttribute("aria-activedescendant");
    const active = page.locator(`[id="${id}"]`);
    await expect(active).toHaveRole("option");
    await expect.poll(async () => (await ring(page, active)).style).toBe("solid");
    const r = await ring(page, active);
    expect(r.width).toBeGreaterThanOrEqual(2);
    expect(r.color).toBe(r.gold);
    expect(r.offset).toBeLessThan(0);
    const others = await list.getByRole("option").evaluateAll((els, activeId) =>
      els.filter((e) => e.id !== activeId).map((e) => getComputedStyle(e).outlineStyle), id);
    expect(new Set(others)).toEqual(new Set(["none"]));
  });
}

/* A picker opened by the keyboard gives the keyboard its place back. The
   field or the list that held focus goes with the panel, so focus not handed
   to the button falls on the page and the next Tab starts from its top. */
for (const { kind, path, searched } of [
  { kind: "with a search", path: "/statistics/overview", searched: true },
  { kind: "without a search", path: "/statistics/levels", searched: false },
]) {
  test(`Escape closes a picker ${kind} and leaves the keyboard on its button`, async ({ page, isMobile }) => {
    test.skip(isMobile, "the list is a keyboard surface");
    await page.route("/api/statistics/levels", (route) => route.fulfill({ json: levelGuideFixture }));
    await page.route("/api/settings", (route) => route.fulfill({ json: { enabled_role_tracks: [] } }));
    await page.goto(path);
    const trigger = page.locator(".ui-filterselect-trigger").first();
    await trigger.focus();
    await page.keyboard.press("Enter");
    const panel = page.locator(".ui-filterselect-pop");
    await expect(panel.getByRole(searched ? "combobox" : "listbox")).toBeFocused();
    await page.keyboard.press("ArrowDown");
    if (!searched) {
      // The list holds focus and draws no ring: the option Enter acts on does.
      const ringed = await panel.evaluate((root) =>
        [root, ...root.querySelectorAll("*")]
          .filter((el) => getComputedStyle(el).outlineStyle !== "none")
          .map((el) => el.getAttribute("role") ?? el.tagName.toLowerCase()));
      expect(ringed).toEqual(["option"]);
    }
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(trigger).toBeFocused();
    expect((await ring(page, trigger)).style).toBe("solid");
  });
}

const SECTORS = [
  "faang", "ai", "technology", "gaming", "consulting", "fintech", "quant",
  "cybersecurity", "cloud-data-devtools", "semiconductors", "robotics", "consumer",
];

/* In a window too short for the list, the option the arrows reach scrolls into
   sight, ring and all, and the options that slide under a resting pointer
   leave the highlight where the keyboard put it. */
test("the arrows keep the active option in sight, whatever the pointer rests on", async ({ page, isMobile }) => {
  test.skip(isMobile, "the list is a keyboard surface");
  await page.route("/api/statistics/levels", (route) => route.fulfill({ json: levelGuideFixture }));
  await page.route("/api/settings", (route) => route.fulfill({ json: { enabled_role_tracks: [] } }));
  await page.route("/api/companies/discovery", (route) => route.fulfill({ json: {
    sectors: SECTORS.map((slug) => ({ slug, display: slug, description: "", companies: [] })), companies: [],
  } }));
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/statistics/levels");
  await page.locator(".levels-sector").click();
  const list = page.getByRole("listbox");
  await expect(list).toBeVisible();
  expect(await list.evaluate((el) => el.scrollHeight - el.clientHeight), "the list scrolls").toBeGreaterThan(0);
  const box = (await list.boundingBox())!;
  await page.mouse.move(box.x + 40, box.y + 20);
  await page.mouse.move(box.x + 60, box.y + 24);
  await page.keyboard.press("End");
  const last = list.getByRole("option").last();
  await expect(last).toBeInViewport({ ratio: 1 });
  // The browser reports the pointer's new option a frame or two after the scroll.
  await page.evaluate(() => new Promise((done) => setTimeout(done, 200)));
  await expect(page.locator(":focus")).toHaveAttribute("aria-activedescendant", (await last.getAttribute("id"))!);
});

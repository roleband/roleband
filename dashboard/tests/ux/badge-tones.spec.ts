/* ONE BADGE TONE TABLE. ui/Badge.css maps each tone to its channel
   colours, and no scope may restate the table: a restated copy drifts from
   the primitive, so a solid danger badge's ink and a warning outline's line
   would be one colour in one screen family and another in the next. The same
   badge, placed in each screen family that renders badges and in an overlay,
   must paint the same, and paint the primitive's tokens. The welcome screen
   renders none, so it never loads Badge's sheet and is not a family here. The source half is settings-doorway.test.ts ("declared
   once, in Badge's own sheet"). */

import { expect, test, type Page } from "./fixtures";
import { installEveryRoute } from "./routesHarness";
import { installSettingsRoutes } from "./settingsHarness";

test.beforeEach(async ({ page }) => {
  await installEveryRoute(page);
  await installSettingsRoutes(page);
});

const FAMILIES: [string, string][] = [
  ["Board", "/"],
  ["Settings", "/settings/schedule"],
];

/** A danger/solid and a warning/outline badge, as ui/Badge renders them,
 *  placed in the screen's main region and in an overlay portal. */
async function paint(page: Page, where: "main" | "overlay") {
  return page.evaluate((where) => {
    const host =
      where === "main"
        ? (document.querySelector("main") as HTMLElement)
        : Object.assign(document.body.appendChild(document.createElement("div")), {
            className: "ui-overlay app-overlay",
          });
    const box = document.createElement("div");
    box.innerHTML =
      '<span class="ui-badge ui-badge-danger ui-badge-solid ui-badge-md">3</span>' +
      '<span class="ui-badge ui-badge-warning ui-badge-outline ui-badge-md">w</span>' +
      '<span data-probe style="color: var(--app-danger-ink); border-top: 1px solid var(--app-warning-line)"></span>';
    host.appendChild(box);
    const [danger, warning, probe] = Array.from(box.children) as HTMLElement[];
    const out = {
      dangerInk: getComputedStyle(danger).color,
      warningLine: getComputedStyle(warning).boxShadow,
      tokenInk: getComputedStyle(probe).color,
      tokenLine: getComputedStyle(probe).borderTopColor,
    };
    box.remove();
    return out;
  }, where);
}

for (const theme of ["light", "dark"] as const) {
  test(`a badge paints Badge's own tones on every screen and in an overlay (${theme})`, async ({ page, isMobile }) => {
    test.skip(isMobile, "a cascade fact, the same at every width");
    await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
    let first: Awaited<ReturnType<typeof paint>> | null = null;
    for (const [family, path] of FAMILIES) {
      await page.goto(path);
      await expect(page.locator("main").first()).toBeVisible();
      for (const where of ["main", "overlay"] as const) {
        const p = await paint(page, where);
        // The primitive's own tokens: the danger ink pair, the warning line.
        expect(p.dangerInk, `${family} ${where}: danger badge ink`).toBe(p.tokenInk);
        expect(p.warningLine, `${family} ${where}: warning outline`).toContain(p.tokenLine);
        first ??= p;
        expect(p, `${family} ${where} paints a badge differently`).toEqual(first);
      }
    }
  });
}

/* ONE BADGE WIDTH. A badge is as wide as its content and its padding, the
   same space on its left and right, wherever a screen places it: a column or
   a grid that stretches its children leaves it at its own width. A badge a
   caller widens keeps its content centred. The workbench shows the same in
   Primitives/Badge, Anatomy and Any layout. */

/** For each badge drawn: how much wider it is than its content and padding,
 *  and the space left and right of its content. */
async function fit(page: Page, scope = "body") {
  return page.evaluate((scope) => {
    const range = document.createRange();
    return Array.from(document.querySelectorAll<HTMLElement>(`${scope} .ui-badge`))
      .filter((badge) => badge.getClientRects().length > 0)
      .map((badge) => {
        const style = getComputedStyle(badge);
        const edge = (side: "Left" | "Right") =>
          parseFloat(style[`padding${side}`]) + parseFloat(style[`border${side}Width`]);
        range.selectNodeContents(badge);
        const content = range.getBoundingClientRect();
        const box = badge.getBoundingClientRect();
        return {
          text: badge.textContent?.trim() ?? "",
          extra: Math.round(box.width - (content.width + edge("Left") + edge("Right"))),
          left: content.left - box.left,
          right: box.right - content.right,
        };
      });
  }, scope);
}

/** A badge placed as each layout's only child, as ui/Badge renders it. */
async function place(page: Page, layouts: Record<string, string>, badgeStyle = "") {
  await page.evaluate(({ layouts, badgeStyle }) => {
    const host = document.querySelector("main")!.appendChild(document.createElement("div"));
    host.dataset.placed = "";
    for (const [name, layout] of Object.entries(layouts)) {
      const box = host.appendChild(document.createElement("div"));
      box.setAttribute("style", `width: 400px; ${layout}`);
      box.innerHTML = `<span class="ui-badge ui-badge-danger ui-badge-tint ui-badge-sm" style="${badgeStyle}">${name}</span>`;
    }
  }, { layouts, badgeStyle });
}

const SCREENS = [
  "/",
  "/pipeline/board",
  "/pipeline/list",
  "/company/openai/job/101?tab=workspace",
  "/settings/schedule",
  "/settings/intelligence/activity",
  "/features",
  "/statistics",
];

test("a badge is as wide as its content and padding, the same on both sides, on every screen and in a layout that stretches", async ({ page, isMobile }) => {
  test.skip(isMobile, "a layout fact, the same at every width");
  let seen = 0;
  for (const path of SCREENS) {
    await page.goto(path);
    await expect(page.locator("main").first()).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    for (const badge of await fit(page)) {
      seen += 1;
      expect(badge.extra, `${path}: "${badge.text}" is wider than its content and padding`).toBeLessThanOrEqual(1);
      expect(Math.abs(badge.left - badge.right), `${path}: "${badge.text}" sits off centre`).toBeLessThanOrEqual(1);
    }
  }
  expect(seen, "the screens drew badges to measure").toBeGreaterThan(0);

  await place(page, {
    "flex column": "display: flex; flex-direction: column",
    grid: "display: grid",
    "flex row, stretched": "display: flex; align-items: stretch",
  });
  const placed = await fit(page, "[data-placed]");
  expect(placed.map((badge) => badge.text)).toEqual(["flex column", "grid", "flex row, stretched"]);
  for (const badge of placed) expect(badge.extra, `${badge.text}: the layout stretched the badge`).toBeLessThanOrEqual(1);

  // The control: a badge its caller widens is caught as wider than its
  // content, and its content stays centred in it.
  await page.evaluate(() => document.querySelector("[data-placed]")!.remove());
  await place(page, { widened: "display: block" }, "width: 300px");
  const [widened] = await fit(page, "[data-placed]");
  expect(widened.extra, "a widened badge measures wider than its content").toBeGreaterThan(100);
  expect(Math.abs(widened.left - widened.right), "and keeps its content centred").toBeLessThanOrEqual(1);
});

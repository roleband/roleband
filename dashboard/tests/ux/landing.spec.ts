/* A link inside the app that sends the person somewhere to do one thing lands
   on it: the section that holds it is scrolled to the top of its screen, and
   the control they came for takes focus. Each case opens the place by the
   link's own address, at a window where the place is not the first thing on
   its screen, and checks both. The same address without its place leaves the
   screen at its top with nothing focused. */

import type { Locator, Page } from "@playwright/test";
import { expect, mockApi, mockGet, test } from "./fixtures";
import { agentAccessFixture } from "../../src/test/fixtures";
import { installCompanyRegisterRoutes, installSettingsRoutes, intelligenceFit } from "./settingsHarness";
import { msg } from "../../src/test/msg";

test.beforeEach(async ({ page }) => {
  await installSettingsRoutes(page);
  await page.setViewportSize({ width: 1440, height: 900 });
});

/** Where the section stands in its screen's scroller: its top within the
 *  scroller's top fifth (under any sticky toolbar), or the scroller at its end
 *  with the section wholly in view, and the screen scrolled to get there. */
async function expectLanded(section: Locator) {
  await expect.poll(() => section.evaluate((el) => {
    const main = el.closest<HTMLElement>(".main")!;
    const box = main.getBoundingClientRect();
    const own = el.getBoundingClientRect();
    const atEnd = main.scrollTop + main.clientHeight >= main.scrollHeight - 1;
    const nearTop = own.top >= box.top - 1 && own.top - box.top <= box.height / 5;
    const whole = own.top >= box.top - 1 && own.bottom <= box.bottom + 1;
    return main.scrollTop > 0 && (nearTop || (atEnd && whole));
  }), "the section stands at the top of its screen").toBe(true);
}

const scrolledTo = (page: Page) => page.locator(".main").first().evaluate((el) => el.scrollTop);

/** Holds the Fit ranking card's answer until the test lets it through, so the
 *  card above grows exactly when the case needs it to. */
async function holdFit(page: Page): Promise<() => void> {
  let release!: () => void;
  const released = new Promise<void>((done) => { release = done; });
  await mockGet(page, "/api/intelligence/fit", async (route) => {
    await released;
    await route.fulfill({ json: intelligenceFit });
  });
  return release;
}

/** The ranking has drawn: the card above stands at its full height. */
const fitDrawn = (page: Page) => expect(page.locator(".intel-field-svg")).toBeVisible();

test("Connect an assistant lands on the switch that allows assistant apps, while it is off", async ({ page }) => {
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  const allow = card.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") });
  await expect(allow).toBeFocused();
  await expectLanded(card);
});

test("the place stays at the top while a card above it finishes loading and grows", async ({ page }) => {
  // The Fit ranking card above answers after the Assistant apps card has
  // landed, and grows by its chart: the place keeps its spot regardless.
  const release = await holdFit(page);
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeFocused();
  release();
  await fitDrawn(page);
  await expectLanded(card);
});

test("Connect an assistant lands on the first app still to connect, once apps are allowed", async ({ page }) => {
  await mockApi(page, ["GET"], "/api/intelligence/agents", (route) =>
    route.fulfill({ json: { ...agentAccessFixture, enabled: true, allow_writes: true } }));
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.locator(".intel-tile").first().getByRole("button", { name: msg("ai-assistants-card-connect") })).toBeFocused();
  await expectLanded(card);
});

test("a note about one app lands on that app's button, past an earlier app still to connect", async ({ page }) => {
  await mockApi(page, ["GET"], "/api/intelligence/agents", (route) =>
    route.fulfill({ json: { ...agentAccessFixture, enabled: true, allow_writes: true } }));
  await page.goto("/settings/intelligence?app=codex#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.locator('.intel-tile[data-app="codex"]').getByRole("button", { name: msg("ai-assistants-card-connect") })).toBeFocused();
  await expectLanded(card);
});

test("Customize lands on the gear that chooses what assistant apps may do", async ({ page }) => {
  await mockApi(page, ["GET"], "/api/intelligence/agents", (route) =>
    route.fulfill({ json: { ...agentAccessFixture, enabled: true, allow_writes: true } }));
  await page.goto("/settings/intelligence#assistant-access");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.locator(".intel-access-gate").getByRole("button", { name: msg("ai-access-dialog-title") })).toBeFocused();
  await expectLanded(card);
});

test("Add your key lands on the Stock prices card's key button", async ({ page }) => {
  await page.goto("/settings/plugins#stock-prices");
  const card = page.getByRole("region", { name: msg("settings-price-feed-title") });
  await expect(card.getByTestId("price-feed-row").locator(".ui-btn-strong")).toBeFocused();
  await expectLanded(card);
});

test("Follow more companies lands on Add more companies, at the register's end", async ({ page }) => {
  await installCompanyRegisterRoutes(page);
  await page.goto("/settings/companies#add-companies");
  const section = page.getByRole("region", { name: msg("companies-add-more-companies-add-more-companies") });
  await expect(section.getByRole("heading", { name: msg("companies-add-more-companies-add-more-companies") })).toBeFocused();
  await expectLanded(section);
  // Under the register's sticky toolbar, not behind it.
  const toolbar = await page.locator(".ledger-toolbar").boundingBox();
  const heading = await section.getByRole("heading").first().boundingBox();
  expect(heading!.y).toBeGreaterThanOrEqual(toolbar!.y + toolbar!.height - 1);
});

test("the same screens opened without a place stay at their top, with nothing focused", async ({ page }) => {
  await installCompanyRegisterRoutes(page);
  for (const [path, ready] of [
    ["/settings/intelligence", page.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })],
    ["/settings/plugins", page.getByTestId("price-feed-row")],
    ["/settings/companies", page.getByRole("heading", { name: msg("companies-add-more-companies-add-more-companies") })],
  ] as const) {
    await page.goto(path);
    await expect(ready).toBeVisible();
    expect(await scrolledTo(page), `${path} stays at its top`).toBe(0);
    expect(await page.evaluate(() => document.activeElement === document.body || document.activeElement == null), `${path} focuses nothing`).toBe(true);
  }
});

test("once the person scrolls, a card that grows above never moves the screen under them", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const release = await holdFit(page);
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeFocused();
  // The person pages back to the top before the ranking arrives.
  await expect.poll(async () => {
    await page.keyboard.press("PageUp");
    return scrolledTo(page);
  }).toBe(0);
  release();
  await fitDrawn(page);
  // The frames after the card grew, where a hold still running would move the screen.
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await scrolledTo(page), "the screen stays where the person put it").toBe(0);
});

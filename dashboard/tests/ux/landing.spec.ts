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
  await mockGet(page, "/api/intelligence/fit", async (route) => {
    await new Promise((done) => setTimeout(done, 800));
    await route.fulfill({ json: intelligenceFit });
  });
  const fit = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/intelligence/fit");
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeFocused();
  await fit;
  // The ranking has drawn: the card above now stands at its full height.
  await page.waitForTimeout(400);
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
  await mockGet(page, "/api/intelligence/fit", async (route) => {
    await new Promise((done) => setTimeout(done, 1200));
    await route.fulfill({ json: intelligenceFit });
  });
  const fit = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/intelligence/fit");
  await page.goto("/settings/intelligence#assistant-apps");
  const card = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  await expect(card.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).toBeFocused();
  // The person pages back to the top before the ranking arrives.
  await expect.poll(async () => {
    await page.keyboard.press("PageUp");
    return scrolledTo(page);
  }).toBe(0);
  await fit;
  await page.waitForTimeout(400);
  expect(await scrolledTo(page), "the screen stays where the person put it").toBe(0);
});

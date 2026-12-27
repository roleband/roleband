/* First setup's two ways in, and setup through the person's assistant
   followed on screen: the doors stand side by side in the middle of the
   window with the ways out in its corners; the assistant screen draws every
   company within reach beside the radar card, one size, and the card's levels
   show what the assistant saved under the pointer or the focus. */

import type { Locator, Page } from "@playwright/test";
import type { AgentAccessState, FirstSetupState } from "../../src/api";
import { ANSWERS } from "../../src/features/scope/firstSetup/setupView";
import {
  agentAccessFixture, firstSetupStateFixture, notificationsFixture, statsFixture, statusFixture,
} from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import sheet from "../../src/ui/light-small.json" with { type: "json" };
import { expect, mockApi, mockGet, test } from "./fixtures";
import { expectFullyVisible, laidOut, overlapping } from "./geometry";
import { scopeCatalog } from "./scopeFixtures";

const WIDE = { width: 1440, height: 900 };
const FRESH = { profile: null, scope_configured: false, intent_statement: "" };

/** Access on and Claude Code connected. */
const CONNECTED: AgentAccessState = {
  ...agentAccessFixture,
  enabled: true,
  allow_writes: true,
  apps: agentAccessFixture.apps.map((app) =>
    app.app === "claude-code" ? { ...app, connection: "connected", last_call_at: new Date().toISOString() } : app),
};

/** Three places of the catalog's, so the Where level's value runs long. */
const PLACES = ["silicon_valley", "uk", "singapore"];
const KNOWN: Partial<FirstSetupState["draft"]> = {
  track: ["management", "product_program", "technical"],
  level: { now: "staff", aim: "staff" },
  places: { include: PLACES, exclude: [] },
};

test.beforeEach(({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "setup is laid out for desktop windows");
  return page.setViewportSize(WIDE);
});

/** A fresh install on the setup screens, with the assistant's draft and
 *  access read from what the spec holds, so it can change them mid-visit. */
async function install(page: Page, held: { state: FirstSetupState; access: AgentAccessState }) {
  await mockGet(page, "/api/profile", (route) => route.fulfill({ json: FRESH }));
  await mockGet(page, "/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await mockGet(page, "/api/status", (route) => route.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
  await mockGet(page, "/api/scope/catalog**", (route) => route.fulfill({ json: scopeCatalog }));
  await mockGet(page, "/api/companies/directory/status", (route) => route.fulfill({ json: { size: 12_480, following: false } }));
  await mockGet(page, "/api/setup/state", (route) => route.fulfill({ json: held.state }));
  await mockApi(page, ["GET", "PUT"], "/api/intelligence/agents", (route) => {
    if (route.request().method() === "PUT") held.access = { ...held.access, ...route.request().postDataJSON() };
    return route.fulfill({ json: held.access });
  });
  return held;
}

async function language(page: Page, code: string) {
  const saved = { language: code, region: null };
  await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: saved }));
  await page.addInitScript((value) => localStorage.setItem("roleband.locale", value), JSON.stringify(saved));
}

const box = async (locator: Locator) => {
  const found = await locator.boundingBox();
  if (!found) throw new Error("not laid out");
  return found;
};
const doors = (page: Page) => page.locator(".setup-door");
const door = (page: Page, name: string) => page.getByRole("button", { name });
const picture = (page: Page) => page.locator(".setup-picture");
const card = (page: Page) => page.locator(".setup-radar");
const field = (page: Page) => page.locator(".invite-field");
const levels = (page: Page) => page.getByRole("list", { name: msg("profile-setup-radar-card") }).getByRole("listitem");
const looping = (page: Page) => page.locator("main").evaluate((el) => el.getAnimations({ subtree: true })
  .filter((animation) => animation.playState === "running" && animation.effect?.getTiming().iterations === Infinity)
  .map((animation) => (animation as CSSAnimation).animationName));

/** Every element inside `outer` that sticks out of it, by more than a pixel. */
async function strays(outer: Locator, selector: string) {
  const edge = await box(outer);
  const inner = await laidOut(outer, selector);
  return inner.filter((laid) =>
    laid.left < edge.x - 1 || laid.top < edge.y - 1
    || laid.right > edge.x + edge.width + 1 || laid.bottom > edge.y + edge.height + 1).map((laid) => laid.what);
}

test.describe("the two ways in", () => {
  test("stand side by side in the middle at one size, with the ways out in the window's corners", async ({ page }, testInfo) => {
    await install(page, { state: firstSetupStateFixture(), access: agentAccessFixture });
    await page.goto("/welcome/setup");
    await expect(page.getByRole("heading", { level: 2, name: msg("profile-setup-title") })).toBeVisible();
    await expect(doors(page)).toHaveCount(2);
    const [assistant, hand] = [await box(doors(page).nth(0)), await box(doors(page).nth(1))];
    expect(assistant.width, "one width").toBeCloseTo(hand.width, 0);
    expect(assistant.height, "one height").toBeCloseTo(hand.height, 0);
    expect(assistant.y, "on one row").toBeCloseTo(hand.y, 0);
    expect(assistant.x + assistant.width, "the assistant's first").toBeLessThan(hand.x);
    const left = assistant.x;
    const right = WIDE.width - (hand.x + hand.width);
    expect(Math.abs(left - right), "centred across the window").toBeLessThanOrEqual(1);
    const content = await box(page.locator(".setup-doors-page"));
    expect(Math.abs(content.y - (WIDE.height - (content.y + content.height))), "the page stands in the window's middle")
      .toBeLessThanOrEqual(1);

    const back = await box(page.getByRole("button", { name: msg("profile-welcome-wizard-back") }));
    const later = await box(page.getByRole("button", { name: msg("profile-setup-later") }));
    expect(back.x + back.width, "Back in the left corner").toBeLessThan(WIDE.width / 4);
    expect(later.x, "Set up later in the right corner").toBeGreaterThan((WIDE.width * 3) / 4);
    expect(back.y, "both at the top").toBeLessThan(assistant.y);
    expect(Math.abs(back.y - later.y)).toBeLessThanOrEqual(1);
    expect(WIDE.width - (later.x + later.width), "Set up later as far from the right edge as Back from the left")
      .toBeCloseTo(back.x, 0);
    for (const index of [0, 1]) {
      expect(await strays(doors(page).nth(index), "span, i"), "each door holds its picture and text").toEqual([]);
    }
    await testInfo.attach("doors-1440", { body: await page.screenshot(), contentType: "image/png" });
  });

  test("whole door is the target, under the pointer and the keyboard alike", async ({ page }) => {
    await install(page, { state: firstSetupStateFixture(), access: CONNECTED });
    await page.goto("/welcome/setup");
    const hand = doors(page).nth(1);
    const edge = await box(hand);
    // A point in the door's picture, away from its title.
    await page.mouse.click(edge.x + edge.width / 2, edge.y + 24);
    await expect(page).toHaveURL(/\/profile\/direction\?setup=1$/);
    await page.goBack();
    await expect(page).toHaveURL(/\/welcome\/setup$/);
    // From the last way out, the keyboard's next stop is the first door.
    await page.getByRole("button", { name: msg("profile-setup-later") }).focus();
    await page.keyboard.press("Tab");
    await expect(door(page, msg("profile-setup-door-assistant"))).toBeFocused();
    await expect(doors(page).nth(0), "the focused door wears the ring").toHaveCSS("outline-style", "solid");
    await expect(doors(page).nth(1)).toHaveCSS("outline-style", "none");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/welcome\/assistant$/);
  });

  test("with no assistant found the assistant's door stays open and says what it needs", async ({ page }) => {
    await install(page, { state: firstSetupStateFixture([], { found: [] }), access: agentAccessFixture });
    await page.goto("/welcome/setup");
    const assistant = door(page, msg("profile-setup-door-assistant"));
    await expect(assistant).toHaveAccessibleDescription(new RegExp(msg("profile-setup-door-assistant-needs")));
    await expect(doors(page).nth(0)).toHaveClass(/\bis-off\b/);
    await expect(doors(page).nth(1)).not.toHaveClass(/\bis-off\b/);
    await assistant.click();
    await expect(page).toHaveURL(/\/welcome\/assistant$/);
  });

  for (const code of ["es", "zh-Hans"]) {
    test(`in ${code}, each door's words stay inside it and the two keep one size`, async ({ page }, testInfo) => {
      await language(page, code);
      await install(page, { state: firstSetupStateFixture(["track", "level"], { minutes: 3 }), access: CONNECTED });
      await page.goto("/welcome/setup");
      await expect(page.locator("html")).toHaveAttribute("lang", code);
      await expect(doors(page)).toHaveCount(2);
      const [a, b] = [await box(doors(page).nth(0)), await box(doors(page).nth(1))];
      expect(a.height).toBeCloseTo(b.height, 0);
      for (const index of [0, 1]) {
        expect(await strays(doors(page).nth(index), "span, i"), `door ${index + 1}`).toEqual([]);
      }
      await testInfo.attach(`doors-${code}`, { body: await page.screenshot(), contentType: "image/png" });
    });
  }
});

test.describe("the assistant screen", () => {
  test("before the assistant calls: the sentence, every company within reach and the radar card at one size", async ({ page }, testInfo) => {
    await install(page, { state: firstSetupStateFixture(), access: CONNECTED });
    await page.goto("/welcome/assistant");
    await expect(page.getByRole("heading", { level: 2, name: msg("profile-setup-assistant-headline") })).toBeVisible();
    await expect(page.getByRole("button", { name: msg("shared-copy-text", { text: msg("profile-setup-assistant-sentence-connected") }) })).toBeVisible();
    await expect(page.getByText("12,000+")).toBeVisible();
    await expect(levels(page)).toHaveCount(5);
    const [dots, radar] = [await box(field(page)), await box(card(page))];
    expect(dots.width, "the field and the card are one width").toBeCloseTo(radar.width, 0);
    expect(dots.height, "and one height").toBeCloseTo(radar.height, 0);
    expect(dots.y).toBeCloseTo(radar.y, 0);
    const rows = await box(page.locator(".invite-dots"));
    expect(rows.y + rows.height, "the dots go on to the card's foot").toBeCloseTo(radar.y + radar.height, 0);
    expect(overlapping(await laidOut(picture(page), ".invite-field, .invite-arrow, .setup-radar"))).toEqual([]);
    await expectFullyVisible(picture(page), "the picture");
    await testInfo.attach("assistant-first", { body: await page.screenshot(), contentType: "image/png" });
  });

  test("while the assistant asks: the progress line spans the picture, the field thins and a long value stays inside the card", async ({ page }, testInfo) => {
    await install(page, {
      state: firstSetupStateFixture(["track", "level", "places"], { minutes: 1, draft: KNOWN }),
      access: CONNECTED,
    });
    await page.goto("/welcome/assistant");
    await expect(page.getByRole("img", { name: msg("picks-onboard-progress") })).toBeVisible();
    // The steps' line runs from the field's left edge to the card's right one.
    const steps = await box(page.getByRole("list", { name: msg("shared-onboard-steps") }));
    const [dots, radar] = [await box(field(page)), await box(card(page))];
    expect(Math.abs(steps.x - dots.x), "flush at the left").toBeLessThanOrEqual(1);
    expect(Math.abs(steps.x + steps.width - (radar.x + radar.width)), "flush at the right").toBeLessThanOrEqual(1);
    await expect(page.locator(".setup-radar-levels > li.is-set")).toHaveCount(3);
    await expect(page.locator(".invite-dots > i.is-out")).not.toHaveCount(0);

    const where = levels(page).nth(2);
    await where.hover();
    const tip = where.getByRole("tooltip");
    // The tip is drawn at full strength under the pointer, and not at all otherwise.
    await expect(tip).toHaveCSS("opacity", "1");
    // The Summary's own words for these places; the place names are the fixture's.
    const where2 = msg("profile-walk-model-or-3", {
      parts: msg("profile-walk-model-in", { display: "the Bay Area" }),
      parts2: msg("profile-walk-model-anywhere-in-2", { wide: msg("profile-walk-model-or-3", { parts: "the UK", parts2: "Singapore" }) }),
    });
    await expect(tip).toHaveText(where2.charAt(0).toUpperCase() + where2.slice(1));
    expect(await strays(card(page), ".setup-radar-tip"), "the tip stays inside the card").toEqual([]);
    await expectFullyVisible(tip, "the tip");
    const [said, name] = [await box(tip), await box(where.locator(".setup-radar-name"))];
    expect(said.x + said.width, "the tip ends short of the level's name").toBeLessThan(name.x);
    await testInfo.attach("assistant-knowing-tip", { body: await page.screenshot(), contentType: "image/png" });

    // A level not saved has no value to show.
    await levels(page).nth(4).hover();
    await expect(levels(page).nth(4).getByRole("tooltip")).toHaveCount(0);
    await expect(tip).toHaveCSS("opacity", "0");
  });

  test("ready: the card lights and the field turns gold", async ({ page }, testInfo) => {
    await install(page, {
      state: firstSetupStateFixture([...ANSWERS], { minutes: 0, draft: { ...KNOWN, discipline: [], world: { include: [], exclude: [] } } }),
      access: CONNECTED,
    });
    await page.goto("/welcome/assistant");
    await expect(card(page)).toHaveClass(/\bis-lit\b/);
    await expect(page.locator(".setup-radar-levels > li.is-set")).toHaveCount(5);
    await expect(page.locator(".invite-dots > i.is-gold")).not.toHaveCount(0);
    await testInfo.attach("assistant-ready", { body: await page.screenshot(), contentType: "image/png" });
  });

  test("quiet: the assistant has not called for a while, and the screen says how to carry on", async ({ page }, testInfo) => {
    await install(page, { state: firstSetupStateFixture(["track"], { minutes: 30, draft: KNOWN }), access: CONNECTED });
    await page.goto("/welcome/assistant");
    await expect(page.getByRole("button", { name: msg("shared-copy-text", { text: msg("profile-setup-assistant-sentence-connected") }) })).toBeVisible();
    await expect(page.locator(".invite-arrow")).not.toHaveClass(/\bis-moving\b/);
    expect(await looping(page), "nothing marches while it waits").toEqual([]);
    await testInfo.attach("assistant-quiet", { body: await page.screenshot(), contentType: "image/png" });
  });

  test("the light is glad of an answer at a company still in reach, and lies down while the chat is quiet", async ({ page }) => {
    const held = await install(page, { state: firstSetupStateFixture(["track"], { minutes: 0, draft: KNOWN }), access: CONNECTED });
    await page.goto("/welcome/assistant");
    /** The look of the dot his lantern is at, or null while it is at none. */
    const lights = () => field(page).evaluate((el) => {
      const him = el.querySelector(".ui-small-light")!.getBoundingClientRect();
      const dots = [...el.querySelectorAll(".invite-dots > i")];
      const near = dots.findIndex((dot) => {
        const at = dot.getBoundingClientRect();
        return Math.hypot(at.left + at.width / 2 - him.left - 38, at.top + at.height / 2 - him.top - 18) < 1.5;
      });
      return near < 0 ? null : { dot: near, look: dots[near].className };
    });
    await expect.poll(lights).toEqual({ dot: expect.any(Number), look: "" });
    const before = (await lights())!.dot;
    // Every picture he is drawn in from now on, and any letter that sets off.
    await field(page).evaluate((el) => {
      const seen = { frames: new Set<string>(), letter: false };
      (window as unknown as { __seen: typeof seen }).__seen = seen;
      new MutationObserver(() => {
        seen.frames.add(el.querySelector<HTMLElement>(".ui-small-light")!.style.getPropertyValue("--light-frame"));
        seen.letter ||= !el.querySelector<HTMLElement>(".field-light-letter")!.hidden;
      }).observe(el, { attributes: true, subtree: true });
    });
    held.state = firstSetupStateFixture(["track", "level", "places", "discipline"], { minutes: 0, draft: KNOWN });
    const glad = String(sheet.clips.greet.frames[2][0]);
    const seen = () => page.evaluate(() => {
      const { frames, letter } = (window as unknown as { __seen: { frames: Set<string>; letter: boolean } }).__seen;
      return { frames: [...frames], letter };
    });
    await expect.poll(async () => (await seen()).frames, { timeout: 12_000 }).toContain(glad);
    expect(await lights()).toEqual({ dot: expect.any(Number), look: "" });
    expect((await lights())!.dot % 20, "nearer the radar").toBeGreaterThan(before % 20);
    expect((await seen()).letter, "no role is found yet").toBe(false);

    held.state = firstSetupStateFixture(["track", "level", "places", "discipline"], { minutes: 30, draft: KNOWN });
    await expect(page.locator(".field-light")).toHaveAttribute("data-dark", { timeout: 12_000 });
  });

  test("the arrow marches while the assistant works, and stands still with reduced motion", async ({ page }) => {
    await install(page, { state: firstSetupStateFixture([], { minutes: 0 }), access: CONNECTED });
    await page.goto("/welcome/assistant");
    await expect(page.locator(".invite-arrow")).toHaveClass(/\bis-moving\b/);
    await expect.poll(() => looping(page)).not.toEqual([]);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await expect.poll(() => looping(page), "reduced motion: nothing loops").toEqual([]);
  });

  test("in forced colours the card keeps its edge and the saved levels stay told apart", async ({ page }) => {
    await page.emulateMedia({ forcedColors: "active" });
    await install(page, { state: firstSetupStateFixture(["track", "level"], { minutes: 1, draft: KNOWN }), access: CONNECTED });
    await page.goto("/welcome/assistant");
    await expect(card(page)).toHaveCSS("border-top-style", "solid");
    const set = page.locator(".setup-radar-levels > li.is-set .setup-radar-name").first();
    const open = page.locator(".setup-radar-levels > li:not(.is-set) .setup-radar-name").first();
    const looks = (locator: Locator) => locator.evaluate((el) => {
      const style = getComputedStyle(el);
      return `${style.color} ${style.fontWeight} ${style.opacity}`;
    });
    expect(await looks(set)).not.toBe(await looks(open));
    // Every outline is drawn in the system ink, a saved level's included.
    const ink = await page.evaluate(() => getComputedStyle(document.body).color);
    const strokes = await page.locator(".walk-pyramid-funnel polygon").evaluateAll(
      (polygons) => [...new Set(polygons.map((polygon) => getComputedStyle(polygon).stroke))],
    );
    expect(strokes).toEqual([ink]);
    // The doors' small funnel too.
    await page.goto("/welcome/setup");
    const small = page.locator(".walk-pyramid-funnel.is-small polygon");
    await expect(small.first()).toBeAttached();
    expect(await small.evaluateAll((polygons) => [...new Set(polygons.map((polygon) => getComputedStyle(polygon).stroke))]))
      .toEqual([ink]);
  });
});

/* Top picks before setup: the Onboarding pattern. Step 1 is one sentence the
   person says in their assistant, in a control that copies it. While setup
   goes on in the assistant the steps become a line of progress with the
   assistant's mark on it and one status line, read again while the screen is
   open; it gives way to the list once the checks are set up. */

import type { Page } from "@playwright/test";
import type { AgentAccessState, PicksState } from "../../src/api";
import { agentAccessFixture, picksSetupFixture, picksStateFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import sheet from "../../src/ui/light-small.json" with { type: "json" };
import { expect, mockApi, mockGet, test } from "./fixtures";
import { expectFullyVisible, laidOut, overlapping } from "./geometry";
import { healthyState, installTopPicksRoutes } from "./topPicksHarness";

const SENTENCE = msg("picks-onboard-sentence", { command: "~/.local/bin/roleband connect --apply" });
const copyField = (page: Page, text: string) =>
  page.getByRole("button", { name: msg("shared-copy-text", { text }) });
const onboarding = (page: Page) => page.locator("section.onboard");

const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

/** Access on, Claude Code connected and last calling `minutes` ago. */
const connected = (minutes = 0): AgentAccessState => ({
  ...agentAccessFixture,
  enabled: true,
  allow_writes: true,
  apps: agentAccessFixture.apps.map((app) =>
    app.app === "claude-code" ? { ...app, connection: "connected", last_call_at: minutesAgo(minutes) } : app),
});

/** Setup begun and at `next`. */
const going = (next: PicksState["setup"]["next_step"], reading: PicksState["reading"] = null) =>
  picksStateFixture({ setup: picksSetupFixture(next, { started: true }), reading });
/** Nothing saved, and an assistant's Top picks call just now. */
const starting = () => picksStateFixture({ setup: picksSetupFixture("background", { started: false, lastCallAt: minutesAgo(0) }) });
const CLAUDE = msg("picks-host", { host: "claude-code" });
const SHORT = msg("picks-onboard-sentence-connected");
const status = (page: Page) => onboarding(page).locator(".onboard-status");
const progressLine = (page: Page) => page.getByRole("img", { name: msg("picks-onboard-progress") });
/** The share along the line the mark is drawn at. */
const markAt = (page: Page) => progressLine(page).evaluate((el) => Number((el as HTMLElement).style.getPropertyValue("--onboard-at")));
/** Animations that never end, running anywhere in the onboarding. */
const looping = (page: Page) => onboarding(page).evaluate((el) => el.getAnimations({ subtree: true })
  .filter((animation) => animation.playState === "running" && animation.effect?.getTiming().iterations === Infinity)
  .map((animation) => (animation as CSSAnimation).animationName));

/** The Radar's and Top picks' routes, with the picks state and assistant
 *  access served from what the spec holds, so it can change them mid-visit. */
async function installOnboarding(page: Page, held: { picks: PicksState; access: AgentAccessState }) {
  await installTopPicksRoutes(page, { state: held.picks });
  await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: held.picks }));
  await mockApi(page, "POST", "/api/picks/opened", (route) => route.fulfill({ json: held.picks }));
  await mockApi(page, ["GET", "PUT"], "/api/intelligence/agents", (route) => {
    if (route.request().method() === "PUT") held.access = { ...held.access, ...route.request().postDataJSON() };
    return route.fulfill({ json: held.access });
  });
  return held;
}

test("the assistants it works with lead the sentence inside its field: a matched pair, grey at rest, each in its own colour under the pointer", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "the colour comes under a pointer");
  await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
  await page.goto("/top-picks");
  const field = page.getByRole("button", { name: msg("shared-copy-text", { text: msg("picks-onboard-sentence", { command: "~/.local/bin/roleband connect --apply" }) }) });
  await expect(field).toBeVisible();
  await expect(field).toHaveAccessibleDescription(msg("picks-onboard-works-with"));
  const marks = field.locator(".ui-copy-field-lead .ui-company-icon");
  await expect(marks, "Claude's and Codex's, drawn alike").toHaveCount(2);
  // Claude's mark loads once near the screen; until then a lettered stand-in holds its place.
  await expect(marks.locator("svg"), "both drawn as marks").toHaveCount(2);
  /** Each mark's box, its painted colour and strength once any fade has landed. */
  const looks = () => marks.evaluateAll(async (els) => {
    await Promise.all(els.flatMap((el) => el.getAnimations()).map((animation) => animation.finished.catch(() => {})));
    return els.map((el) => {
      const box = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      return { size: `${box.width}x${box.height}`, color: style.color, opacity: style.opacity, picture: el.querySelector("img") !== null };
    });
  });
  await page.mouse.move(0, 0);
  const rest = await looks();
  expect(rest.map((m) => m.size), "one size").toEqual(["16x16", "16x16"]);
  expect(rest.map((m) => m.picture), "neither is a picture with colours of its own").toEqual([false, false]);
  expect(rest[0].color, "both rest in the ink of their line").toBe(rest[1].color);
  expect(rest.map((m) => m.opacity)).toEqual(["0.55", "0.55"]);

  // Before the sentence, centred on its first line, behind a hairline.
  const place = await field.evaluate((el) => {
    const code = el.querySelector("code")!;
    const text = code.getBoundingClientRect();
    const line = parseFloat(getComputedStyle(code).lineHeight);
    const mark = el.querySelector(".ui-copy-field-lead .ui-company-icon")!.getBoundingClientRect();
    const lead = el.querySelector(".ui-copy-field-lead")!;
    return {
      before: mark.right <= text.left,
      offset: Math.abs((mark.top + mark.bottom) / 2 - (text.top + line / 2)),
      hairline: getComputedStyle(lead).borderRightWidth,
    };
  });
  expect(place.before, "the marks come before the sentence").toBe(true);
  expect(place.offset, "centred on the sentence's first line").toBeLessThan(1.5);
  expect(place.hairline).toBe("1px");
  // The label over the field carries no marks of its own.
  await expect(page.locator(".invite-say .ui-company-icon")).toHaveCount(0);

  // The field is one button: under the pointer both marks take their own colours.
  await field.hover();
  await expect.poll(async () => (await looks()).map((m) => m.opacity), "under the pointer they come to full strength").toEqual(["1", "1"]);
  const lit = await looks();
  for (const i of [0, 1]) expect(lit[i].color, "in its own colour").not.toBe(rest[i].color);
  expect(lit[0].color, "two brands, two colours").not.toBe(lit[1].color);
});

test.describe("before the setup conversation saves anything", () => {
  test("the sentence copies whole, and the control says so", async ({ page, context, browserName }) => {
    test.skip(browserName !== "chromium", "clipboard permissions are granted in Chromium only");
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
    await page.goto("/top-picks");
    const field = copyField(page, SENTENCE);
    await expect(field).toContainText("~/.local/bin/roleband connect --apply");
    await field.click();
    await expect(field).toContainText(msg("shared-copied"));
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SENTENCE);
  });

  test("a connected assistant is asked only for setup, and the Terminal fallback goes", async ({ page }) => {
    const held = await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
    await page.goto("/top-picks");
    await expect(copyField(page, SENTENCE)).toBeVisible();
    await expect(page.getByRole("button", { name: msg("picks-onboard-terminal") })).toBeVisible();

    held.access = connected();
    const short = msg("picks-onboard-sentence-connected");
    await expect(copyField(page, short)).toBeVisible({ timeout: 10_000 });
    await expect(copyField(page, SENTENCE)).toHaveCount(0);
    await expect(page.getByRole("button", { name: msg("picks-onboard-terminal") })).toHaveCount(0);
    // An installed host has still begun nothing: the foot waits either way.
    await expect(page.getByText(msg("picks-onboard-waiting"))).toBeVisible();
  });

  test("an installed assistant keeps the short sentence and is still not called connected while assistant apps may not connect", async ({ page }) => {
    await installOnboarding(page, { picks: picksStateFixture(), access: { ...connected(), enabled: false, allow_writes: false } });
    await page.goto("/top-picks");
    await expect(page.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") })).not.toBeChecked();
    // The files are in order either way, so the command is not asked for again.
    await expect(copyField(page, SHORT)).toBeVisible();
    await expect(copyField(page, SENTENCE)).toHaveCount(0);
    await expect(page.getByRole("button", { name: msg("picks-onboard-terminal") })).toHaveCount(0);
    const live = onboarding(page).locator("p.invite-live");
    await expect(live).toHaveText(msg("picks-onboard-waiting"));
    await expect(live).not.toHaveClass(/is-connected/);
  });

  test("with assistant apps off, its switch comes first and turns them on with writes", async ({ page }) => {
    const held = await installOnboarding(page, { picks: picksStateFixture(), access: agentAccessFixture });
    const saved = page.waitForRequest((request) =>
      request.method() === "PUT" && request.url().endsWith("/api/intelligence/agents"));
    await page.goto("/top-picks");
    const allow = page.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") });
    await expect(allow).not.toBeChecked();
    await allow.scrollIntoViewIfNeeded();
    const before = await allow.boundingBox();
    // The switch's label is its hit target.
    await allow.locator("xpath=..").click();
    expect((await saved).postDataJSON()).toEqual({ enabled: true, allow_writes: true });
    expect(held.access.enabled).toBe(true);
    // It stays where it was turned on, under the pointer, so it turns off from here too.
    await expect(allow).toBeChecked();
    await expect(page.getByText(msg("picks-onboard-access"))).toHaveCount(0);
    expect(await allow.boundingBox()).toEqual(before);
    // A reload still shows it, on.
    await page.reload();
    await expect(allow).toBeChecked();
    await expect(page.getByText(msg("picks-onboard-access"))).toHaveCount(0);
    const off = page.waitForRequest((request) =>
      request.method() === "PUT" && request.url().endsWith("/api/intelligence/agents"));
    await allow.locator("xpath=..").click();
    expect((await off).postDataJSON()).toEqual({ enabled: false, allow_writes: false });
    await expect(allow).not.toBeChecked();
    await expect(page.getByText(msg("picks-onboard-access"))).toBeVisible();
    expect(held.access.enabled).toBe(false);
  });

  test("Terminal gives the engine's command for the chosen assistant, then setup in it", async ({ page }) => {
    await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
    await page.goto("/top-picks");
    await page.getByRole("button", { name: msg("picks-onboard-terminal") }).click();
    await expect(copyField(page, "~/.local/bin/roleband connect claude-code --apply")).toBeVisible();
    await page.getByRole("combobox", { name: msg("picks-onboard-terminal-host") }).selectOption("codex");
    await expect(copyField(page, "~/.local/bin/roleband connect codex --apply")).toBeVisible();
    const inCodex = msg("picks-onboard-in-host", { host: msg("picks-host", { host: "codex" }) });
    await expect(page.locator(".invite-terminal-label", { hasText: inCodex })).toBeVisible();
    // Each field carries the app it is pasted into: Terminal's glyph on the
    // command, the chosen assistant's mark alone on the sentence.
    const command = copyField(page, "~/.local/bin/roleband connect codex --apply");
    await expect(command.locator(".ui-copy-field-lead svg.lucide-square-terminal")).toHaveCount(1);
    await expect(command.locator(".ui-copy-field-lead .ui-company-icon")).toHaveCount(0);
    await expect(command).toHaveAccessibleDescription(
      msg("picks-onboard-in-terminal-host", { host: msg("picks-host", { host: "codex" }) }),
    );
    const sentence = copyField(page, msg("picks-onboard-sentence-connected"));
    await expect(sentence.locator(".ui-copy-field-lead .ui-company-icon")).toHaveCount(1);
    await expect(sentence.locator(".ui-copy-field-lead svg.lucide-square-terminal")).toHaveCount(0);
    await expect(sentence).toHaveAccessibleDescription(inCodex);
    await page.getByRole("button", { name: msg("picks-onboard-back") }).click();
    await expect(copyField(page, SENTENCE)).toBeVisible();
  });
});

test.describe("while setup goes on in the assistant", () => {
  test("each state follows the assistant without a reload, and the list takes over once the checks are set up", async ({ page }) => {
    const held = await installOnboarding(page, { picks: picksStateFixture(), access: connected(30) });
    await page.goto("/top-picks");
    await expect(copyField(page, SHORT)).toBeVisible();

    held.picks = starting();
    held.access = connected(0);
    await expect(status(page)).toHaveText(
      msg("picks-onboard-starting", { lead: msg("picks-onboard-starting-lead", { host: CLAUDE }) }), { timeout: 10_000 },
    );
    await expect(copyField(page, SHORT), "the sentence is said: its field goes").toHaveCount(0);
    expect(await markAt(page)).toBe(0);

    held.picks = going("situation");
    await expect(status(page)).toHaveText(
      msg("picks-onboard-knowing", { lead: msg("picks-onboard-knowing-lead", { host: CLAUDE }) }), { timeout: 10_000 },
    );
    const early = await markAt(page);
    expect(early).toBeGreaterThan(0);

    held.picks = going("rules");
    await expect.poll(() => markAt(page), { timeout: 10_000 }).toBeGreaterThan(early);

    held.picks = going("trial", { read: 21, total: 50, picks: 0 });
    await expect(status(page)).toHaveText(
      msg("picks-onboard-reading", { lead: msg("picks-onboard-reading-lead", { host: CLAUDE }) }), { timeout: 10_000 },
    );
    await expect(page.getByText(msg("picks-onboard-reading-count", { total: 50 }))).toBeVisible();
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("21");
    await expect(page.getByText(msg("picks-onboard-footnote"))).toHaveCount(0);

    held.access = connected(11);
    await expect(status(page)).toHaveText(msg("picks-onboard-quiet"), { timeout: 10_000 });
    await expect(page.getByText(msg("picks-onboard-carry-on", { host: "claude-code" }))).toBeVisible();
    await expect(copyField(page, SHORT)).toBeVisible();

    held.picks = healthyState({ setup: picksSetupFixture("done") });
    await expect(page.locator(".job-row").first()).toBeVisible({ timeout: 10_000 });
    await expect(onboarding(page)).toHaveCount(0);
  });

  test("once the chat went quiet, the sentence that carries setup on copies whole", async ({ page, context, browserName }) => {
    test.skip(browserName !== "chromium", "clipboard permissions are granted in Chromium only");
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await installOnboarding(page, { picks: going("rules"), access: connected(30) });
    await page.goto("/top-picks");
    const field = copyField(page, SHORT);
    await field.click();
    await expect(field).toContainText(msg("shared-copied"));
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("set up my top picks in RoleBand");
  });

  test("the mark pulses and the arrow marches while the assistant works, and everything stops once it is quiet", async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "animations on pseudo-elements are listed in Chromium");
    const held = await installOnboarding(page, { picks: going("trial", { read: 21, total: 50, picks: 0 }), access: connected(0) });
    await page.goto("/top-picks");
    await expect(status(page)).toContainText(msg("picks-onboard-reading-lead", { host: CLAUDE }));
    await expect.poll(() => looping(page)).toEqual(
      expect.arrayContaining(["onboard-track-pulse", "invite-arrow-march", "invite-dot-read"]),
    );
    held.access = connected(11);
    await expect(status(page)).toHaveText(msg("picks-onboard-quiet"), { timeout: 10_000 });
    expect(await looping(page)).toEqual([]);
    // The line glides only while the assistant works; at rest it does not.
    const glides = () => progressLine(page).evaluate((el) => [".onboard-track-fill", ".onboard-track-run"]
      .map((part) => getComputedStyle(el.querySelector(part)!).transitionDuration));
    expect(await glides()).toEqual(["0s", "0s"]);
    held.access = connected(0);
    await expect(status(page)).toContainText(msg("picks-onboard-reading-lead", { host: CLAUDE }), { timeout: 10_000 });
    expect((await glides()).every((duration) => parseFloat(duration) > 0)).toBe(true);
  });

  test("under reduced motion nothing loops, and the mark still stands where setup is", async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "animations on pseudo-elements are listed in Chromium");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await installOnboarding(page, { picks: going("trial", { read: 21, total: 50, picks: 0 }), access: connected(0) });
    await page.goto("/top-picks");
    await expect(status(page)).toContainText(msg("picks-onboard-reading-lead", { host: CLAUDE }));
    expect(await looping(page)).toEqual([]);
    expect(await markAt(page)).toBeGreaterThan(0.75);
  });
});

test.describe("layout", () => {
  for (const width of [1440, 2000]) {
    test(`at ${width}, the picture, the steps and the sentence sit in one centred column, nothing on anything`, async ({ page, isMobile }) => {
      test.skip(isMobile, "desktop screens only");
      await page.setViewportSize({ width, height: 1000 });
      await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
      await page.goto("/top-picks");
      const section = onboarding(page);
      await expectFullyVisible(copyField(page, SENTENCE), "the sentence");
      const main = (await page.getByRole("main").boundingBox())!;
      const box = (await section.boundingBox())!;
      // The pattern's own measure, whatever the main gives its other children.
      expect(box.width).toBeLessThanOrEqual(920);
      // Centred in the main column, within a pixel.
      expect(Math.abs(box.x - main.x - (main.x + main.width - box.x - box.width))).toBeLessThanOrEqual(2);
      // The picture's field, arrow and card side by side, in that order.
      const [field, arrow, card] = await Promise.all(
        [".invite-field", ".invite-arrow", ".picks-picture-card"].map(async (sel) => (await section.locator(sel).boundingBox())!),
      );
      expect(field.x + field.width).toBeLessThanOrEqual(arrow.x + 0.5);
      expect(arrow.x + arrow.width).toBeLessThanOrEqual(card.x + 0.5);
      expect(overlapping(await laidOut(section, ".onboard-headline, .onboard-line, .picks-picture, .onboard-steps, .onboard-action, .onboard-footnote"))).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    });
  }

  for (const language of ["es", "zh-Hans"]) {
    test(`in ${language}, every line stays inside its column, the sentence too`, async ({ page, isMobile }) => {
      test.skip(isMobile, "desktop screens only");
      await page.setViewportSize({ width: 1440, height: 1000 });
      await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language, region: null } }));
      await installOnboarding(page, { picks: picksStateFixture(), access: agentAccessFixture });
      await page.goto("/top-picks");
      await expect(page.locator("html")).toHaveAttribute("lang", language);
      const section = onboarding(page);
      await expect(section.locator(".onboard-headline")).not.toHaveText(msg("picks-onboard-headline"));
      const column = (await section.boundingBox())!;
      for (const box of await laidOut(section, ".onboard-headline, .onboard-line, .ui-copy-field, .invite-access, .invite-foot, .onboard-footnote, .picks-picture-reasons li")) {
        expect(box.left, box.what).toBeGreaterThanOrEqual(column.x - 0.5);
        expect(box.right, box.what).toBeLessThanOrEqual(column.x + column.width + 0.5);
      }
      expect(overlapping(await laidOut(section, ".invite-access, .invite-say, .ui-copy-field, .invite-foot"))).toEqual([]);
    });
  }

  for (const width of [1440, 2000]) {
    for (const [what, picks, minutes] of [
      ["starting", starting(), 0],
      ["reading", going("trial", { read: 21, total: 50, picks: 0 }), 0],
      ["quiet", going("rules"), 30],
    ] as const) {
      test(`at ${width}, ${what}: the progress line is flush with the picture, its status centred under it`, async ({ page, isMobile }) => {
        test.skip(isMobile, "desktop screens only");
        await page.setViewportSize({ width, height: 1000 });
        await installOnboarding(page, { picks, access: connected(minutes) });
        await page.goto("/top-picks");
        const section = onboarding(page);
        await expect(progressLine(page)).toBeVisible();
        const box = async (selector: string) => (await section.locator(selector).first().boundingBox())!;
        const [row, field, card, line, said] = await Promise.all(
          [".onboard-steps", ".invite-field", ".picks-picture-card", ".onboard-track", ".onboard-status"].map(box),
        );
        expect(Math.abs(row.x - field.x), "left edges").toBeLessThanOrEqual(1);
        expect(Math.abs(row.x + row.width - (card.x + card.width)), "right edges").toBeLessThanOrEqual(1);
        // The line stretches between the two steps.
        expect(line.width).toBeGreaterThan(row.width / 2);
        // The unlit track runs the whole way from step 1's label to step 2's
        // circle, and the lit part stops at the mark's centre.
        const track = await progressLine(page).evaluate((el) => {
          const rule = getComputedStyle(el, "::before");
          const own = el.getBoundingClientRect();
          const left = own.left + parseFloat(rule.left);
          return {
            content: rule.content, height: parseFloat(rule.height), color: rule.backgroundColor,
            start: left, end: left + parseFloat(rule.width),
            label: el.previousElementSibling!.getBoundingClientRect().right,
            circle: el.nextElementSibling!.querySelector(".onboard-step-mark")!.getBoundingClientRect().left,
            fill: el.querySelector(".onboard-track-fill")!.getBoundingClientRect().right,
            mark: (({ left: l, width: w }) => l + w / 2)(el.querySelector(".onboard-track-mark")!.getBoundingClientRect()),
          };
        });
        expect(track.content, "track drawn").not.toBe("none");
        expect(track.height).toBe(1);
        expect(track.color).not.toBe("rgba(0, 0, 0, 0)");
        const gap = parseFloat(await section.locator(".onboard-steps").evaluate((el) => getComputedStyle(el).columnGap));
        expect(track.start - track.label, "track starts after step 1's label").toBeGreaterThanOrEqual(-0.5);
        expect(track.start - track.label, "track starts at step 1's label").toBeLessThanOrEqual(gap + 0.5);
        expect(track.circle - track.end, "track ends before step 2's circle").toBeGreaterThanOrEqual(-0.5);
        expect(track.circle - track.end, "track ends at step 2's circle").toBeLessThanOrEqual(gap + 0.5);
        expect(Math.abs(track.fill - track.mark), "fill ends at the mark").toBeLessThanOrEqual(1);
        expect(Math.abs(said.x + said.width / 2 - (row.x + row.width / 2)), "status centred").toBeLessThanOrEqual(2);
        expect(overlapping(await laidOut(section, ".onboard-headline, .onboard-line, .picks-picture, .onboard-progress, .onboard-action, .onboard-footnote"))).toEqual([]);
        expect(overlapping(await laidOut(section, ".onboard-steps.is-progress > li"))).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      });
    }
  }

  for (const [language, app] of [["es", "codex"], ["zh-Hans", "claude-code"], ["es", "other"]] as const) {
    test(`in ${language}, with ${app} at work and then quiet, the steps keep one line and every line its column`, async ({ page, isMobile }) => {
      test.skip(isMobile, "desktop screens only");
      await page.setViewportSize({ width: 1440, height: 1000 });
      await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language, region: null } }));
      const calling = (minutes: number): AgentAccessState => ({
        ...agentAccessFixture, enabled: true, allow_writes: false,
        apps: agentAccessFixture.apps.map((one) => (one.app === app ? { ...one, last_call_at: minutesAgo(minutes) } : one)),
      });
      const held = await installOnboarding(page, { picks: going("trial", { read: 4, total: 30, picks: 0 }), access: calling(0) });
      await page.goto("/top-picks");
      await expect(page.locator("html")).toHaveAttribute("lang", language);
      const section = onboarding(page);
      for (const minutes of [0, 30]) {
        held.access = calling(minutes);
        await expect(section.locator(".onboard-progress.is-quiet")).toHaveCount(minutes ? 1 : 0, { timeout: 10_000 });
        const column = (await section.boundingBox())!;
        const steps = await laidOut(section, ".onboard-steps.is-progress > li");
        expect(new Set(steps.map((step) => Math.round((step.top + step.bottom) / 2))).size, "one line").toBe(1);
        expect(overlapping(steps)).toEqual([]);
        for (const box of await laidOut(section, ".onboard-steps, .onboard-status, .ui-copy-field, .invite-say, .invite-access, .onboard-footnote")) {
          expect(box.left, box.what).toBeGreaterThanOrEqual(column.x - 0.5);
          expect(box.right, box.what).toBeLessThanOrEqual(column.x + column.width + 0.5);
        }
      }
    });
  }

  test("in a contrast theme the picture keeps its dots, its pick and its bars", async ({ page, isMobile }) => {
    test.skip(isMobile, "desktop screens only");
    await page.emulateMedia({ forcedColors: "active" });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await installOnboarding(page, { picks: picksStateFixture(), access: agentAccessFixture });
    await page.goto("/top-picks");
    await expect(page.locator(".picks-picture")).toBeVisible();
    const paint = await page.evaluate(() => {
      const style = (selector: string) => getComputedStyle(document.querySelector(selector)!);
      const ground = getComputedStyle(document.querySelector(".onboard")!.closest(".main") ?? document.body).backgroundColor;
      return {
        ground,
        dot: style(".invite-dots > i:not(.is-lit)").backgroundColor,
        lit: style(".invite-dots > i.is-lit").boxShadow,
        bar: style(".picks-picture-bar").backgroundColor,
        title: style(".picks-picture-bar.is-title").backgroundColor,
        arrow: style(".invite-arrow").stroke,
      };
    });
    expect(paint.title, "the title bar paints the system ink, as the other bars do").toBe(paint.bar);
    const blank = (color: string) => color === paint.ground || color === "rgba(0, 0, 0, 0)" || color === "transparent";
    expect(blank(paint.dot), `a dot paints ${paint.dot} on ${paint.ground}`).toBe(false);
    expect(blank(paint.bar), `a bar paints ${paint.bar} on ${paint.ground}`).toBe(false);
    expect(paint.lit, "a lit dot has no ring").toContain("inset");
    expect(blank(paint.arrow), "the arrow has no stroke").toBe(false);
  });

  test("the copy control shows its focus ring inside its own edge", async ({ page, isMobile }) => {
    test.skip(isMobile, "keyboard focus is a desktop claim");
    await page.setViewportSize({ width: 1440, height: 1000 });
    await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
    await page.goto("/top-picks");
    const field = copyField(page, SENTENCE);
    await expect(field).toBeVisible();
    await field.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    await expect(field).toBeFocused();
    const ring = await field.evaluate((el) => {
      const cs = getComputedStyle(el);
      return { style: cs.outlineStyle, width: parseFloat(cs.outlineWidth), offset: parseFloat(cs.outlineOffset) };
    });
    expect(ring.style).not.toBe("none");
    expect(ring.width).toBeGreaterThan(0);
    expect(ring.offset + ring.width).toBeLessThanOrEqual(0);
  });
});

/* The light on the picture's field. He is decoration, so these find him by his class, and read where
   his lantern is against the dots. */
test.describe("the light on the field", () => {
  const LANTERN = { x: 38, y: 18 };
  const figure = (page: Page) => onboarding(page).locator(".field-light .ui-small-light");
  /** How far the middle of his lantern is from the middle of the dot being read, or from a place. */
  const away = (page: Page, from: { x: number; y: number } | ".is-now") => onboarding(page).evaluate((el, [place, lantern]) => {
    const him = el.querySelector(".field-light .ui-small-light")!.getBoundingClientRect();
    const at = { x: him.left + lantern.x, y: him.top + lantern.y };
    const box = typeof place === "string" ? el.querySelector(`.invite-dots > ${place}`)!.getBoundingClientRect() : null;
    // Its middle, whatever size the dot breathes at.
    const to = box ? { x: box.left + box.width / 2, y: box.top + box.height / 2 } : place as { x: number; y: number };
    return Math.hypot(at.x - to.x, at.y - to.y);
  }, [from, LANTERN] as const);
  const reads = (read: number, picks: number) => going("trial", { read, total: 50, picks });

  test("his lantern is at the role being read, and never over the count of roles read", async ({ page }) => {
    const held = await installOnboarding(page, { picks: reads(1, 0), access: connected() });
    await page.goto("/top-picks");
    await expect.poll(() => away(page, ".is-now")).toBeLessThan(1.5);
    // The first row is where he stands nearest to the words over the field.
    const covers = await onboarding(page).evaluate((el) => {
      const words = el.querySelector(".invite-count")!.getBoundingClientRect();
      const him = el.querySelector(".field-light .ui-small-light")!.getBoundingClientRect();
      // What is drawn starts six squares under the top of his frame.
      return him.top + 6 < words.bottom;
    });
    expect(covers).toBe(false);

    held.picks = reads(24, 0);
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("24", { timeout: 10_000 });
    await expect.poll(() => away(page, ".is-now"), { timeout: 5_000 }).toBeLessThan(1.5);
    // There is one of him: the mark in the rail stays the icon.
    if (!test.info().project.name.includes("mobile")) await expect(page.locator(".rail-brand [data-brand-mark]")).not.toHaveAttribute("data-away");
  });

  /** How far what is drawn of him, without his glow, is past each edge of the dots: none is over 0. He is
   *  drawn from column 6 of his frame up to 44, where the lantern swings to on a walk, and up to row 39. */
  const past = (page: Page) => onboarding(page).evaluate((el) => {
    const him = el.querySelector(".field-light .ui-small-light")!.getBoundingClientRect();
    const dots = el.querySelector(".invite-dots")!.getBoundingClientRect();
    return {
      left: Math.max(0, Math.round(dots.left - (him.left + 6))),
      right: Math.max(0, Math.round(him.left + 44 - dots.right)),
      foot: Math.max(0, Math.round(him.top + 39 - dots.bottom)),
    };
  });
  const INSIDE = { left: 0, right: 0, foot: 0 };

  test("he stands on the dots while the first and the last role are read", async ({ page }) => {
    const held = await installOnboarding(page, { picks: reads(0, 0), access: connected() });
    await page.goto("/top-picks");
    await expect(figure(page)).toBeVisible();
    expect(await past(page)).toEqual(INSIDE);
    expect(await away(page, ".is-now"), "the first dot is in his light").toBeLessThan(40);
    held.picks = reads(50, 0);
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("50", { timeout: 10_000 });
    await expect.poll(() => away(page, ".is-now"), { timeout: 5_000 }).toBeLessThan(40);
    await expect.poll(() => past(page)).toEqual(INSIDE);
  });

  test("a pick sends a letter to the card and stays lit; a role passed over sends none", async ({ page }) => {
    const held = await installOnboarding(page, { picks: reads(5, 1), access: connected() });
    await page.goto("/top-picks");
    const letter = onboarding(page).locator(".field-light-letter");
    const lit = onboarding(page).locator(".invite-dots > .is-lit");
    await expect(lit).toHaveCount(1);
    // Every place the letter is drawn at, from now on.
    await letter.evaluate((node) => {
      const seen: number[] = [];
      (window as unknown as { __letter: number[] }).__letter = seen;
      new MutationObserver(() => {
        if (!(node as HTMLElement).hidden) seen.push(node.getBoundingClientRect().left);
      }).observe(node, { attributes: true });
    });
    const flown = () => page.evaluate(() => (window as unknown as { __letter: number[] }).__letter);

    held.picks = reads(8, 1);
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("8", { timeout: 10_000 });
    await expect.poll(() => away(page, ".is-now"), { timeout: 5_000 }).toBeLessThan(1.5);
    expect(await flown(), "a pick there was before, and a role that is none").toEqual([]);

    held.picks = reads(10, 2);
    await expect.poll(async () => (await flown()).length, { timeout: 12_000 }).toBeGreaterThan(15);
    await expect(letter).toBeHidden();
    const path = await flown();
    const mark = (await onboarding(page).locator(".picks-picture-card .invite-glow").first().boundingBox())!;
    expect(path[path.length - 1], "it lands on the card's mark").toBeGreaterThan(mark.x - 20);
    await expect(lit).toHaveCount(2);
  });

  test("a letter on its way is gone once reduced motion is turned on", async ({ page }) => {
    // On a clock only this test moves a letter stays where it is on its way, so nothing but the setting
    // takes it away, however late the browser tells the page.
    await page.clock.install();
    const held = await installOnboarding(page, { picks: reads(5, 0), access: connected() });
    await page.goto("/top-picks");
    const letter = onboarding(page).locator(".field-light-letter");
    await expect.poll(() => away(page, ".is-now")).toBeLessThan(1.5);
    await page.clock.pauseAt(new Date(Date.now() + 60_000));
    held.picks = reads(5, 3);
    // Less at a time than a flight takes, so none is stepped over.
    await expect.poll(async () => {
      await page.clock.runFor(250);
      return letter.isVisible();
    }, { intervals: [50], timeout: 10_000 }).toBe(true);

    // WebKit tells the page of the setting with its next frame, which a busy machine can hold back for seconds.
    await page.evaluate(() => {
      const setting = matchMedia("(prefers-reduced-motion: reduce)");
      setting.addEventListener("change", () => { (window as unknown as { __told: boolean }).__told = setting.matches; });
    });
    await expect(letter, "it is on its way until the setting is turned on").toBeVisible();
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.waitForFunction(() => (window as unknown as { __told?: boolean }).__told, undefined, { timeout: 10_000 });
    await expect(letter).toBeHidden();

    // Every place a letter is drawn at from now on, through the time the other two would have flown in.
    await letter.evaluate((node) => {
      const seen: string[] = [];
      (window as unknown as { __letter: string[] }).__letter = seen;
      new MutationObserver(() => {
        if (!(node as HTMLElement).hidden) seen.push((node as HTMLElement).style.transform);
      }).observe(node, { attributes: true });
    });
    await page.clock.runFor(10_000);
    expect(await page.evaluate(() => (window as unknown as { __letter: string[] }).__letter), "nor does the next one set off").toEqual([]);
  });

  test("before setup he goes where the person points in the field, and takes no press", async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "mobile", "a touch does not point");
    await installOnboarding(page, { picks: picksStateFixture(), access: { ...agentAccessFixture, enabled: true } });
    await page.goto("/top-picks");
    await expect(figure(page)).toBeVisible();
    const field = (await onboarding(page).locator(".invite-dots").boundingBox())!;
    const point = { x: Math.round(field.x + 60), y: Math.round(field.y + 40) };
    await page.mouse.move(point.x + 5, point.y);
    await page.mouse.move(point.x, point.y);
    await expect.poll(() => away(page, point), { timeout: 10_000 }).toBeLessThan(1.5);
    expect(await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.closest(".field-light") === null, point)).toBe(true);

    // Pointed at each corner, he goes toward it and stays on the dots.
    for (const [right, foot] of [[false, false], [false, true], [true, true], [true, false]]) {
      const corner = { x: field.x + (right ? field.width - 1 : 1), y: field.y + (foot ? field.height - 1 : 1) };
      await page.mouse.move(corner.x, corner.y);
      await expect.poll(() => away(page, corner), { timeout: 10_000 }).toBeLessThan(40);
      await expect.poll(() => past(page), `right ${right}, foot ${foot}`).toEqual(INSIDE);
    }
  });

  test("he sleeps with his lantern out while setup waits in the chat, and holds still under reduced motion", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    const held = await installOnboarding(page, { picks: going("trial"), access: connected(30) });
    await page.goto("/top-picks");
    const frame = () => figure(page).evaluate((node) => Number((node as HTMLElement).style.getPropertyValue("--light-frame")));
    await expect.poll(frame).toBe(sheet.clips.asleep.still);
    await expect(onboarding(page).locator(".field-light")).toHaveAttribute("data-dark");

    held.access = connected();
    held.picks = reads(20, 0);
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("20", { timeout: 10_000 });
    await expect.poll(frame).toBe(sheet.clips.look.still);
    // Reduced motion leaves each change a transition of a hundredth of a millisecond, which holds the
    // old place until the next frame. A walk there would take many.
    await page.evaluate(() => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
    expect(await away(page, ".is-now"), "there at once, with no walk").toBeLessThan(1.5);
    held.picks = reads(21, 1);
    await expect(onboarding(page).locator(".invite-figure")).toHaveText("21", { timeout: 10_000 });
    await expect(onboarding(page).locator(".field-light-letter")).toBeHidden();
  });
});

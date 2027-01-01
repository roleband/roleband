/* Settings › AI: the Top picks card. Drawn only once Top picks is set up; it
   pauses and resumes the checks, says which assistant checks and when it last
   did, shows what the person is looking for, changes where the checks look,
   bounds the reading a day, and removes what the person gave, asking first. */

import AxeBuilder from "@axe-core/playwright";
import type { PicksScopeInput, PicksScopeResult, PicksScopeView, PicksState } from "../../src/api";
import { picksScopeFixture, picksStateFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { expect, mockApi, mockGet, test, type Page } from "./fixtures";
import { expectFullyVisible, laidOut, overlapping } from "./geometry";
import { expectOnTop, pointAndClick } from "./paint";
import { installSettingsRoutes } from "./settingsHarness";
import { healthyState } from "./topPicksHarness";

const BRIEF = "Beats a Senior Director of Engineering offer at 352,000 base. Principal or director level and above. "
  + "Leads a team or owns a product area. AI is the substance of the job.";

const setUp = (over: Partial<PicksState> = {}) => healthyState({
  schedule: "daily 09:30 and 17:30",
  brief_summary: BRIEF,
  ...over,
});

/** The AI tab with Top picks in `state`; every write answers with the state
 *  it asked for, and is recorded. */
async function openWith(page: Page, state: PicksState) {
  let current = state;
  const writes: { method: string; body: unknown }[] = [];
  await installSettingsRoutes(page);
  await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: current }));
  await mockApi(page, "PUT", "/api/picks/mode", (route) => {
    const body = route.request().postDataJSON() as { state?: "on" | "off"; daily_limit?: number };
    writes.push({ method: "PUT", body });
    current = {
      ...current,
      ...(body.state ? { state: body.state, health: body.state === "on" ? "healthy" : "off" } : {}),
      ...(body.daily_limit ? { daily_limit: body.daily_limit } : {}),
    } as PicksState;
    return route.fulfill({ json: current });
  });
  await mockApi(page, "DELETE", "/api/picks/setup", (route) => {
    writes.push({ method: "DELETE", body: null });
    current = picksStateFixture();
    return route.fulfill({ json: { briefs: 1, readings: 2, documents: 1, verdicts: 18, told: 0 } });
  });
  await page.goto("/settings/intelligence");
  return { writes };
}

const picksCard = (page: Page) => page.getByRole("region", { name: msg("shell-nav-top-picks") });

test("before setup the AI tab has no Top picks card", async ({ page }) => {
  await installSettingsRoutes(page);
  await page.goto("/settings/intelligence");
  await expect(page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") })).toBeVisible();
  await expect(page.getByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") })).toBeVisible();
  await expect(picksCard(page)).toHaveCount(0);
});

test("Top picks settings can be retried with the keyboard while Assistant apps stays usable", async ({ page }) => {
  await installSettingsRoutes(page);
  let available = false;
  await mockGet(page, "/api/picks/state", (route) => available
    ? route.fulfill({ json: setUp({ state: "off", health: "off", daily_limit: 320 }) })
    : route.fulfill({ status: 503, json: {} }));
  await page.goto("/settings/intelligence");

  const failure = page.getByRole("alert").filter({ hasText: msg("ai-top-picks-card-load-failed") });
  await expect(failure).toBeVisible();
  await expect(picksCard(page)).toHaveCount(0);

  const assistants = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  const allow = assistants.getByRole("checkbox", { name: msg("ai-assistants-card-allow-assistant-apps-to-connect") });
  await allow.click();
  await expect(allow).toBeChecked();
  await expect(page.getByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") })).toBeVisible();
  await expect(failure).toBeVisible();

  available = true;
  await failure.getByRole("button", { name: msg("common-try-again") }).press("Enter");
  const card = picksCard(page);
  const check = card.getByRole("checkbox", { name: msg("ai-top-picks-card-check") });
  await expect(check).toBeEnabled();
  await expect(check).not.toBeChecked();
  await expect(card.getByLabel(msg("ai-top-picks-card-limit"))).toHaveValue("320");
  await expect(card.getByRole("button", { name: msg("ai-top-picks-card-remove") })).toBeEnabled();
  await expect(failure).toHaveCount(0);
});

test("once set up the card sits after Assistant apps, with its five parts", async ({ page }) => {
  await openWith(page, setUp());
  const card = picksCard(page);
  await expect(card).toBeVisible();

  // After the assistants it depends on, before the capabilities.
  const assistants = await page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") }).boundingBox();
  const own = await card.boundingBox();
  const capabilities = await page.getByRole("region", { name: msg("ai-capabilities-card-extended-capabilities-2") }).boundingBox();
  expect(assistants!.y).toBeLessThan(own!.y);
  expect(own!.y).toBeLessThan(capabilities!.y);

  const status = msg("ai-top-picks-card-status", {
    state: "checked", host: msg("picks-host", { host: "claude-code" }), when: "2 hours ago",
  });
  await expect(card.getByText(`${status} · daily 09:30 and 17:30`)).toBeVisible();
  await expect(card.getByRole("checkbox", { name: msg("ai-top-picks-card-check") })).toBeChecked();
  await expect(card.getByText(BRIEF)).toBeVisible();
  const copy = card.getByRole("button", {
    name: msg("shared-copy-text", { text: msg("ai-top-picks-card-sentence") }),
  });
  await expect(copy).toBeVisible();
  // The sentence can be selected inside its button, for a refused clipboard.
  expect(await copy.getByText(msg("ai-top-picks-card-sentence")).evaluate((el) => getComputedStyle(el).userSelect)).toBe("text");
  await expect(card.getByLabel(msg("ai-top-picks-card-limit"))).toHaveValue("1000");
  await expect(card.getByRole("button", { name: msg("ai-top-picks-card-remove") })).toBeVisible();
});

test("the switch pauses the checks and resumes them, each a write of its own", async ({ page }) => {
  const { writes } = await openWith(page, setUp());
  const card = picksCard(page);
  const toggle = card.getByRole("checkbox", { name: msg("ai-top-picks-card-check") });

  // The whole row's switch is the target; the track is what the pointer hits.
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  await expect(card.getByText(msg("ai-top-picks-card-status", {
    state: "paused-checked", host: msg("picks-host", { host: "claude-code" }), when: "2 hours ago",
  }), { exact: true })).toBeVisible();
  await toggle.click();
  await expect(toggle).toBeChecked();
  expect(writes).toEqual([
    { method: "PUT", body: { state: "off" } },
    { method: "PUT", body: { state: "on" } },
  ]);
});

test("the daily limit refuses 0 and anything above the most, and saves a number in range", async ({ page }) => {
  const { writes } = await openWith(page, setUp());
  const card = picksCard(page);
  const field = card.getByLabel(msg("ai-top-picks-card-limit"));
  const range = msg("ai-top-picks-card-limit-range", { max: 5000 });

  for (const refused of ["0", "5001"]) {
    await field.fill(refused);
    await field.press("Enter");
    await expect(field).toHaveAttribute("aria-invalid", "true");
    await expect(card.getByText(range)).toBeVisible();
    // The refusal is the danger edge from the one rule in shell.css.
    const edge = await field.evaluate((el) => getComputedStyle(el).borderTopColor);
    const danger = await field.evaluate((el) => {
      const probe = document.createElement("i");
      probe.style.color = "var(--app-danger)";
      el.parentElement!.append(probe);
      const colour = getComputedStyle(probe).color;
      probe.remove();
      return colour;
    });
    expect(edge).toBe(danger);
  }
  await field.blur();
  expect(writes).toEqual([]);

  await field.fill("300");
  await field.press("Enter");
  await expect.poll(() => writes).toEqual([{ method: "PUT", body: { daily_limit: 300 } }]);
  // The keyboard stays in the field, and leaving it sends nothing more.
  await expect(field).toBeFocused();
  await field.blur();
  expect(writes).toHaveLength(1);
  await expect(field).not.toHaveAttribute("aria-invalid");
  await expect(card.getByText(range)).toHaveCount(0);
});

test("Remove asks first, and only the confirmation deletes", async ({ page }) => {
  const { writes } = await openWith(page, setUp());
  const card = picksCard(page);

  await card.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();
  const dialog = page.getByRole("dialog", { name: msg("ai-top-picks-card-remove-confirm-title") });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(msg("ai-top-picks-card-remove-confirm"))).toBeVisible();
  // A question that must be answered: the scrim does not close it.
  await page.mouse.click(5, 5);
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: msg("ai-aim-line-cancel") }).click();
  await expect(dialog).toHaveCount(0);
  expect(writes).toEqual([]);
  await expect(card).toBeVisible();

  await card.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();
  await dialog.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();
  await expect(card).toHaveCount(0);
  await expect(page.getByText(msg("ai-top-picks-card-removed"))).toBeVisible();
  expect(writes).toEqual([{ method: "DELETE", body: null }]);
});

for (const width of [1440, 2000]) {
  test(`long text wraps inside the card and nothing overlaps at ${width}`, async ({ page, isMobile }) => {
    test.skip(isMobile, "Settings is a desktop screen");
    await page.setViewportSize({ width, height: 1000 });
    const long = `${"Principal or director level and above, leading a team that owns an applied AI product area. ".repeat(4)}`
      + "Avoid-anything-that-is-a-pure-research-role-with-no-path-to-shipping-product-to-customers";
    await openWith(page, setUp({ brief_summary: long, schedule: "weekdays at 07:00, 12:30 and 18:00 local time" }));
    const card = picksCard(page);
    await expect(card.getByText(long)).toBeVisible();

    // Nothing pushes the card wider than its place on the tab.
    const widths = await card.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
    expect(widths.scroll).toBeLessThanOrEqual(widths.client);
    for (const control of [
      card.getByRole("button", { name: msg("shared-copy-text", { text: msg("ai-top-picks-card-sentence") }) }),
      card.getByRole("button", { name: msg("ai-top-picks-card-scope-edit") }),
      card.getByLabel(msg("ai-top-picks-card-limit")),
      card.getByRole("button", { name: msg("ai-top-picks-card-remove") }),
    ]) {
      // In view first: what is measured is clipping by the card, not the fold.
      await control.scrollIntoViewIfNeeded();
      await expectFullyVisible(control, "a control of the card");
    }
    // Each row's words against each control: the words never run under one.
    expect(overlapping(await laidOut(card, ".intel-picks-row-copy, .intel-picks-limit, .ui-btn, .ui-copy-field"))).toEqual([]);
  });
}

for (const theme of ["light", "dark"] as const) {
  test(`each control of the card wears the ring inside the card (${theme})`, async ({ page, isMobile }) => {
    test.skip(isMobile, "Tab order is a desktop keyboard contract");
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await openWith(page, setUp());
    const card = picksCard(page);
    const toggle = card.getByRole("checkbox", { name: msg("ai-top-picks-card-check") });
    await toggle.focus();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Shift+Tab");
    const field = card.getByLabel(msg("ai-top-picks-card-limit"));
    const stops = [
      toggle,
      card.getByRole("button", { name: msg("shared-copy-text", { text: msg("ai-top-picks-card-sentence") }) }),
      card.getByRole("button", { name: msg("ai-top-picks-card-scope-edit") }),
      field,
      card.getByRole("button", { name: msg("ai-top-picks-card-remove") }),
    ];
    for (const [i, stop] of stops.entries()) {
      if (i > 0) await page.keyboard.press("Tab");
      await expect(stop).toBeFocused();
      const ring = await stop.evaluate((el) => {
        const style = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        const offset = parseFloat(style.outlineOffset);
        const width = parseFloat(style.outlineWidth);
        const out = Math.max(0, offset + width);
        const host = el.closest("section")!.getBoundingClientRect();
        return {
          drawn: style.outlineStyle !== "none" && width >= 2,
          inside: r.left - out >= host.left && r.right + out <= host.right,
          offset,
        };
      });
      expect(ring.drawn, `stop ${i} draws a ring`).toBe(true);
      expect(ring.inside, `stop ${i}'s ring stays inside the card`).toBe(true);
      // A field rings inside its own edge, read while it has the focus.
      if (stop === field) expect(ring.offset, "the field's ring sits inside its edge").toBeLessThan(0);
    }
  });

  test(`the card and its question meet contrast and naming rules (${theme})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await openWith(page, setUp({ health: "late", waiting: 40 }));
    const card = picksCard(page);
    await expect(card).toBeVisible();
    const serious = async () => (await new AxeBuilder({ page }).include("[data-testid='top-picks-card']").analyze()).violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("; ")}`);
    expect(await serious()).toEqual([]);

    await card.getByRole("button", { name: msg("ai-top-picks-card-remove") }).click();
    const dialog = page.getByRole("dialog", { name: msg("ai-top-picks-card-remove-confirm-title") });
    await expect(dialog).toBeVisible();
    // It fades in: contrast is read once it has settled.
    await expect.poll(() => dialog.evaluate((el) => el.getAnimations({ subtree: true }).every((one) => one.playState === "finished"))).toBe(true);
    const inDialog = (await new AxeBuilder({ page }).include("[role='dialog']").analyze()).violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("; ")}`);
    expect(inDialog).toEqual([]);
  });

  test(`where the checks look, and its dialog, meet contrast and naming rules (${theme})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("theme", value), theme);
    await openScope(page);
    const dialog = await openEditor(page);
    // Every family of one kind on show, and a place search with its results.
    await dialog.getByRole("button", { name: msg("ai-top-picks-scope-kind-more", { kind: msg("vocab-track-management") }) }).click();
    await dialog.getByRole("combobox", { name: msg("ai-top-picks-scope-place-search") }).fill("United");
    await expect(page.getByRole("option", { name: "United States" })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.getAnimations().every((one) => one.playState === "finished"))).toBe(true);
    const inDialog = (await new AxeBuilder({ page }).include("[role='dialog']").include(".ui-picklist-layer").analyze()).violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("; ")}`);
    expect(inDialog).toEqual([]);
  });
}

/** The scope as the engine answers it once a change is applied: open roles
 *  and new ones a day as `counts` says. */
const scopeAfter = (counts: Partial<PicksScopeView["counts"]>, over: Partial<PicksScopeView> = {}): PicksScopeView => {
  const stored = picksScopeFixture().scope;
  return { ...stored, ...over, counts: { ...stored.counts, ...counts } };
};

/** Settings › AI with Top picks set up and its scope stored; every change is
 *  recorded. A dry run answers `counted` (or what it gives for that change), a
 *  save answers it saved with `undo`, and the undo puts the stored scope back. */
async function openScope(page: Page, { counted = scopeAfter({ open_roles: 7 }), undo }: {
  counted?: PicksScopeView | ((change: PicksScopeInput) => PicksScopeView);
  undo?: Omit<PicksScopeInput, "dry_run">;
} = {}) {
  const changes: PicksScopeInput[] = [];
  let current = picksScopeFixture();
  await mockGet(page, "/api/picks/scope", (route) => route.fulfill({ json: current }));
  await mockApi(page, "PATCH", "/api/picks/scope", (route) => {
    const change = route.request().postDataJSON() as PicksScopeInput;
    changes.push(change);
    const undoing = undo !== undefined && change.if_revision === undo.if_revision && !change.dry_run;
    const scope = undoing ? scopeAfter({}, { revision: 3 }) : typeof counted === "function" ? counted(change) : counted;
    const answer: PicksScopeResult = {
      saved: !change.dry_run,
      changed: ["levels"],
      scope,
      before: current.scope.counts,
      more_open_roles: scope.counts.open_roles - current.scope.counts.open_roles,
      undo: !change.dry_run && !undoing && undo ? { operation: "picks.scope.patch", arguments: undo } : null,
    };
    if (!change.dry_run) current = { ...current, scope };
    return route.fulfill({ json: answer });
  });
  await openWith(page, setUp());
  return { changes };
}

/** Change, pointed at where it paints; the dialog opens with its heading
 *  painted on top, so no layer of the page covers it. */
async function openEditor(page: Page) {
  const row = page.getByRole("group", { name: msg("ai-top-picks-card-scope") });
  const change = row.getByRole("button", { name: msg("ai-top-picks-card-scope-edit") });
  await change.scrollIntoViewIfNeeded();
  await expectOnTop(change, "Change");
  await pointAndClick(page, change);
  const dialog = page.getByRole("dialog", { name: msg("ai-top-picks-card-scope") });
  await expect(dialog).toBeVisible();
  await expectOnTop(dialog.getByRole("heading", { name: msg("ai-top-picks-card-scope") }), "the dialog's heading");
  return dialog;
}

test("where the checks look lists the stored scope under the brief, before the daily limit", async ({ page }) => {
  await openScope(page);
  const card = picksCard(page);
  const row = card.getByRole("group", { name: msg("ai-top-picks-card-scope") });

  await expect(row).toContainText(msg("taxonomy-place-silicon-valley"));
  await expect(row).toContainText(msg("ai-top-picks-card-scope-count", { count: 4 }));
  const scope = await row.boundingBox();
  const brief = await card.getByText(BRIEF).boundingBox();
  const limit = await card.getByLabel(msg("ai-top-picks-card-limit")).boundingBox();
  expect(brief!.y).toBeLessThan(scope!.y);
  expect(scope!.y).toBeLessThan(limit!.y);
});

test("a scope wider than the Radar is counted before Save, saved with one write, and undone from the toast", async ({ page }) => {
  const undo: Omit<PicksScopeInput, "dry_run"> = { if_revision: 2, remove_levels: ["senior"], remove_places: ["new_york"] };
  // A draft that names New York counts 7; one without it counts 5. The count
  // of an earlier draft stays on screen until the next one is asked, so only
  // the full change's own answer reads "7 … 3 more".
  const counted = (change: PicksScopeInput) =>
    scopeAfter({ open_roles: change.add_places?.includes("new_york") ? 7 : 5 }, { revision: 2 });
  const { changes } = await openScope(page, { counted, undo });
  const dialog = await openEditor(page);
  const save = dialog.getByRole("button", { name: msg("ai-aim-line-save") });
  await expect(save).toBeDisabled();

  await dialog.getByRole("checkbox", { name: msg("taxonomy-band-senior") }).check();
  await dialog.getByRole("combobox", { name: msg("ai-top-picks-scope-place-search") }).fill(msg("taxonomy-place-new-york").slice(0, 3));
  await page.getByRole("option", { name: msg("taxonomy-place-new-york") }).click();
  await expect(dialog.getByText(msg("ai-top-picks-scope-counts", { count: 7, change: 3, direction: "more" }))).toBeVisible();
  expect(changes.every((change) => change.dry_run)).toBe(true);
  expect(changes.at(-1)).toEqual({ if_revision: 1, dry_run: true, add_levels: ["senior"], add_places: ["new_york"] });

  await save.click();
  await expect(dialog).toHaveCount(0);
  expect(changes.filter((change) => !change.dry_run)).toEqual([
    { if_revision: 1, dry_run: false, add_levels: ["senior"], add_places: ["new_york"] },
  ]);
  const row = picksCard(page).getByRole("group", { name: msg("ai-top-picks-card-scope") });
  await expect(row).toContainText(msg("ai-top-picks-card-scope-count", { count: 7 }));

  await page.getByRole("button", { name: msg("common-undo") }).click();
  await expect(page.getByText(msg("ai-top-picks-scope-undone"))).toBeVisible();
  expect(changes.at(-1)).toEqual({ ...undo, dry_run: false });
  await expect(row).toContainText(msg("ai-top-picks-card-scope-count", { count: 4 }));
});

test("a filter left empty blocks Save with its reason, and nothing is sent", async ({ page }) => {
  const { changes } = await openScope(page);
  const dialog = await openEditor(page);

  await dialog.getByRole("button", { name: msg("ai-top-picks-scope-place-remove", { place: msg("taxonomy-place-silicon-valley") }) }).click();
  await expect(dialog.getByText(msg("ai-top-picks-scope-empty", { filter: "places" }))).toBeVisible();
  await expect(dialog.getByRole("button", { name: msg("ai-aim-line-save") })).toBeDisabled();
  // Long enough for a count to have been asked, had one been.
  await page.waitForTimeout(600);
  expect(changes).toEqual([]);

  // Cancel keeps the stored scope.
  await dialog.getByRole("button", { name: msg("ai-aim-line-cancel") }).click();
  await expect(dialog).toHaveCount(0);
  await expect(picksCard(page).getByRole("group", { name: msg("ai-top-picks-card-scope") })).toContainText(msg("taxonomy-place-silicon-valley"));
});

test("the place search opens its matches over the window, which keeps its size and place, and Escape closes only them", async ({ page, isMobile }) => {
  test.skip(isMobile, "Settings is a desktop screen");
  await page.setViewportSize({ width: 1440, height: 800 });
  await openScope(page);
  const dialog = await openEditor(page);
  const search = dialog.getByRole("combobox", { name: msg("ai-top-picks-scope-place-search") });
  await expect(search).toHaveAttribute("placeholder", msg("ai-top-picks-scope-place-search"));
  // One frame, the field's own: the input inside it draws none.
  expect(await search.evaluate((el) => getComputedStyle(el).borderTopWidth)).toBe("0px");
  await search.scrollIntoViewIfNeeded();
  const settled = () => page.evaluate(() => document.getAnimations().every((one) => one.playState === "finished"));
  await expect.poll(settled).toBe(true);
  const before = (await dialog.boundingBox())!;
  const same = async () => {
    const now = (await dialog.boundingBox())!;
    expect(Math.abs(now.y - before.y)).toBeLessThan(1);
    expect(Math.abs(now.height - before.height)).toBeLessThan(1);
  };

  await search.click();
  await search.pressSequentially("Unit");
  const matches = page.getByRole("listbox", { name: msg("ai-top-picks-card-scope-places") });
  await expect(matches.getByRole("option")).toHaveCount(2);
  await expect.poll(settled).toBe(true);
  await same();
  // The layer opens under the field (the search's own frame), as wide as it.
  const field = (await search.locator("xpath=..").boundingBox())!;
  const layer = (await page.locator(".ui-picklist-layer").boundingBox())!;
  expect(layer.y).toBeGreaterThanOrEqual(field.y + field.height - 1);
  expect(Math.abs(layer.x - field.x), "the layer starts at the field's left edge").toBeLessThan(1);
  expect(Math.abs(layer.width - field.width), "the layer is as wide as the field").toBeLessThan(1);

  await search.fill("Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogochzzzzzzzz");
  await expect(page.getByText(msg("ai-top-picks-scope-place-none"))).toBeVisible();
  await same();

  await search.fill("Unit");
  await expect(matches).toBeVisible();
  await search.press("Escape");
  await expect(matches).toHaveCount(0);
  await expect(dialog).toBeVisible();
  await expect(search).toBeFocused();
  await expect(search).toHaveValue("Unit");
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(dialog.getByRole("button", { name: msg("ai-top-picks-scope-place-remove", { place: "United Kingdom" }) })).toBeVisible();
  await expect(search).toHaveValue("");
  await expect(search).toBeFocused();
});

test("the scope dialog fits a 1440 window with every kind open, and scrolls inside itself", async ({ page, isMobile }) => {
  test.skip(isMobile, "Settings is a desktop screen");
  await page.setViewportSize({ width: 1440, height: 800 });
  await openScope(page);
  const dialog = await openEditor(page);
  for (const kind of [msg("vocab-track-management"), msg("vocab-track-product-program")]) {
    const more = dialog.getByRole("button", { name: msg("ai-top-picks-scope-kind-more", { kind }) });
    if ((await more.getAttribute("aria-expanded")) === "false") await more.click();
  }
  const save = dialog.getByRole("button", { name: msg("ai-aim-line-save") });
  await save.scrollIntoViewIfNeeded();
  await expectFullyVisible(save, "Save");
  const form = dialog.locator(".intel-scope-form");
  const widths = await form.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
  expect(widths.scroll).toBeLessThanOrEqual(widths.client);
  expect(overlapping(await laidOut(form, ".intel-scope-choice"))).toEqual([]);
  // A choice names a value in body type, not in the form's uppercase field-label style.
  const choice = await dialog.getByRole("checkbox", { name: msg("taxonomy-band-senior") }).evaluate((el) => {
    const style = getComputedStyle(el.closest("label")!);
    return { transform: style.textTransform, family: style.fontFamily };
  });
  expect(choice.transform).toBe("none");
  expect(choice.family).not.toMatch(/mono/i);
});

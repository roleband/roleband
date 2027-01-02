/* The Intelligence tab: where each capability runs, the matching-tier field,
   and the switch/setup flows for assistants, your own model and online
   services. The switch tests carry the confirm/cancel workflow. */

import { expect, mockApi, mockGet, test } from "./fixtures";
import type { CloudLLMState, LocalLLMState, LocalLLMTestResult, LocalServerControlResult, LocalServerStatus } from "../../src/api";
import {
  agentAccessFixture,
  agentAppFixture,
  cloudModelProfileFixture,
  jobFixture,
  jobListFixture,
  localModelStateFixture,
  localModelTestResultFixture,
  localServerStatusFixture,
} from "../../src/test/fixtures";
import { installSettingsRoutes, intelligence, intelligenceFit, otherLocalModelProfile } from "./settingsHarness";
import { msg } from "../../src/test/msg";
import { bootPseudo } from "./pseudoScan";
import { edgesWhileGrowing, expectFullyVisible, hiddenEdges, laidOut, offWholePixels, overlapping, WHOLE } from "./geometry";

test.beforeEach(async ({ page }) => {
  await installSettingsRoutes(page);
});

test("intelligence states where each capability runs, up front", async ({ page }) => {
  await page.goto("/settings/intelligence");

  // Three cards, each an instrument — no Advanced drawer, no Experimental pen.
  const ranking = page.getByRole("region", { name: "Fit ranking" });
  const assistants = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });
  await expect(ranking).toBeVisible();
  await expect(assistants).toBeVisible();
  await expect(capabilities).toBeVisible();
  await expect(page.getByText("Advanced", { exact: true })).toHaveCount(0);

  // Origin is a label on the card, not a discovery at the bottom of the page.
  await expect(ranking.getByText("On this computer")).toBeVisible();
  await expect(assistants.getByText(msg("ai-origin-badge-cloud-connected", { choice: "no" }), { exact: true })).toBeVisible();
  // The header states the direction of travel; the recipients are named on the
  // tiles, so the header does not date itself when a third client appears.
  await expect(assistants.getByText(/Anthropic, OpenAI/)).toHaveCount(0);
});

test("the field puts the selected roles on top, named beside it", async ({ page }) => {
  await page.route("/api/jobs?**", (route) => route.fulfill({
    json: {
      ...jobListFixture,
      ranked_by: "intent",
      items: jobListFixture.items.slice(0, 2),
    },
  }));
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  await expect(ranking.getByText(/1,410 open roles, ranked by how well they fit/)).toBeVisible();
  await expect(ranking.getByText("leadership in AI/frontier tech")).toBeVisible();
  // The instrument itself, with its band counts readable to assistive tech.
  await expect(ranking.getByRole("group", { name: /Strong 62/ })).toBeVisible();
  await expect(ranking.getByText("Preview")).toBeVisible();
  await expect(ranking.getByText(/your best fits/)).toBeVisible();

  // The selected roles link to the roles themselves.
  const first = ranking.getByRole("link", { name: jobListFixture.items[0].title });
  await expect(first).toBeVisible();
});

test("the aim sentence is edited on the ranking card and saves alone", async ({ page }) => {
  let written: unknown = null;
  await mockApi(page, "PUT", "/api/settings/intent", async (route) => {
    written = route.request().postDataJSON();
    await route.fulfill({ json: { intent_statement: "Staff infrastructure leadership" } });
  });
  // The ranking answers with whatever sentence is SAVED, as the server does.
  // Answering by read count (first read old, later reads new) breaks under
  // the dev server's StrictMode: effects run twice on mount there, so the
  // second mount read would already serve the new sentence.
  let fitReads = 0;
  await page.unroute("/api/intelligence/fit");
  await mockGet(page, "/api/intelligence/fit", (route) => {
    fitReads += 1;
    return route.fulfill({
      json: written === null
        ? intelligenceFit
        : { ...intelligenceFit, intent_statement: "Staff infrastructure leadership" },
    });
  });
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  await expect(ranking.getByText("leadership in AI/frontier tech")).toBeVisible();
  await expect(ranking.getByRole("link", { name: /Direction/ })).toHaveCount(0);

  await ranking.getByRole("button", { name: "Edit your aim" }).click();
  const input = ranking.getByLabel("Your aim, in one sentence");
  await expect(input).toBeFocused();
  await input.fill("Staff infrastructure leadership");
  const readsBeforeSave = fitReads;
  await ranking.getByRole("button", { name: "Save" }).click();

  await expect.poll(() => written).toEqual({ intent_statement: "Staff infrastructure leadership" });
  await expect(ranking.getByText("Staff infrastructure leadership")).toBeVisible();
  await expect(ranking.getByRole("button", { name: "Edit your aim" })).toBeFocused();
  // A new sentence re-ranks every role: the save reads the ranking again.
  expect(fitReads).toBeGreaterThan(readsBeforeSave);
});

test("clicking a band of the field previews that band's roles; clicking again goes back", async ({ page }) => {
  await page.route("/api/jobs?**", (route) => route.fulfill({
    json: { ...jobListFixture, ranked_by: "intent", items: jobListFixture.items.slice(0, 2) },
  }));
  await page.route("/api/intelligence/fit/band/weak**", (route) => route.fulfill({
    json: {
      band: "weak",
      items: [{ ...jobFixture, id: 909, title: "Regional Retail Ops Lead", company: "meta" }],
    },
  }));
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  const weak = ranking.getByRole("button", { name: "Weak: 492 roles" });
  await expect(weak).toHaveAttribute("aria-pressed", "false");

  // Click: the preview swaps to the band's sample and names the pool it drew from.
  await weak.click();
  await expect(weak).toHaveAttribute("aria-pressed", "true");
  await expect(ranking.getByText(/the strongest of Weak · 492 roles/)).toBeVisible();
  await expect(ranking.getByRole("link", { name: "Regional Retail Ops Lead" })).toBeVisible();
  await expect(ranking.getByText(/\+491 more/)).toBeVisible();

  // Click again: back to the best matches.
  await weak.click();
  await expect(ranking.getByText(/your best fits/)).toBeVisible();
  await expect(ranking.getByRole("link", { name: jobListFixture.items[0].title })).toBeVisible();
});

test("a switch is never one click: the confirm states the trade, the cost and the way back", async ({ page }) => {
  let tierWrite: unknown = null;
  await page.route("/api/intelligence/matching/tier", async (route) => {
    tierWrite = route.request().postDataJSON();
    await route.fulfill({ json: intelligence });
  });
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  // Named for a person, never by the quantization.
  await expect(ranking.getByText("Big model")).toBeVisible();
  await expect(page.getByText(/Exact|Compact|fp32|int8/)).toHaveCount(0);

  await ranking.getByRole("button", { name: "Switch to the small model" }).click();
  const dialog = page.getByRole("dialog", { name: "Ranking model switch" });
  await expect(dialog).toBeVisible();

  // The accessible name is a heading the user can see, not a second string
  // only assistive tech is told.
  await expect(dialog.getByRole("heading", { name: "Ranking model switch" })).toBeVisible();

  // A work order: the routing slip states the direction, the hero states the
  // measured cost — duration plus the exact role count.
  await expect(dialog.getByText("about 15 min")).toBeVisible();
  await expect(dialog.getByText(/4,114 roles re-ranked/)).toBeVisible();

  // The recommendation reads in two tiers. The lead is the decision, split
  // into its two thoughts — the verdict, then the one reason to switch anyway;
  // the evidence is its own quieter line below. The limit is RAM — disk is
  // never mentioned.
  await expect(dialog.getByText("The big model produces better results.")).toBeVisible();
  await expect(dialog.getByText("Switch only if you want to free RAM.")).toBeVisible();
  // The evidence is a labelled comparison of two real readings, not prose.
  await expect(dialog.getByText("Small model is built for")).toBeVisible();
  await expect(dialog.getByText("16 GB")).toBeVisible();
  await expect(dialog.getByText(msg("ai-matching-model-your-computer-has"))).toBeVisible();
  await expect(dialog.getByText("32 GB")).toBeVisible();
  await expect(dialog.getByText(/disk|storage/i)).toHaveCount(0);

  // The actions are a row, not a stacked column (the ledger form's own
  // `> div { display: grid }` would pile them vertically if it won).
  const cancelBox = await dialog.getByRole("button", { name: "Cancel" }).boundingBox();
  const startBox = await dialog.getByRole("button", { name: "Start the switch" }).boundingBox();
  expect(Math.abs((cancelBox?.y ?? 0) - (startBox?.y ?? 99))).toBeLessThan(4);

  // The shell takes focus on open but must not paint a focus ring around the
  // whole dialog — and focus is never on the confirm, so a stray Enter on open
  // cannot commit the switch.
  await expect(dialog).toHaveCSS("outline-style", "none");

  // The awake requirement and both escape hatches.
  await expect(dialog.getByText(/Keep the computer awake/)).toBeVisible();
  await expect(dialog.getByText(/Keep working while it runs/)).toBeVisible();
  await expect(dialog.getByText(/Stop anytime, restart anytime. Nothing is lost/)).toBeVisible();

  // Cancelling changes nothing at all.
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  expect(tierWrite).toBeNull();

  await ranking.getByRole("button", { name: "Switch to the small model" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Start the switch" }).click();
  await expect.poll(() => tierWrite).toEqual({ tier: "int8" });
});

test("a running switch shows progress and stops by going back, never by a bare kill", async ({ page }) => {
  let stopped = false;
  const converting = {
    ...intelligence,
    matching: {
      ...intelligence.matching,
      tier: "int8",
      chosen_by: "user",
      reembedding: true,
      job_phase: "converting",
      corpus_embedded: 1212,
      stale_count: 2902,
      estimate_seconds: 780,
    },
  };
  await page.route("/api/intelligence", (route) =>
    route.fulfill({ json: stopped ? intelligence : converting }));
  await page.route("/api/intelligence/matching/stop", async (route) => {
    stopped = true;
    await route.fulfill({ json: intelligence });
  });
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  await expect(ranking.getByText("Switching to the small model")).toBeVisible();
  await expect(ranking.getByRole("progressbar", { name: "Switching progress" })).toBeVisible();
  await expect(ranking.getByText(/1,212 of 4,114 roles updated · about 13 min left/)).toBeVisible();
  await expect(ranking.getByText(/keep working meanwhile/)).toHaveCount(0);

  // One action, and it means stop AND revert — a bare stop would leave the
  // nightly pass to finish the switch the user just cancelled.
  await ranking.getByRole("button", { name: "Stop and go back to the big model" }).click();
  await expect.poll(() => stopped).toBe(true);
  await expect(ranking.getByText("Big model")).toBeVisible();
});

test("a model download can be stopped before any roles are converted", async ({ page }) => {
  let stopped = false;
  const downloading = {
    ...intelligence,
    matching: {
      ...intelligence.matching,
      tier: "int8",
      chosen_by: "user",
      status: "downloading",
      reembedding: true,
      job_phase: "downloading",
      downloaded_bytes: 96 * 1024 ** 2,
      total_bytes: 146 * 1024 ** 2,
      corpus_embedded: 0,
      stale_count: 4114,
    },
  };
  await page.route("/api/intelligence", (route) =>
    route.fulfill({ json: stopped ? intelligence : downloading }));
  await page.route("/api/intelligence/matching/stop", async (route) => {
    stopped = true;
    await route.fulfill({ json: intelligence });
  });
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  await expect(ranking.getByText(/downloading, 96 of 146 MB/)).toBeVisible();
  await ranking.getByRole("button", { name: "Stop and go back to the big model" }).click();

  await expect.poll(() => stopped).toBe(true);
  await expect(ranking.getByText("Big model")).toBeVisible();
});

test("a switch that stopped halfway says so instead of looking finished", async ({ page }) => {
  await page.route("/api/intelligence", (route) => route.fulfill({
    json: {
      ...intelligence,
      matching: {
        ...intelligence.matching,
        tier: "int8",
        chosen_by: "user",
        reembedding: false,
        job_phase: "none",
        stale_count: 2264,
        other_tier_count: 2264,
        estimate_seconds: 660,
      },
    },
  }));
  let resumed = false;
  await page.route("/api/intelligence/matching/resume", async (route) => {
    resumed = true;
    await route.fulfill({ json: intelligence });
  });
  await page.goto("/settings/intelligence");

  const ranking = page.getByRole("region", { name: "Fit ranking" });
  await expect(ranking.getByText("The switch to the small model is paused.")).toBeVisible();
  await expect(ranking.getByText(/The rest finishes tonight on its own/)).toBeVisible();
  await expect(ranking.getByText("1,850 of 4,114 roles updated")).toBeVisible();

  // Finishing is its OWN call: re-selecting the tier would pin the choice and
  // start nothing, because the tier is not the thing that is changing.
  await ranking.getByRole("button", { name: /Finish now, about 11 min/ }).click();
  await expect.poll(() => resumed).toBe(true);
});

test("a drag that starts on the ranking model's label copies the label with its value", async ({ page, isMobile }) => {
  test.skip(isMobile, "drag-to-select is a pointer gesture; touch selects by long-press");
  await page.route("/api/jobs?**", (route) => route.fulfill({
    json: { ...jobListFixture, ranked_by: "intent", items: jobListFixture.items.slice(0, 2) },
  }));
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/settings/intelligence");
  const ranking = page.getByRole("region", { name: "Fit ranking" });
  const selectionAfterDrag = async (from: { x: number; y: number }, to: { x: number; y: number }) => {
    await page.evaluate(() => window.getSelection()?.removeAllRanges());
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 12 });
    const text = await page.evaluate(() => window.getSelection()?.toString() ?? "");
    await page.mouse.up();
    return text.replace(/\s+/g, " ").trim();
  };
  /* A point on an element's own text, not the empty space around it. */
  const onText = (target: ReturnType<typeof page.locator>, edge: "start" | "end") => target.evaluate((element, at) => {
    const range = document.createRange();
    range.selectNodeContents(element);
    const rects = [...range.getClientRects()];
    const rect = at === "start" ? rects[0] : rects[rects.length - 1];
    return { x: at === "start" ? rect.left + 2 : rect.right - 1, y: rect.top + rect.height / 2 };
  }, edge);

  /* In Chromium a drag that starts on unselectable text selects nothing at
     all, so a label that names a value must stay selectable: the copy carries
     the label with its value. The label is uppercased by CSS, and a copy
     carries that case. */
  const label = ranking.getByText("Ranking model", { exact: true });
  const model = ranking.getByText("Big model", { exact: true });
  await expect(model).toBeVisible();
  await label.scrollIntoViewIfNeeded();
  const line = await selectionAfterDrag(await onText(label, "start"), await onText(model, "end"));
  expect(line).toMatch(/^Ranking model Big model$/i);

  // The switch dialog: a drag from its heading down to the cost takes the
  // heading, the route and the cost.
  await ranking.getByRole("button", { name: "Switch to the small model" }).click();
  const dialog = page.getByRole("dialog", { name: "Ranking model switch" });
  const heading = dialog.getByRole("heading", { name: "Ranking model switch" });
  await expect(heading).toBeVisible();
  // The dialog eases in; text measured mid-motion is not where the pointer lands.
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  const order = await selectionAfterDrag(
    await onText(heading, "start"),
    await onText(dialog.getByText("about 15 min"), "end"),
  );
  expect(order).toMatch(/^Ranking model switch\b/i);
  expect(order).toContain("Small model");
  expect(order).toMatch(/about 15 min$/);
});

test("assistants: one switch lets apps connect, its gear holds back from all apps, an app's gear from that app", async ({
  page,
  isMobile,
}) => {
  await page.goto("/settings/intelligence");
  const assistants = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });

  // Before anything can connect, the card says what apps do, and there is no
  // gear: nothing they get can be set yet.
  await expect(assistants.getByText(msg("ai-assistants-card-what-apps-do"))).toBeVisible();
  const gears = assistants.locator(".intel-gear");
  await expect(gears).toHaveCount(0);

  // Nothing is reachable until the gate is on, and that holds for every tile,
  // the open door included.
  const setup = assistants.getByRole("button", { name: msg("ai-assistants-card-connect") });
  await expect(setup).toHaveCount(3);
  for (let i = 0; i < 3; i++) {
    await expect(setup.nth(i)).toBeDisabled();
    // An unavailable action names what would make it available.
    await expect(setup.nth(i)).toHaveAttribute("title", "Allow assistant apps to connect first");
  }
  // One consent: there is no second switch for changes.
  await expect(assistants.getByRole("checkbox")).toHaveCount(1);

  await assistants.getByLabel("Allow assistant apps to connect").click();
  await expect(assistants.getByLabel("Allow assistant apps to connect")).toBeChecked();
  await expect(setup.first()).toBeEnabled();
  await expect(assistants.getByText(msg("ai-assistants-card-off-nothing-leaves-this-computer", { choice: "yes" }))).toBeVisible();
  // With nothing held back, the last line says nothing.
  await expect(assistants.locator(".intel-access-held")).toBeEmpty();
  await expect(assistants.getByText(msg("ai-assistants-card-what-apps-do"))).toHaveCount(0);
  // One gear beside the switch and one on every app's card, in one column.
  await expect(gears).toHaveCount(4);
  if (!isMobile) {
    const rights = await gears.evaluateAll((all) => all.map((one) => Math.round(one.getBoundingClientRect().right)));
    expect(new Set(rights).size, "the gears stand in one column").toBe(1);
  }

  // What all apps get: every choice is a column heading said once, and each radio is
  // named by its row and column.
  const cell = (row: string, column: string) => msg("ai-access-dialog-cell", { row, column });
  const offerKept = cell(msg("ai-access-dialog-offer"), msg("ai-access-dialog-not-shared"));
  await assistants.getByRole("button", { name: msg("ai-access-dialog-title") }).click();
  const customize = page.getByRole("dialog", { name: msg("ai-access-dialog-title") });
  await expect(customize).toBeVisible();
  await expect(customize.getByRole("radio")).toHaveCount(23);
  await expect(customize.getByRole("columnheader", { name: msg("ai-access-dialog-any-model") })).toHaveCount(1);
  if (!isMobile) {
    // A choice sits under its heading, and both grids put their first choice
    // in the same column, so the two read as one form.
    const centre = async (box: Promise<{ x: number; width: number } | null>) => {
      const b = (await box)!;
      return b.x + b.width / 2;
    };
    // The dialog grows in as it opens: read positions once it has settled, or
    // two readings land on different frames of its scale.
    await expect.poll(() => customize.evaluate((el) => el.getAnimations().every((one) => one.playState === "finished"))).toBe(true);
    const heading = await centre(customize.getByRole("columnheader", { name: msg("ai-access-dialog-not-shared") }).boundingBox());
    const offer = await centre(customize.getByRole("radio", { name: offerKept }).boundingBox());
    expect(Math.abs(heading - offer)).toBeLessThan(3);
    const postings = await centre(customize.getByRole("radio", { name: cell(msg("ai-access-dialog-postings"), msg("ai-access-dialog-any-model")) }).boundingBox());
    const tracking = await centre(customize.getByRole("radio", { name: cell(msg("ai-access-dialog-tracking-progress"), msg("ai-access-dialog-on")) }).boundingBox());
    expect(Math.abs(postings - tracking)).toBeLessThan(3);
  }

  const saved = page.waitForRequest((request) => request.method() === "PATCH" && request.url().endsWith("/api/intelligence/agents"));
  await customize.getByRole("radio", { name: offerKept }).click();
  expect((await saved).postDataJSON()).toEqual({ categories: { offer: "not_shared" } });
  await expect(customize.getByRole("radio", { name: offerKept })).toBeChecked();
  await customize.getByRole("button", { name: "Done" }).click();
  await expect(customize).toBeHidden();
  const held = assistants.locator(".intel-access-held");
  await expect(held).toContainText(msg("ai-assistants-card-all-apps"));
  await expect(held).toContainText(msg("ai-assistants-card-not-shared", { list: msg("ai-access-dialog-offer") }));

  // What one app gets: Offer is locked, held back for all apps, and a choice
  // saves for that app alone.
  const codexName = msg("ai-assistants-card-app-codex-app");
  const codexTitle = msg("ai-access-dialog-app-title", { app: codexName });
  await assistants.getByRole("button", { name: codexTitle }).click();
  const codex = page.getByRole("dialog", { name: codexTitle });
  await expect(codex).toBeVisible();
  await expect(codex.getByRole("checkbox")).toHaveCount(0);
  await expect(codex.getByRole("img", { name: msg("ai-access-dialog-locked-cell", { row: msg("ai-access-dialog-offer") }) })).toBeVisible();
  await expect(codex.getByText(msg("ai-access-dialog-held-for-all"))).toBeVisible();
  const trackingOff = cell(msg("ai-access-dialog-tracking-progress"), msg("ai-access-dialog-off"));
  const appSaved = page.waitForRequest((request) => request.method() === "PATCH" && request.url().endsWith("/api/intelligence/agents/apps/codex"));
  await codex.getByRole("radio", { name: trackingOff }).click();
  expect((await appSaved).postDataJSON()).toEqual({ groups: { tracking_progress: "off" } });
  await expect(codex.getByRole("radio", { name: trackingOff })).toBeChecked();
  await codex.getByRole("button", { name: "Done" }).click();
  await expect(codex).toBeHidden();
  await expect(held).toContainText(codexName);
  await expect(held).toContainText(msg("ai-assistants-card-changes-off", { list: msg("ai-access-dialog-tracking-progress") }));

  // Connect is a dialog carrying the literal command, run once in a terminal.
  await setup.first().click();
  const dialog = page.getByRole("dialog", { name: msg("ai-assistants-card-connect-claude-code") });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("~/.local/bin/roleband connect claude-code --apply", { exact: true })).toBeVisible();
  await expect(dialog.getByText(msg("ai-assistants-card-run-this-once-in-a"), { exact: false })).toBeVisible();
  await expect(dialog.getByText(/mcpServers|codex mcp add/)).toHaveCount(0);
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(dialog).toBeHidden();

  // The open door names no host's setup: the app runs `roleband` itself.
  await setup.nth(2).click();
  const other = page.getByRole("dialog", { name: msg("ai-assistants-card-connect-another-app") });
  await expect(other).toBeVisible();
  await expect(other.getByText(msg("ai-assistants-card-let-the-app-run-commands"), { exact: false })).toBeVisible();
  await expect(other.getByText("roleband capabilities", { exact: true })).toBeVisible();
  await expect(other.getByText(/roleband connect/)).toHaveCount(0);
  await other.getByRole("button", { name: "Done" }).click();
  await expect(other).toBeHidden();
});

test("assistants: each app is one row, its connection button and gear in line with every other app's", async ({
  page,
  isMobile,
}) => {
  const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
  await mockApi(page, ["GET", "PUT"], "/api/intelligence/agents", (route) => route.fulfill({
    json: {
      ...agentAccessFixture,
      enabled: true,
      allow_writes: true,
      apps: [
        // Mid-bucket, so the page's own clock reads the same "3h ago".
        agentAppFixture("claude-code", "connected", minutesAgo(180)),
        agentAppFixture("codex", "connected", null),
        agentAppFixture("other", null, null),
      ],
    },
  }));
  await page.goto("/settings/intelligence");
  const assistants = page.getByRole("region", { name: msg("ai-assistants-card-assistant-apps-2") });
  const tile = (name: string) => assistants.locator(".intel-tile").filter({ hasText: name });
  const apps = [
    [tile(msg("ai-assistants-card-app-claude-code")), msg("ai-assistants-card-app-claude-code")],
    [tile(msg("ai-assistants-card-app-codex-app")), msg("ai-assistants-card-app-codex-app")],
    [tile(msg("ai-assistants-card-app-other-app")), msg("ai-assistants-card-app-other-app")],
  ] as const;
  const [[claude], , [other]] = apps;

  await expect(claude.getByText(msg("ai-assistants-card-app-state", {
    state: "used", service: msg("ai-assistants-card-anthropic"), age: "3h ago",
  }))).toBeVisible();
  // Connected is the button's state; the one app with nothing to show keeps Connect.
  await expect(assistants.getByRole("button", { name: msg("ai-assistants-card-connected") })).toHaveCount(2);
  await expect(other.getByRole("button", { name: msg("ai-assistants-card-connect") })).toBeVisible();

  const rows: { button: { x: number; y: number; width: number; height: number }; gear: { x: number; y: number; width: number; height: number } }[] = [];
  for (const [box, name] of apps) {
    const button = box.locator(".intel-connect");
    const gear = box.getByRole("button", { name: msg("ai-access-dialog-app-title", { app: name }) });
    await expect(gear).toBeEnabled();
    const [tileBox, textBox, buttonBox, gearBox] = await Promise.all([
      box.boundingBox(), box.locator(".intel-tile-state").boundingBox(), button.boundingBox(), gear.boundingBox(),
    ]);
    // One row on a desktop: both buttons after the text. On a phone they sit
    // under it. Either way the gear follows the button, one height and one
    // centre line, inside the card.
    if (isMobile) expect(buttonBox!.y).toBeGreaterThanOrEqual(textBox!.y + textBox!.height - 0.5);
    else expect(buttonBox!.x).toBeGreaterThanOrEqual(textBox!.x + textBox!.width - 0.5);
    expect(gearBox!.x).toBeGreaterThanOrEqual(buttonBox!.x + buttonBox!.width);
    expect(gearBox!.x + gearBox!.width).toBeLessThanOrEqual(tileBox!.x + tileBox!.width);
    expect(Math.abs(buttonBox!.height - gearBox!.height)).toBeLessThan(1);
    expect(Math.abs(buttonBox!.y + buttonBox!.height / 2 - (gearBox!.y + gearBox!.height / 2))).toBeLessThan(1);
    rows.push({ button: buttonBox!, gear: gearBox! });
  }
  // Connect and Connected take one width and one column, and the gears one
  // column with the gear beside the switch.
  const allGear = (await assistants.getByRole("button", { name: msg("ai-access-dialog-title") }).boundingBox())!;
  for (const row of rows) {
    expect(Math.abs(row.button.x - rows[0].button.x)).toBeLessThan(1);
    expect(Math.abs(row.button.width - rows[0].button.width)).toBeLessThan(1);
    expect(Math.abs(row.gear.x - allGear.x)).toBeLessThan(1);
  }
  if (!isMobile) {
    // The cards keep one height whatever each one shows.
    const heights = await Promise.all(apps.map(async ([box]) => (await box.boundingBox())!.height));
    expect(Math.max(...heights) - Math.min(...heights)).toBeLessThan(1);
  }

  // Connected reopens the command, for a reconnect; the gear opens what the app gets.
  await claude.getByRole("button", { name: msg("ai-assistants-card-connected") }).click();
  const dialog = page.getByRole("dialog", { name: msg("ai-assistants-card-connect-claude-code") });
  await expect(dialog.getByText("~/.local/bin/roleband connect claude-code --apply", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(dialog).toBeHidden();
});

test("your own model: the probe decides the action, configuration is a dialog", async ({ page }) => {
  let serverAction: unknown = null;
  let testedDraft: unknown = null;
  await page.route("/api/intelligence/local-models/server", async (route) => {
    if (route.request().method() === "POST") {
      serverAction = route.request().postDataJSON();
      await route.fulfill({
        json: {
          ...localServerStatusFixture, state: "server_unreachable", reachable: false,
          action: "stop", action_ok: true, action_detail: "oMLX stopped.", action_timed_out: false,
        } satisfies LocalServerControlResult,
      });
      return;
    }
    await route.fulfill({ json: { ...localServerStatusFixture, detail: "oMLX is running." } satisfies LocalServerStatus });
  });
  await page.route("/api/intelligence/local-models/active/select", async (route) => {
    await route.fulfill({
      json: { ...localModelStateFixture, active_profile_id: otherLocalModelProfile.id } satisfies LocalLLMState,
    });
  });
  await page.route("/api/intelligence/local-models/profile67890/test", async (route) => {
    testedDraft = route.request().postDataJSON();
    await route.fulfill({
      json: {
        ...localModelTestResultFixture,
        profile_id: otherLocalModelProfile.id,
        model: "draft-qwen-model",
        metrics: { ...localModelTestResultFixture.metrics, wall_time_ms: 120, total_tokens: 12 },
      } satisfies LocalLLMTestResult,
    });
  });
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  // Reachable server: the row offers Stop, and the state says running.
  await expect(capabilities.getByText(/running/)).toBeVisible();
  const stop = capabilities.getByRole("button", { name: "Stop" });
  await expect(stop).toBeVisible();

  await stop.click();
  await expect.poll(() => serverAction).toEqual({ action: "stop" });
  await expect(capabilities.getByText(/server stopped/)).toBeVisible();
  await expect(capabilities.getByRole("button", { name: "Start" })).toBeVisible();

  // Configuration is one step in, with the saved connections and the fields.
  await capabilities.getByRole("button", { name: "Configure your own model" }).click();
  const dialog = page.getByRole("dialog", { name: "Configure your own model" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Use Local Ornith")).toBeChecked();
  await expect(dialog.getByLabel("Use Local Qwen")).not.toBeChecked();
  await expect(dialog.getByLabel("Server address")).toHaveValue("http://127.0.0.1:8000/v1");
  await expect(dialog.getByText(msg("ai-local-model-dialog-generation-and-reasoning-parameters"))).toBeVisible();

  // A saved connection's row holds its NAME, which the form's uppercase mono
  // field-label style would also claim, rendering "LOCAL ORNITH".
  const savedRow = dialog.locator(".intel-profile-list label").first();
  await expect(savedRow).toContainText("Local Ornith");
  expect(await savedRow.evaluate((el) => getComputedStyle(el).textTransform)).toBe("none");

  await dialog.getByRole("button", { name: "Test connection" }).click();
  await expect(dialog.getByText("Connection succeeded")).toBeVisible();

  // Selecting a saved connection replaces the form draft; testing then sends
  // the values on screen, not the persisted profile.
  await dialog.getByLabel("Use Local Qwen").click();
  await expect(dialog.getByLabel("Name")).toHaveValue("Local Qwen");
  await expect(dialog.getByLabel("Model ID")).toHaveValue("Qwen3-30B-A3B-4bit");
  await dialog.getByLabel("Model ID").fill("draft-qwen-model");
  await dialog.getByRole("button", { name: "Test connection" }).click();
  await expect.poll(() => testedDraft).toMatchObject({
    profile: { name: "Local Qwen", model: "draft-qwen-model" },
  });
});

test("your own model: every field owns its column, and the popup is a field like the rest", async ({
  page,
}) => {
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });
  await capabilities.getByRole("button", { name: "Configure your own model" }).click();
  const dialog = page.getByRole("dialog", { name: "Configure your own model" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Server address")).toHaveValue(/^http/);
  // The parameters live in the same grid, so they are measured too — closed,
  // every rect is zero and each assertion below would pass vacuously.
  await dialog.getByText(msg("ai-local-model-dialog-generation-and-reasoning-parameters")).click();
  await expect(dialog.getByLabel("Max tokens")).toBeVisible();

  // Geometry, read through the label-for-control relationship the form already
  // declares. `.ledger-form > div` is what stacks a label OVER its control, and
  // a child combinator stops at the field grid: cells it misses fall back to
  // `display: block`, so every label sits BESIDE its control and every control
  // keeps the UA's intrinsic width whatever column it is placed in, truncating
  // a value like "Server address".
  const fields = await dialog.evaluate((root) =>
    [...root.querySelectorAll<HTMLLabelElement>(".intel-dialog-grid label[for]")].map((label) => {
      const control = root.querySelector<HTMLElement>(`#${CSS.escape(label.htmlFor)}`)!;
      // The cell is the grid item, which is the select wrapper's parent too.
      const cell = control.closest<HTMLElement>(".intel-dialog-grid > *")!;
      const l = label.getBoundingClientRect();
      const c = control.getBoundingClientRect();
      const box = cell.getBoundingClientRect();
      return {
        name: label.textContent,
        stacked: l.bottom <= c.top + 1,
        fillsColumn: c.width > box.width - 2,
        height: Math.round(c.height),
        top: Math.round(c.top),
      };
    }),
  );

  expect(fields.map((f) => f.name)).toEqual([
    "Name", "Server type", "Server address", "Model ID", "API key",
    "Max tokens", "Temperature", "Top p", "Timeout (s)", "Thinking budget",
  ]);
  for (const field of fields) {
    expect(field.stacked, `${field.name}: label sits above its control`).toBe(true);
    expect(field.fillsColumn, `${field.name}: control fills its column`).toBe(true);
  }

  // A select is a text control here, so it is one of the fields in every
  // respect. Left out of the form's control rule it renders at the platform's
  // own short height in a row with 34px inputs.
  const byName = new Map(fields.map((f) => [f.name, f]));
  expect(byName.get("Server type")!.height).toBe(byName.get("Name")!.height);
  expect(Math.abs(byName.get("Server type")!.top - byName.get("Name")!.top))
    .toBeLessThanOrEqual(1);

  // The switch's own text is not a field label. `.ledger-form label` is the
  // uppercase mono column heading, and if it matched this label too the one
  // control that carries its text to the RIGHT would announce "ENABLE MODEL
  // THINKING": a column heading for a control that has no column.
  const switchRow = dialog.locator(".intel-dialog-check");
  await expect(switchRow).toHaveText(msg("ai-local-model-dialog-enable-model-thinking"));
  expect(
    await switchRow.evaluate((el) => getComputedStyle(el).textTransform),
  ).toBe("none");

  // Delete is the only irreversible button here. It leaves the confirm cluster,
  // and a single click only arms it.
  const actions = dialog.locator(".ledger-form-actions");
  const del = actions.getByRole("button", { name: "Delete" });
  const save = actions.getByRole("button", { name: "Save" });
  const delBox = (await del.boundingBox())!;
  const saveBox = (await save.boundingBox())!;
  const rowBox = (await actions.boundingBox())!;
  expect(delBox.x).toBeLessThan(saveBox.x);
  expect(saveBox.x - (delBox.x + delBox.width), "delete is not in the confirm cluster")
    .toBeGreaterThan(rowBox.width / 3);

  await del.click();
  await expect(actions.getByRole("button").filter({ hasText: msg("ai-cloud-dialog-delete-2", { choice: "yes" }) })).toBeVisible();
});

test("a computer without oMLX gets no Start button it could not honour", async ({ page }) => {
  await page.route("/api/intelligence/local-models/server", (route) => route.fulfill({
    json: {
      ...localServerStatusFixture, installed: false, binary: null, managed: false,
      state: "server_unreachable", reachable: false, detail: "oMLX is not installed on this computer.",
    } satisfies LocalServerStatus,
  }));
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  await expect(capabilities.getByText(/not installed/)).toBeVisible();
  await expect(capabilities.getByRole("button", { name: /^(Start|Stop)$/ })).toHaveCount(0);
});

test("every switched-off capability looks alike, and turning your own model on opens its setup", async ({ page }) => {
  // Nothing saved and nothing on: the state a fresh install opens to.
  await mockGet(page, "/api/intelligence", (route) => route.fulfill({ json: { ...intelligence, enabled: false } }));
  await mockGet(page, "/api/intelligence/local-models", (route) => route.fulfill({
    json: { enabled: true, active_profile_id: null, profiles: [] } satisfies LocalLLMState,
  }));
  await mockGet(page, "/api/intelligence/local-models/server", (route) => route.fulfill({
    json: {
      ...localServerStatusFixture, installed: false, binary: null, managed: false, profile_id: null,
      provider: null, model: null, base_url: null, state: "not_configured", reachable: false,
      detail: "No local model connection is saved.",
    } satisfies LocalServerStatus,
  }));
  let enabledWrites = 0;
  await mockApi(page, "PUT", "/api/intelligence/local-models/enabled", (route) => {
    enabledWrites += 1;
    return route.fulfill({ json: { enabled: true, active_profile_id: null, profiles: [] } satisfies LocalLLMState });
  });
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  const own = capabilities.getByLabel("Use your own model");
  const apple = capabilities.getByLabel(msg("ai-capabilities-card-enable-apple-intelligence"));
  const online = capabilities.getByLabel(msg("ai-capabilities-card-send-postings-to-online-services"));
  for (const control of [own, apple, online]) {
    await expect(control).not.toBeChecked();
    await expect(control).toBeEnabled();
  }
  const look = (el: Element) => {
    const style = getComputedStyle(el);
    return `${style.opacity} ${style.backgroundColor} ${style.cursor}`;
  };
  const ownLook = await own.evaluate(look);
  expect(await apple.evaluate(look)).toBe(ownLook);
  expect(await online.evaluate(look)).toBe(ownLook);

  // The switch is the way in, as the gear is. With no connection there is
  // nothing to turn on yet, so it stays off behind the dialog.
  await own.click();
  const dialog = page.getByRole("dialog", { name: "Configure your own model" });
  await expect(dialog).toBeVisible();
  await expect(own).not.toBeChecked();
  expect(enabledWrites).toBe(0);
});

test("the standing permission is confirmed before connecting an online service", async ({ page }) => {
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  // No service yet, but the gate is a standing permission — answerable now,
  // like the assistant card's connect gate, so every row keeps the same shape AND the
  // switch actually works.
  await expect(capabilities.getByText(msg("ai-capabilities-card-online-model-services"))).toBeVisible();
  await expect(capabilities.getByText(msg("ai-capabilities-card-none-connected"), { exact: false })).toBeVisible();
  const futureGate = capabilities.getByLabel(msg("ai-capabilities-card-send-postings-to-online-services"));
  await expect(futureGate).toBeEnabled();
  await expect(futureGate).not.toBeChecked();

  let egressWrite: unknown = null;
  await page.route("/api/intelligence/egress", async (route) => {
    egressWrite = route.request().postDataJSON();
    await route.fulfill({
      json: { ...intelligence, routing: { egress_enabled: true, tiers: [] } },
    });
  });
  await futureGate.click();
  const consent = page.getByRole("dialog", { name: msg("ai-egress-title") });
  await expect(consent.getByText(msg("ai-egress-empty"))).toBeVisible();
  expect(egressWrite).toBeNull();
  await consent.getByRole("button", { name: msg("ai-egress-allow") }).click();
  await expect.poll(() => egressWrite).toEqual({ enabled: true });

  // Adding is a dialog that names the boundary.
  await capabilities.getByRole("button", { name: "Add" }).click();
  const dialog = page.getByRole("dialog", { name: msg("ai-cloud-dialog-add-an-online-model-service", { choice: "no", name: "" }) });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Server address (HTTPS)")).toHaveValue("https://api.openai.com/v1");
  await expect(dialog.getByText(msg("ai-cloud-dialog-a-direct-api-connection-billed"))).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("a saved online service brings the egress switch and its own row", async ({ page }) => {
  await page.route("/api/intelligence/cloud-models", (route) => route.fulfill({
    json: {
      profiles: [{ ...cloudModelProfileFixture, id: "cloud-openai", name: "OpenAI production", enabled: true }],
    } satisfies CloudLLMState,
  }));
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  await expect(capabilities.getByLabel(msg("ai-capabilities-card-send-postings-to-online-services"))).not.toBeChecked();
  // The gate exists but is off, and the row says what that means: nothing leaves.
  await expect(capabilities.getByText(msg("ai-capabilities-card-off-nothing-is-sent", { choice: "no" }))).toBeVisible();
  await expect(capabilities.getByLabel("Use OpenAI production")).toBeChecked();

  // The service's own switch is on, the permission above it is not, and the
  // action that would reach the vendor is unavailable — with the switch that
  // holds it named, because that switch is on a different row.
  const test = capabilities.getByRole("button", { name: "Test OpenAI production" });
  await expect(test).toBeDisabled();
  await expect(test).toHaveAttribute("title", msg("ai-capabilities-card-allow-sending-postings-to-online", { choice: "no", name: "" }));
  await expect(capabilities.getByText(msg("ai-capabilities-card-blocked-online-services-are-switched", { choice: "v3" }))).toBeVisible();

  // Setup is not use: the gear is the only way to correct the connection, so
  // it stays live whatever the switches say.
  await expect(
    capabilities.getByRole("button", { name: "Configure OpenAI production" }),
  ).toBeEnabled();
});

/* What a capability row is made of, as a person sees it: the switch, the mark,
   the name and its line, each button, and the badge saying where it runs. */
const CAPABILITY_PARTS = ".ui-switch-track, .intel-cap-mark, .intel-cap-name, .intel-cap-sub, button, .intel-origin";

// Every kind of row at once: your own model (Stop and the gear), Apple
// Intelligence (Test), the permission row (Add) and a saved service (Test and
// the gear). The pseudo locale lengthens every label, as a translation does.
for (const longest of [false, true]) {
  test(`every capability row keeps its controls apart and in line${longest ? ", in the longest words" : ""}`, async ({
    page,
    isMobile,
  }) => {
    if (longest) await bootPseudo(page);
    await mockGet(page, "/api/intelligence/cloud-models", (route) => route.fulfill({
      json: { profiles: [{ ...cloudModelProfileFixture, id: "cloud-openai", name: "OpenAI production", enabled: true }] } satisfies CloudLLMState,
    }));
    await page.goto("/settings/intelligence");
    const rows = page.locator(".intel-cap");
    await expect(rows).toHaveCount(4);
    await expect(rows.locator(".ui-btn-icon")).toHaveCount(2);

    for (let i = 0; i < 4; i++) {
      const row = rows.nth(i);
      const parts = await laidOut(row, CAPABILITY_PARTS);
      expect(overlapping(parts), `row ${i + 1}: parts on top of each other`).toEqual([]);
      const box = (await row.boundingBox())!;
      for (const part of parts) {
        expect(part.left, `row ${i + 1}: ${part.what} starts inside the row`).toBeGreaterThanOrEqual(box.x - 0.5);
        expect(part.right, `row ${i + 1}: ${part.what} ends inside the row`).toBeLessThanOrEqual(box.x + box.width + 0.5);
      }
    }

    // On a desktop the rows read as one table: each kind of control keeps one
    // place, whichever controls a row has.
    if (isMobile) return;
    const card = page.locator(".intel-card").filter({ has: rows.first() });
    const edges = async (selector: string, edge: "left" | "right" | "centre") =>
      (await laidOut(card, selector)).map((b) =>
        Math.round(edge === "left" ? b.left : edge === "right" ? b.right : (b.left + b.right) / 2),
      );
    const one = (xs: number[], what: string) => expect(new Set(xs).size, `${what}: ${xs.join(", ")}`).toBe(1);
    one(await edges(".intel-cap .ui-btn-strong", "right"), "text buttons end on one line");
    one(await edges(".intel-cap .ui-btn-icon", "centre"), "gears stand in one column");
    one(await edges(".intel-cap .intel-origin", "right"), "badges end on one line");
    one(await edges(".intel-cap .intel-cap-name", "left"), "names start on one line");
  });
}

test("an information tip near a dialog's edge is shown whole, and goes when the pointer leaves", async ({ page }) => {
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({
    json: { ...agentAccessFixture, enabled: true, allow_writes: true },
  }));
  await page.goto("/settings/intelligence");
  await page.getByRole("button", { name: msg("ai-access-dialog-title") }).click();
  const customize = page.getByRole("dialog", { name: msg("ai-access-dialog-title") });
  await expect(customize).toBeVisible();

  const trigger = customize.getByRole("columnheader", { name: msg("ai-access-dialog-local-only") }).getByRole("button");
  const tip = page.getByRole("tooltip").filter({ hasText: msg("ai-access-dialog-local-only-tip") });

  await trigger.hover();
  await expectFullyVisible(tip, "the Local only tip on hover");
  // It still belongs to its mark: just below or above it, across its column.
  const mark = (await trigger.boundingBox())!;
  const shown = (await tip.boundingBox())!;
  expect(shown.x).toBeLessThanOrEqual(mark.x + mark.width);
  expect(shown.x + shown.width).toBeGreaterThanOrEqual(mark.x);
  expect(Math.min(Math.abs(shown.y - (mark.y + mark.height)), Math.abs(mark.y - (shown.y + shown.height)))).toBeLessThan(12);

  await customize.getByRole("heading", { name: msg("ai-access-dialog-title") }).hover();
  await expect(tip).toBeHidden();

  // The keyboard gets the same tip, as whole.
  await trigger.focus();
  await expectFullyVisible(tip, "the Local only tip on focus");
  await customize.getByRole("button", { name: "Done" }).focus();
  await expect(tip).toBeHidden();
});

/* The browser centres this window: half the free space beside it, which is a
   half pixel on a browser window of odd width, and half the free space above
   it, a fraction whenever the window's own height has one. The page behind
   stands on whole pixels, and a window off them has its lines and letters
   spread over two on a screen that does not draw a pixel as a whole number
   of its dots. */
test("a centred window stands on whole pixels, whatever the size of the browser window", async ({ page, isMobile }) => {
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({
    json: { ...agentAccessFixture, enabled: true, allow_writes: true },
  }));
  const sizes = isMobile ? [page.viewportSize()!] : [
    { width: 1601, height: 1001 },
    { width: 1498, height: 977 },
    { width: 2561, height: 1329 },
  ];
  await page.setViewportSize(sizes[0]);
  await page.goto("/settings/intelligence");
  await page.getByRole("button", { name: msg("ai-access-dialog-title") }).click();
  const customize = page.getByRole("dialog", { name: msg("ai-access-dialog-title") });
  await expect(customize).toBeVisible();

  let shifted = false;
  for (const size of sizes) {
    await page.setViewportSize(size);
    await expect.poll(async () => {
      const at = await offWholePixels(customize);
      return Math.max(at.x, at.y);
    }, { message: `at ${size.width} by ${size.height}` }).toBeLessThan(WHOLE);
    shifted ||= (await offWholePixels(customize)).shifted;
  }
  // The control: at one of these sizes the browser's own place was between pixels.
  if (!isMobile) expect(shifted, "a size that needed the shift").toBe(true);

  // Content that grows moves a centred window's top, which is measured anew,
  // but never its left edge: on an odd width that edge is half a pixel from
  // either neighbour, and a new measure must not pick the other one.
  const edges = await edgesWhileGrowing(customize);
  const [left] = edges[0].split(", ");
  expect(edges.map((edge) => edge.split(", ")[0]), "the left edge holds").toEqual([left, left, left, left]);
  for (const edge of edges) for (const at of edge.split(", ")) expect(Math.abs(+at - Math.round(+at)), `whole at ${edge}`).toBeLessThan(WHOLE);
});

test("the clipping check sees a box that cuts a child off, and what escapes it", async ({ page }) => {
  await page.setContent(`
    <div style="position:relative;width:200px;height:100px;overflow:auto;backdrop-filter:blur(1px)">
      <span id="cut" style="position:absolute;left:150px;top:10px;width:100px;height:20px">cut</span>
      <span id="top-layer" popover="manual" style="position:fixed;inset:auto;margin:0;left:150px;top:10px;width:100px;height:20px">top</span>
    </div>
    <div style="position:relative;width:200px;height:100px">
      <div style="overflow:hidden;width:200px;height:100px">
        <span id="placed-outside" style="position:absolute;left:150px;width:100px">out</span>
      </div>
    </div>`);
  await page.locator("#top-layer").evaluate((el) => (el as HTMLElement).showPopover());
  expect(await hiddenEdges(page.locator("#cut"))).toEqual({ left: 0, right: 50, top: 0, bottom: 0 });
  expect(await hiddenEdges(page.locator("#top-layer"))).toEqual({ left: 0, right: 0, top: 0, bottom: 0 });
  expect(await hiddenEdges(page.locator("#placed-outside"))).toEqual({ left: 0, right: 0, top: 0, bottom: 0 });
});

test("the clipping check measures a scaled box as painted, and a body that clips", async ({ page }) => {
  // 200px scaled to half from its left edge paints 100px wide; a 200px child
  // starting 50px in paints 100px from 25px in, so 25 painted pixels fall outside.
  await page.setContent(`
    <div style="position:relative;width:200px;height:100px;overflow:hidden;transform:scale(0.5);transform-origin:0 0">
      <span id="scaled" style="position:absolute;left:50px;top:0;width:150px;height:20px">scaled</span>
    </div>
    <div style="position:relative;width:200px;height:100px;overflow:hidden">
      <span id="unscaled" style="position:absolute;left:50px;top:0;width:200px;height:20px">unscaled</span>
    </div>`);
  expect(await hiddenEdges(page.locator("#scaled"))).toEqual({ left: 0, right: 0, top: 0, bottom: 0 });
  await page.locator("#scaled").evaluate((el) => ((el as HTMLElement).style.width = "200px"));
  expect(await hiddenEdges(page.locator("#scaled"))).toEqual({ left: 0, right: 25, top: 0, bottom: 0 });
  expect(await hiddenEdges(page.locator("#unscaled"))).toEqual({ left: 0, right: 50, top: 0, bottom: 0 });

  // `scale: 1` changes nothing on screen but holds a fixed child, as `transform`
  // does; with `scale: none` the same child is placed against the window.
  await page.setContent(`
    <div id="holder" style="width:100px;height:40px;overflow:hidden;scale:1">
      <span id="fixed" style="position:fixed;left:80px;top:0;width:40px;height:20px">fixed</span>
    </div>`);
  expect(await hiddenEdges(page.locator("#fixed"))).toEqual({ left: 0, right: 20, top: 0, bottom: 0 });
  await page.locator("#holder").evaluate((el) => ((el as HTMLElement).style.scale = "none"));
  expect(await hiddenEdges(page.locator("#fixed"))).toEqual({ left: 0, right: 0, top: 0, bottom: 0 });

  // With the root's overflow hidden, the body's own does not reach the viewport.
  // Without a doctype the page is in quirks mode, where the body reports the
  // window's client width.
  await page.setContent(`<!doctype html>
    <style>html{overflow:hidden}body{margin:0;width:200px;overflow:hidden}</style>
    <div id="wide" style="width:300px;height:20px">wide</div>`);
  expect(await hiddenEdges(page.locator("#wide"))).toEqual({ left: 0, right: 100, top: 0, bottom: 0 });
  await page.addStyleTag({ content: "html{overflow:visible}" });
  expect(await hiddenEdges(page.locator("#wide")), "the body's overflow is the viewport's").toEqual({
    left: 0, right: 0, top: 0, bottom: 0,
  });
});

test("Intelligence types by rank: same-rank text never differs in colour or weight", async ({
  page,
}) => {
  // Colour and weight carry RANK on this screen. Where they also carried a
  // category ("not connected yet", "never shared") or an element choice
  // (`<b>` vs `<span>`), two things of one rank rendered as two ranks.
  const typeOf = (selector: string) =>
    page.evaluate(
      (sel) =>
        [...document.querySelectorAll<HTMLElement>(sel)].map((el) => {
          const cs = getComputedStyle(el);
          return { text: (el.textContent || "").trim(), key: `${cs.color}/${cs.fontWeight}` };
        }),
      selector,
    );
  const distinct = (rows: { key: string }[]) => [...new Set(rows.map((r) => r.key))];

  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });
  await expect(capabilities.getByText(msg("ai-capabilities-card-online-model-services"))).toBeVisible();

  // Three capability rows, three names. The cloud row has no service yet, but
  // its switch, its Add button and its badge are all live, so demoting its
  // name would say "inactive" about the most interactive row on the card.
  const names = await typeOf(".intel-cap-name");
  expect(names.map((n) => n.text)).toContain(msg("ai-capabilities-card-online-model-services"));
  expect(distinct(names)).toHaveLength(1);

  // The gate's two sentences are one rank, whichever state the gate is in.
  const gate = page.getByLabel("Allow assistant apps to connect");
  await expect(gate).not.toBeChecked();
  const notes = await typeOf(".intel-access-gate-note");
  expect(notes).toHaveLength(2);
  expect(distinct(notes)).toHaveLength(1);
});

test("Apple Intelligence is an experiment: labelled, local, testable only when on", async ({ page }) => {
  await page.goto("/settings/intelligence");
  const capabilities = page.getByRole("region", { name: "Extended capabilities" });

  await expect(capabilities.getByText("Apple Intelligence")).toBeVisible();
  await expect(capabilities.getByText(/· experimental$/)).toBeVisible();

  // Off in the fixture: the switch is off and Test cannot run.
  const toggle = capabilities.getByLabel(msg("ai-capabilities-card-enable-apple-intelligence"));
  await expect(toggle).not.toBeChecked();
  const test = capabilities.getByRole("button", { name: "Test Apple Intelligence" });
  await expect(test).toBeDisabled();
  await expect(test).toHaveAttribute("title", "Turn Apple Intelligence on to test it");
});

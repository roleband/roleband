import { expect, mockGet, test, viewChoices } from "./fixtures";
import { msg } from "../../src/test/msg";
import {
  duplicateProposalFixture,
  duplicateVerdictFixture,
  jobDetailFixture,
  jobDetailRowFixture,
  relationshipAssessmentFixture,
  statsFixture,
} from "../../src/test/fixtures";
import { installReviewRoutes } from "./reviewHarness";

test.beforeEach(async ({ page }) => {
  await installReviewRoutes(page);
});

/* The number the reviewer reads is the BACKLOG, not the page.
 *
 * The queue asks each endpoint for one page of rows. Counting what came back
 * states the page as the backlog, and it never moves: a verdict drops it by
 * one only for the reload to fetch another full page and put it back. This
 * fixture is a small page in front of a large set, the only arrangement that
 * can tell the two numbers apart. The side bar carries no count for it: the
 * backlog is there most days, and a count lit every day says nothing. */
test("the queue states the backlog behind its page, and the side bar states no count", async ({
  page,
}) => {
  const pending = (id: number, jobId: number, priorId: number) => ({
    link: duplicateProposalFixture({ id, job_id: jobId, prior_job_id: priorId, relation: "duplicate", score: 0.94, gap_days: 0 }),
    prior: jobDetailRowFixture({ id: priorId, req_id: `REQ-${priorId}`, title: "Staff Software Engineer" }),
    job: jobDetailRowFixture({ id: jobId, req_id: `REQ-${jobId}`, title: "Staff Software Engineer" }),
    diff: {},
  });
  const reviewed = { total: 0, limit: 20, offset: 0, items: [] };
  const isHistory = (url: string) => new URL(url).searchParams.get("status") === "reviewed";

  await viewChoices(page, { "sidebar.duplicates": true });
  await page.route("/api/stats", (route) =>
    route.fulfill({ json: { ...statsFixture, review_pending: 476 } }));
  await page.route("/api/lineage/review?**", (route) =>
    route.fulfill({
      json: isHistory(route.request().url())
        ? reviewed
        : { total: 275, limit: 50, offset: 0, items: [pending(7, 102, 101), pending(8, 104, 103)] },
    }));
  await page.route("/api/twins/review?**", (route) =>
    route.fulfill({
      json: isHistory(route.request().url())
        ? reviewed
        : { total: 201, limit: 50, offset: 0, items: [] },
    }));

  await page.goto("/review");

  await expect(page.getByText("476 pairs to decide")).toBeVisible();
  // The two rows it actually holds must not be mistaken for the whole set.
  await expect(page.getByText(/^2 pairs to decide/)).toHaveCount(0);
  // The tab badge is the same count, not a second opinion.
  await expect(page.getByRole("tab", { name: /^Queue/ })).toContainText("476");
  const rail = page.getByRole("link", { name: msg("shell-nav-duplicates"), exact: true });
  await expect(rail).toHaveAttribute("aria-current", "page");
  await expect(rail.locator(".rail-badge")).toHaveCount(0);
});

test("local duplicate advice stays separate from the human verdict", async ({ page }) => {
  let verdictWritten = false;
  await page.route("/api/lineage/links/7/analyze", (route) => route.fulfill({
    json: relationshipAssessmentFixture({
      assessment: {
        recommendation: "confirmed",
        confidence: 0.95,
        summary: "The two records describe the same opening: their responsibilities, seniority, location, and compensation all align, while the different requisition identifiers appear to reflect the same role being relisted.",
        matching_evidence: ["Identical responsibilities"],
        differences: ["Different requisition identifiers"],
      },
    }),
  }));
  await page.route("/api/lineage/links/7/review", async (route) => {
    verdictWritten = true;
    await route.fulfill({ json: duplicateVerdictFixture() });
  });

  await page.goto("/review");
  const console = page.getByRole("region", { name: "Make a decision" });
  const defaultConsoleBox = await console.boundingBox();
  const actions = console.getByRole("button");
  await expect(actions.first()).toHaveAccessibleName(/Different roles/);
  await expect(actions.last()).toHaveAccessibleName("Ask AI");
  await expect(console).not.toContainText("System normalization");
  await expect(page.getByLabel("Similarity 94%")).toBeVisible();
  await page.getByRole("button", { name: "About similarity" }).click();
  await expect(page.getByRole("tooltip")).toContainText("Proposed as the same role");
  await expect(page.getByRole("tooltip")).not.toContainText("candidate");
  // Why the pair was proposed, in the reader's words: never the method's name.
  await expect(page.getByRole("tooltip")).toContainText("Descriptions 90% alike");
  await expect(page.getByRole("tooltip")).not.toContainText(/method|embedding/i);
  await page.getByRole("button", { name: "Ask AI" }).click();

  const assessment = page.getByRole("region", { name: "AI opinion" });
  await expect(assessment).toContainText("Likely the same role");
  await expect(assessment).toContainText("different requisition identifiers");
  await expect(assessment).toContainText("95%");
  const confirm = page.getByRole("button", { name: /Same role/ });
  await expect(confirm).toBeEnabled();
  const adviceBox = await assessment.boundingBox();
  const confirmBox = await confirm.boundingBox();
  expect(confirmBox?.y).toBeGreaterThan(adviceBox?.y ?? 0);
  expect(await console.evaluate((element) => getComputedStyle(element).position)).toBe("fixed");
  expect(await console.getAttribute("class")).toContain("has-ai-response");
  expect(adviceBox?.height).toBeGreaterThan(40);
  expect(await assessment.locator("p").evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect((await console.boundingBox())?.height).toBeGreaterThan(defaultConsoleBox?.height ?? 0);
  expect(verdictWritten).toBe(false);
  await page.getByRole("tab", { name: /Decided/ }).click();
  await expect(page.getByRole("region", { name: "Decided" })).toContainText("Different");
  await expect(page.getByRole("region", { name: "Decided" })).toContainText("97%");
  await expect(page.getByRole("region", { name: "Decided" })).not.toContainText("0.972");
});

test("description comparison reveals and filters detected passage differences", async ({ page }) => {
  await page.goto("/review");

  const ledger = page.getByRole("region", { name: "Side by side" });
  await expect(ledger.getByRole("row", { name: /Title\s+Same\s+Staff Software Engineer/ })).toBeVisible();
  await expect(ledger.locator("tr.row-title td[colspan='2']")).toHaveCount(1);
  await expect(ledger.locator("tr.row-requisition")).toHaveCount(0);
  await expect(ledger.getByRole("button", { name: "Show 12 identical fields" })).toBeVisible();
  await expect(ledger.getByRole("row", { name: /Level\s*Same\s*Staff/ })).toHaveCount(0);
  await ledger.getByRole("button", { name: "Show 12 identical fields" }).click();
  await expect(ledger.getByRole("row", { name: /Level\s*Same\s*Staff/ })).toBeVisible();
  await expect(ledger.getByRole("link", { name: "Careers page, earlier posting" })).toHaveAttribute("href", "https://example.test/jobs/101");
  await expect(ledger.getByRole("link", { name: "Careers page, newer posting" })).toHaveAttribute("target", "_blank");
  await expect(ledger.getByRole("link", { name: "Role details, earlier posting" })).toHaveAttribute("href", "/company/openai/job/101");
  await expect(ledger.getByRole("link", { name: "Role details, newer posting" })).not.toHaveAttribute("target", /./);

  const toolbarBox = await page.locator(".review-toolbar").boundingBox();
  const consoleBox = await page.getByRole("region", { name: "Make a decision" }).boundingBox();
  expect(toolbarBox?.height).toBeLessThanOrEqual(60);
  expect(consoleBox?.height).toBeLessThanOrEqual(80);

  const comparison = page.getByRole("region", { name: "Description comparison", exact: true });
  await expect(comparison).toContainText("Five years of platform experience");
  await expect(comparison).toContainText("Experience with platform systems");
  await expect(comparison.getByText("Changed passage")).toHaveCount(2);

  await page.getByRole("button", { name: "Show differences only" }).click();
  await expect(comparison).not.toContainText("Shared responsibility 1");
  await expect(page.getByRole("button", { name: "Show full descriptions" })).toHaveAttribute("aria-pressed", "true");

  const reviewMain = page.locator("main.review-main");
  await reviewMain.evaluate((element) => element.scrollTo({ top: element.scrollHeight }));
  await expect(page.getByRole("region", { name: "Make a decision" })).toBeInViewport();
  await expect(page.getByRole("button", { name: /Same role/ })).toBeInViewport();
});

/* The ledger is a table people copy whole, and the top-left head is where a
   drag to copy a table starts (docs/ui.md, "Text selection"). In Chromium a
   drag that starts on unselectable text selects nothing at all, so the heads
   stay selectable and travel with the values: the copy reads as a table when
   pasted. The drag runs from the "Field" head to the Level value, each point
   on its own text. The window is tall enough that the rows dragged over stay
   clear of the fixed console. */
test("a drag from the ledger's top-left head copies the heads with the values", async ({ page, isMobile }) => {
  test.skip(isMobile, "drag-to-select is a pointer gesture; touch selects by long-press");
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/review");
  const ledger = page.getByRole("region", { name: "Side by side" });
  await ledger.getByRole("button", { name: "Show 12 identical fields" }).click();
  const title = ledger.getByRole("row", { name: /^Title/ }).getByRole("cell");
  const level = ledger.getByRole("row", { name: /^Level/ }).getByRole("cell");
  await expect(level).toContainText("Staff");
  const selectionAfterDrag = async (from: { x: number; y: number }, to: { x: number; y: number }) => {
    await page.evaluate(() => window.getSelection()?.removeAllRanges());
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 12 });
    const text = await page.evaluate(() => window.getSelection()?.toString() ?? "");
    await page.mouse.up();
    return text.replace(/\s+/g, " ").trim();
  };

  /* A point on a value's own text: the cells are flex boxes, so a point in
     the empty space around the text does not resolve to it. */
  const onText = (cell: typeof title, edge: "start" | "end") => cell.evaluate((element, at) => {
    const text = [...element.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE).pop()!;
    const range = document.createRange();
    range.selectNodeContents(text);
    const { left, right, top, height } = range.getBoundingClientRect();
    return { x: at === "start" ? left + 2 : right - 1, y: top + height / 2 };
  }, edge);
  const field = ledger.getByRole("columnheader", { name: "Field" });
  const start = await onText(field, "start");
  const end = await onText(level, "end");
  const consoleTop = (await page.getByRole("region", { name: "Make a decision" }).boundingBox())!.y;
  expect(end.y, "the Level row is under the decision console").toBeLessThan(consoleTop);
  const copied = await selectionAfterDrag(start, end);
  // The heads are uppercased by CSS, and a copy carries that case.
  expect(copied).toMatch(/^Field Earlier posting Newer posting Title\b/i);
  expect(copied).toContain("Staff Software Engineer");
  expect(copied).toMatch(/\bLevel Same Staff$/i);
});

test("decision history is a full workspace and past choices can be expanded and changed", async ({ page }) => {
  // The Decided list is the summary form: an expanded row reads its two postings whole.
  await page.route("/api/jobs/99", (route) => route.fulfill({
    json: jobDetailFixture({ id: 99, req_id: "REQ-OLD", title: "Staff Software Engineer, Platform", url: "https://example.test/jobs/99" }),
  }));
  await page.route("/api/jobs/100", (route) => route.fulfill({
    json: jobDetailFixture({ id: 100, req_id: "REQ-NEW", title: "Staff Software Engineer, Payments", url: "https://example.test/jobs/100" }),
  }));
  let revisedTo: string | null = null;
  await page.route("/api/lineage/links/6/review", async (route) => {
    revisedTo = (await route.request().postDataJSON()).verdict;
    await route.fulfill({ json: duplicateVerdictFixture({ id: 6, status: "rejected", decision: "twin", twin_link_id: 22, lineages: 0 }) });
  });
  await page.goto("/review");
  await page.getByRole("tab", { name: /Decided/ }).click();

  const history = page.getByRole("region", { name: "Decided" });
  await expect(history).toBeInViewport();
  await expect(page.getByRole("region", { name: "Candidate position pair" })).toHaveCount(0);
  const mainBox = await page.locator("main.review-main").boundingBox();
  const historyBox = await history.boundingBox();
  expect(historyBox?.width).toBeGreaterThan((mainBox?.width ?? 0) * 0.85);

  await history.getByRole("button", { name: /REQ-OLD/ }).click();
  const editor = history.getByRole("region", { name: "Change your decision" });
  const comparison = history.getByRole("region", { name: "Side by side" });
  await expect(comparison.getByRole("link", { name: "Role details, earlier posting" })).toHaveAttribute("href", "/company/openai/job/99");
  await expect(history.locator(".review-panel")).toHaveCount(0);
  await expect(editor.getByRole("button", { name: /Different roles/ })).toBeDisabled();
  await editor.getByRole("button", { name: /Related roles/ }).click();
  await expect.poll(() => revisedTo).toBe("twin");
});

for (const width of [1440, 960]) {
  test(`a decision your assistant made keeps the row's columns, its two marks stacked in the first (${width} wide)`, async ({ page, isMobile }) => {
    test.skip(isMobile, "the summary's columns are a desktop layout");
    await page.setViewportSize({ width, height: 900 });
    await mockGet(page, "/api/lineage/review?**", (route) => new URL(route.request().url()).searchParams.get("status") !== "reviewed"
      ? route.fallback()
      : route.fulfill({ json: {
      total: 2, limit: 20, offset: 0, items: [
        {
          link: duplicateProposalFixture({ id: 6, job_id: 100, prior_job_id: 99, relation: "duplicate", method: "title+embedding", status: "rejected", score: 0.972, gap_days: 0, decision: "different", reviewed_at: "2026-07-15T15:00:00Z" }),
          prior: jobDetailRowFixture({ id: 99, req_id: "REQ-OLD", title: "Staff Software Engineer, Platform" }),
          job: jobDetailRowFixture({ id: 100, req_id: "REQ-NEW", title: "Staff Software Engineer, Payments" }),
          diff: {},
        },
        {
          link: duplicateProposalFixture({ id: 7, job_id: 200, prior_job_id: 199, relation: "duplicate", method: "title+embedding", status: "rejected", score: 0.95, gap_days: 0, decision: "different", reviewed_at: "2026-07-16T15:00:00Z", decided_by: "agent", decision_note: "Different teams." }),
          prior: jobDetailRowFixture({ id: 199, req_id: "REQ-AGENT-OLD", title: "Product Manager, Search" }),
          job: jobDetailRowFixture({ id: 200, req_id: "REQ-AGENT-NEW", title: "Product Manager, Ads" }),
          diff: {},
        },
      ],
    } }));
    await page.goto("/review?view=history");
    const history = page.getByRole("region", { name: msg("duplicates-review-history-decided-2") });
    const rows = history.locator(".review-history-summary");
    await expect(rows).toHaveCount(2);
    /** Where each part of a row's summary stands. */
    const layout = (req: string) => rows.filter({ hasText: req }).evaluate((summary) => {
      const at = (selector: string) => {
        const box = summary.querySelector(selector)!.getBoundingClientRect();
        return { left: Math.round(box.left), right: Math.round(box.right), top: Math.round(box.top), bottom: Math.round(box.bottom) };
      };
      const titles = summary.querySelectorAll(".review-history-titles");
      const left = (node: Element) => Math.round(node.getBoundingClientRect().left);
      return {
        earlier: left(titles[0]), newer: left(titles[1]),
        score: at(".review-history-score").left, chevron: at(".review-history-chevron"),
        decision: at(".review-history-decision"),
        assistant: summary.querySelector(".review-history-assistant") ? at(".review-history-assistant") : null,
      };
    });
    const byPerson = await layout("REQ-OLD");
    const byAssistant = await layout("REQ-AGENT-OLD");
    await expect(rows.filter({ hasText: "REQ-AGENT-OLD" }).getByText(msg("duplicates-review-history-by-assistant"))).toBeVisible();
    expect(byPerson.assistant, "a decision the person made carries no assistant mark").toBeNull();
    // Every cell after the marks stands in the same column on both rows.
    expect([byAssistant.earlier, byAssistant.newer, byAssistant.score, byAssistant.chevron.left], "the assistant's row keeps the columns")
      .toEqual([byPerson.earlier, byPerson.newer, byPerson.score, byPerson.chevron.left]);
    // The two marks stack in the first column, each at its own width, clear of the titles.
    const assistant = byAssistant.assistant!;
    expect(assistant.top, "the assistant mark stands under the decision").toBeGreaterThanOrEqual(byAssistant.decision.bottom);
    expect(assistant.left).toBe(byAssistant.decision.left);
    expect(assistant.right, "and ends before the earlier posting's title").toBeLessThan(byAssistant.earlier);
  });
}

// A reload must not land on the queue with the archive's filter and search
// gone. The tab, the filter and the search are the address.
test("a reload keeps the Decided tab, its filter and its search", async ({ page }) => {
  await page.goto("/review");
  const entries = await page.evaluate(() => window.history.length);
  await page.getByRole("tab", { name: /Decided/ }).click();
  const history = page.getByRole("region", { name: "Decided" });
  await history.getByRole("button", { name: "Different roles" }).click();
  await history.getByRole("searchbox", { name: "Search decisions" }).fill("REQ-OLD");
  await expect(page).toHaveURL(/\/review\?view=history&decision=different&q=REQ-OLD$/);
  // Each change replaced the entry, so Back leaves the screen instead of
  // stepping back through every keystroke.
  expect(await page.evaluate(() => window.history.length)).toBe(entries);

  await page.reload();
  const reloaded = page.getByRole("region", { name: "Decided" });
  await expect(page.getByRole("tab", { name: /Decided/ })).toHaveAttribute("aria-selected", "true");
  await expect(reloaded.getByRole("button", { name: "Different roles" })).toHaveAttribute("aria-pressed", "true");
  await expect(reloaded.getByRole("searchbox", { name: "Search decisions" })).toHaveValue("REQ-OLD");
  await expect(reloaded).toContainText("Staff Software Engineer, Platform");
});

// The names are read before the first render; otherwise every company outside
// a short built-in list prints as its slug ("palo-alto-networks").
test("a decided pair names its company as the company does", async ({ page }) => {
  await page.route("/api/companies/names", (route) =>
    route.fulfill({ json: { names: { "palo-alto-networks": "Palo Alto Networks" } } }));
  await page.route("/api/lineage/review?**", (route) => {
    const history = new URL(route.request().url()).searchParams.get("status") === "reviewed";
    return route.fulfill({ json: history ? {
      total: 1, limit: 20, offset: 0, items: [{
        link: duplicateProposalFixture({ id: 6, job_id: 100, prior_job_id: 99, status: "rejected", decision: "different", reviewed_at: "2026-07-15T15:00:00Z" }),
        prior: jobDetailRowFixture({ id: 99, req_id: "REQ-OLD", title: "Director, Cloud Security", company: "palo-alto-networks" }),
        job: jobDetailRowFixture({ id: 100, req_id: "REQ-NEW", title: "Director, Cloud Security II", company: "palo-alto-networks" }),
        diff: {},
      }],
    } : { total: 0, limit: 50, offset: 0, items: [] } });
  });
  await page.goto("/review?view=history");

  const history = page.getByRole("region", { name: "Decided" });
  await expect(history).toContainText("Palo Alto Networks ·");
  await expect(history).not.toContainText("palo-alto-networks");
});

// The names are worth a short wait, never the app: a read that never answers
// still lets the page render, with the built-in names and slugs.
test("a names read that never answers does not hold the app back", async ({ page }) => {
  await page.route("/api/companies/names", () => { /* never answered */ });
  await page.goto("/review");
  await expect(page.getByRole("tab", { name: /Decided/ })).toBeVisible();
});

test("a description reads at a measure on a wide screen, however wide its column", async ({ page, isMobile }) => {
  test.skip(isMobile, "the measure is a claim about a wide column");
  await page.setViewportSize({ width: 2000, height: 1100 });
  await page.goto("/review");
  const comparison = page.getByRole("region", { name: "Description comparison", exact: true });
  await expect(comparison).toContainText("Five years of platform experience");
  const measures = await comparison.locator(".review-description-section p").evaluateAll((ps) =>
    ps.map((p) => {
      const probe = document.createElement("span");
      probe.style.font = getComputedStyle(p).font;
      probe.style.position = "absolute";
      probe.textContent = "0".repeat(75);
      document.body.append(probe);
      const cap = probe.getBoundingClientRect().width;
      probe.remove();
      return { width: p.getBoundingClientRect().width, cap, column: p.closest(".review-description-column")!.getBoundingClientRect().width };
    }));
  // The column is wider than the measure here, so the cap is what holds the line.
  expect(Math.max(...measures.map((m) => m.column))).toBeGreaterThan(Math.max(...measures.map((m) => m.cap)));
  for (const m of measures) expect(m.width).toBeLessThanOrEqual(m.cap + 1);
});

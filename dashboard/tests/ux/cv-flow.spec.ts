/* A CV for one role, from the end of its posting to ready to send: the
   hand-off to the person's assistant, the role's move as the CV is started,
   the draft the assistant puts on the role, and the person's choice of it. The
   API is a small store of the role's stage and CVs, so every screen reads what
   the last write left, and the assistant's part is a change of that store. */

import type { ApplicationDocuments, PursuitStage } from "../../src/api";
import { agentAccessFixture, applicationCardFixture, applicationDetailFixture, jobDetailFixture, stepFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { detail, installBoardRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test, type Page } from "./fixtures";

const ID = 101;
const TITLE = "Staff Product Manager, API";
const URL_OF = "/company/openai/job/101";
const PDF = "%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n";
const SENTENCE = msg("role-job-detail-tailor-sentence", { id: ID, title: TITLE, company: "OpenAI" });
const MOVED = msg("applications-moved", { title: TITLE, stage: msg("taxonomy-stage-researching") });

/** A posting long enough that its end is several windows down. */
const section = (key: string, title: string, line: string) => ({
  key, title, content: Array(30).fill(line).join("\n"), lines: Array<"paragraph">(30).fill("paragraph"),
});
const TEXT = [
  section("summary", "About the role", "Lead API product strategy."),
  section("responsibilities", "Responsibilities", "Shape the platform with the teams that build on it."),
];

const cv = (id: number, filename: string) => ({
  id, kind: "cv" as const, filename, media_type: "application/pdf", size_bytes: PDF.length, attached_at: new Date().toISOString(),
});

interface Role {
  saved: boolean;
  stage: PursuitStage;
  documents: ApplicationDocuments;
  /** What the page asked the engine to change, in order. */
  writes: string[];
}

async function installRole(page: Page, start: Partial<Role> = {}): Promise<Role> {
  await installBoardRoutes(page);
  const role: Role = { saved: false, stage: "saved", documents: { drafts: [], for_review: [], submissions: [] }, writes: [], ...start };
  // The one CV step, as the engine words it from what the role holds.
  const step = () => {
    if (role.stage !== "researching" || (role.documents.drafts.length > 0 && role.documents.for_review.length === 0)) return [];
    const review = role.documents.for_review.length > 0;
    return [stepFixture({ id: 31, kind: review ? "review_cv" : "tailor_cv", text: review ? "Review your CV" : "Tailor your CV" })];
  };
  const pursuit = () => ({
    id: 10, job_id: ID, stage: role.stage, priority: 3, notes: null, next_action: step()[0]?.text ?? null, next_action_due: null,
    created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
  });
  await mockGet(page, `/api/jobs/${ID}`, (route) => route.fulfill({ json: jobDetailFixture({
    id: ID, title: TITLE, company: "openai", is_favorite: role.saved, pursuit: role.saved ? pursuit() : null,
    description_text: TEXT.map((one) => `${one.title}\n${one.content}`).join("\n\n"),
    description_sections: TEXT,
  }) }));
  await mockGet(page, `/api/applications/${ID}`, (route) => (role.saved
    ? route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({
        job_id: ID, pursuit_id: 10, title: TITLE, company: "openai", stage: role.stage, stage_since: new Date().toISOString(), steps: step(),
      }),
      documents: role.documents,
    }) })
    : route.fulfill({ status: 404, json: { detail: { code: "application-not-found" } } })));
  await mockGet(page, `/api/applications/${ID}/activity`, (route) => route.fulfill({ json: { items: [] } }));
  await mockApi(page, "PUT", `/api/jobs/${ID}/pursuit`, (route, request) => {
    role.stage = (request.postDataJSON() as { stage: PursuitStage }).stage;
    role.saved = true;
    role.writes.push(`stage ${role.stage}`);
    return route.fulfill({ json: { pursuit: pursuit(), move_id: 7 } });
  });
  // The one move these specs undo saved the role: undone, it is out again.
  await mockApi(page, "POST", `/api/jobs/${ID}/pursuit/moves/7/undo`, (route) => {
    role.stage = "saved";
    role.saved = false;
    role.writes.push("undo");
    return route.fulfill({ json: { pursuit: pursuit(), is_favorite: false } });
  });
  await mockApi(page, ["PUT", "DELETE"], `/api/jobs/${ID}/favorite`, (route, request) => {
    role.saved = request.method() === "PUT";
    if (!role.saved) role.stage = "saved";
    role.writes.push(role.saved ? "save" : "remove");
    return route.fulfill({ json: { job_id: ID, is_favorite: role.saved } });
  });
  await mockGet(page, `/api/jobs/${ID}/pursuit/documents/*`, (route) => route.fulfill({ contentType: "application/pdf", body: PDF }));
  await mockApi(page, ["PUT", "DELETE"], `/api/jobs/${ID}/pursuit/documents/*/choice`, (route, request) => {
    const id = Number(new URL(request.url()).pathname.split("/").at(-2));
    const { drafts, for_review } = role.documents;
    const doc = [...drafts, ...for_review].find((d) => d.id === id)!;
    const held = drafts.find((d) => d.id !== id);
    if (request.method() === "PUT" && held && held.id !== (request.postDataJSON() as { replaces: number | null }).replaces) {
      return route.fulfill({ status: 409, json: { detail: { code: "document-held" } } });
    }
    const reviewed = step().find((one) => one.kind === "review_cv");
    role.documents = request.method() === "PUT"
      ? { ...role.documents, drafts: [doc], for_review: [] }
      : { ...role.documents, drafts: [], for_review: [doc] };
    role.writes.push(request.method() === "PUT" ? `choose ${id}` : `unchoose ${id}`);
    return route.fulfill({ json: { documents: role.documents, ...(request.method() === "PUT" ? { step: reviewed ? { ...reviewed, done_at: new Date().toISOString() } : null } : {}) } });
  });
  return role;
}

/** The assistants the person connected, and what their settings let one change. */
async function assistants(page: Page, hosts: string[], settings: Record<string, unknown> = {}) {
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({ json: {
    ...agentAccessFixture, enabled: true, allow_writes: true,
    apps: agentAccessFixture.apps.map((app) => (hosts.includes(app.app) ? { ...app, connection: "connected" } : app)),
    ...settings,
  } }));
}

/** Keeps what the page copies, for any browser: the clipboard asks no permission here. */
async function keepCopies(page: Page) {
  await page.addInitScript(() => {
    const kept: string[] = [];
    (window as unknown as { copied: string[] }).copied = kept;
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: (text: string) => { kept.push(text); return Promise.resolve(); } },
    });
  });
}

const end = (page: Page) => detail(page).locator(".jd-end");
const card = (page: Page, title: string) => end(page).getByRole("listitem").nth(0).getByRole("button", { name: title, exact: true });
const handOff = (page: Page) => page.getByRole("dialog", { name: msg("role-job-detail-tailor-heading") });
const TAILOR = msg("role-job-detail-next-tailor-title");
const REVIEW = msg("role-job-detail-next-review-title");
const READY = msg("role-job-detail-next-ready-title");

test("opening the hand-off changes nothing, and taking the sentence saves the role and moves it to Researching", async ({ page }) => {
  const role = await installRole(page);
  await assistants(page, ["claude-code"]);
  await keepCopies(page);
  await page.goto(URL_OF);
  await card(page, TAILOR).click();
  await expect(handOff(page)).toContainText(msg("role-job-detail-tailor-moves", { ways: "either", stage: msg("taxonomy-stage-researching") }));
  await expect(handOff(page).getByRole("link", { name: msg("shared-hand-off-open", { app: "Claude Code" }) }))
    .toHaveAttribute("href", `claude-cli://open?q=${encodeURIComponent(SENTENCE)}`);
  expect(role.writes, "read, and nothing is written").toEqual([]);

  const copy = handOff(page).getByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) });
  await copy.click();
  await expect(copy).toContainText(msg("shared-copied"));
  expect(await page.evaluate(() => (window as unknown as { copied: string[] }).copied)).toEqual([SENTENCE]);
  await expect(page.getByRole("status").filter({ hasText: MOVED })).toBeVisible();
  expect(role.writes).toEqual(["stage researching"]);
  await expect(detail(page).getByRole("button", { name: msg("applications-stage-star", { stage: msg("taxonomy-stage-researching") }), exact: true }))
    .toBeVisible();

  // Taken a second time, the CV is started already.
  await copy.click();
  expect(role.writes).toEqual(["stage researching"]);
});

/* The role's tabs arrive over the text as the CV is started from the far end of
   it. Text built anew leaves the page short for a moment, which loses the place
   in Safari; text left as it was still has to stick under the tabs, not the bar. */
test("starting the CV keeps the person's place in the posting, and its headings then stick under the tabs", async ({ page }) => {
  await installRole(page);
  await assistants(page, ["claude-code"]);
  await keepCopies(page);
  // The posting read again after the move is slow: the headings cannot wait for it.
  let started = false;
  await mockGet(page, `/api/jobs/${ID}`, (route) => (started ? undefined : route.fallback()));
  await page.goto(URL_OF);
  await card(page, TAILOR).click();
  const scroll = page.locator(".cover-scroll");
  const place = async () => (await end(page).boundingBox())!.y;
  const before = await place();
  expect(await scroll.evaluate((el) => el.scrollTop), "far down the posting").toBeGreaterThan(1000);

  started = true;
  await handOff(page).getByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) }).click();
  const tabs = detail(page).locator(".jd-tabs");
  await expect(tabs).toBeAttached();
  await expect(page.getByRole("status").filter({ hasText: MOVED })).toBeVisible();
  const room = (await tabs.boundingBox())!.height;
  expect(Math.abs((await place()) - before), "moved by the tabs' own row at most").toBeLessThanOrEqual(room);

  const heading = detail(page).locator(".jd-section h2").first();
  await scroll.evaluate((el) => { el.scrollTop = 0; });
  await expect(heading, "in its place").not.toHaveAttribute("data-stuck", "");
  await scroll.evaluate((el) => {
    const section = el.querySelector(".jd-section")!.getBoundingClientRect();
    el.scrollTop += section.top + section.height / 2 - el.getBoundingClientRect().top;
  });
  await expect(heading).toHaveAttribute("data-stuck", "");
  const under = (await tabs.boundingBox())!;
  expect((await heading.boundingBox())!.y, "at the tabs' foot").toBeCloseTo(under.y + under.height, 0);
});

test("Undo of the start puts a role nobody had saved back out of the pipeline", async ({ page }) => {
  const role = await installRole(page);
  await assistants(page, ["codex"]);
  await keepCopies(page);
  await page.goto(URL_OF);
  await card(page, TAILOR).click();
  await handOff(page).getByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) }).click();
  await expect(page.getByRole("status").filter({ hasText: MOVED })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: msg("applications-move-undo") }).click();
  await expect(detail(page).getByRole("button", { name: msg("jobs-save"), exact: true })).toBeVisible();
  expect(role.writes).toEqual(["stage researching", "undo"]);
});

test("a role further on keeps its stage, and the hand-off says nothing of a move", async ({ page }) => {
  const role = await installRole(page, { saved: true, stage: "networking" });
  await assistants(page, ["claude-code", "codex"]);
  await keepCopies(page);
  await page.goto(URL_OF);
  await expect(detail(page).getByRole("tab", { name: msg("role-job-detail-tab-workspace") })).toBeVisible();
  await card(page, TAILOR).click();
  await expect(handOff(page).getByRole("link")).toHaveCount(2);
  await expect(handOff(page)).not.toContainText(msg("taxonomy-stage-researching"));
  await handOff(page).getByRole("button", { name: msg("shared-copy-text", { text: SENTENCE }) }).click();
  expect(role.writes).toEqual([]);
});

test("where the settings let no assistant make changes, the hand-off promises no draft on the role", async ({ page }) => {
  await installRole(page);
  await assistants(page, ["claude-code"], { allow_writes: false });
  await page.goto(URL_OF);
  await card(page, TAILOR).click();
  await expect(handOff(page)).toContainText(msg("role-job-detail-tailor-back", { adds: "no" }));
  await expect(handOff(page)).not.toContainText(msg("role-job-detail-tailor-back", { adds: "yes" }));
});

test("a drafted CV is reviewed from the posting, chosen there, and leaves Apply as the step to take", async ({ page }) => {
  const role = await installRole(page, {
    saved: true, stage: "researching", documents: { drafts: [], for_review: [cv(6, "Robin CV, OpenAI.pdf")], submissions: [] },
  });
  await page.goto(URL_OF);
  const steps = end(page).getByRole("listitem");
  await expect(card(page, REVIEW)).toBeVisible();
  await expect(steps.nth(0)).toHaveAttribute("data-next", "");
  await card(page, REVIEW).click();
  const reader = page.getByRole("dialog", { name: "Robin CV, OpenAI.pdf" });
  await expect(reader).toContainText(msg("applications-cv-draft"));
  await expect(page, "the posting stays under the CV").toHaveURL(new RegExp(`${URL_OF}$`));

  await reader.getByRole("button", { name: msg("applications-cv-use") }).click();
  await expect(reader).toContainText(msg("applications-cv-ready"));
  await expect(reader.getByRole("button", { name: msg("applications-cv-mark-sent-undo") })).toBeFocused();
  expect(role.writes).toEqual(["choose 6"]);
  await page.keyboard.press("Escape");
  await expect(reader).toBeHidden();

  // The card says it is done, and hands the lead to Apply.
  await expect(card(page, READY)).toBeFocused();
  await expect(steps.nth(0)).not.toHaveAttribute("data-next", "");
  await expect(steps.nth(1)).toHaveAttribute("data-next", "");
  await expect(detail(page).locator(".jd-aside")).not.toContainText(msg("applications-step-review-cv"));
});

test("a draft the assistant puts on the role meanwhile is there to review as the person comes back to the window", async ({ page }) => {
  const role = await installRole(page, { saved: true, stage: "researching" });
  await page.goto(URL_OF);
  await expect(detail(page).getByRole("tab", { name: msg("role-job-detail-tab-workspace") })).toBeVisible();
  await expect(card(page, TAILOR)).toBeVisible();
  const scroll = page.locator(".cover-scroll");
  await card(page, TAILOR).scrollIntoViewIfNeeded();
  const before = await scroll.evaluate((el) => el.scrollTop);

  role.documents = { drafts: [], for_review: [cv(6, "Robin CV, OpenAI.pdf")], submissions: [] };
  await page.evaluate(() => {
    for (const state of ["hidden", "visible"]) {
      Object.defineProperty(document, "visibilityState", { configurable: true, value: state });
      document.dispatchEvent(new Event("visibilitychange"));
    }
  });
  await expect(card(page, REVIEW)).toBeVisible();
  expect(await scroll.evaluate((el) => el.scrollTop), "the page stays where they left it").toBe(before);
});

test("a role that could not be read is read again by a press on its CV step, which then opens the draft that waits", async ({ page }) => {
  const role = await installRole(page, { saved: true, stage: "researching", documents: { drafts: [], for_review: [cv(6, "Robin CV, OpenAI.pdf")], submissions: [] } });
  await assistants(page, ["codex"]);
  let down = true;
  await mockGet(page, `/api/applications/${ID}`, (route) => (down ? route.fulfill({ status: 500, json: { detail: { code: "internal" } } }) : route.fallback()));
  await page.goto(URL_OF);
  await card(page, TAILOR).click();
  await expect(page.getByText(msg("applications-cv-read-failed"))).toBeVisible();
  await expect(handOff(page), "no new CV is offered").toHaveCount(0);

  down = false;
  await card(page, TAILOR).click();
  await expect(page.getByRole("dialog", { name: "Robin CV, OpenAI.pdf" })).toBeVisible();
  expect(role.writes).toEqual([]);
});

test("the Workspace names the draft and the step to review it, which opens it and leaves once it is chosen", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  // Text, not a PDF: a browser's own PDF viewer takes the keyboard as it loads.
  const draft = { ...cv(6, "Robin CV, OpenAI.txt"), media_type: "text/plain" };
  await installRole(page, { saved: true, stage: "researching", documents: { drafts: [], for_review: [draft], submissions: [] } });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${URL_OF}?tab=workspace`);
  const column = detail(page).locator(".jd-aside");
  await expect(column.getByText(msg("applications-cv-draft"), { exact: true })).toBeVisible();
  await expect(column.locator('[data-kind="cv"] .ui-file-mark')).toHaveCount(0);
  await expect(column.getByRole("button", { name: msg("applications-cv-empty") }), "the draft stands in the empty page's place").toHaveCount(0);

  // The role read again after the choice is slow: the step cannot wait for it.
  await mockGet(page, `/api/applications/${ID}`, () => undefined);
  const step = column.getByRole("button", { name: msg("applications-step-review-cv"), exact: true });
  await step.click();
  const reader = page.getByRole("dialog", { name: draft.filename });
  await reader.getByRole("button", { name: msg("applications-cv-use") }).click();
  await expect(reader).toContainText(msg("applications-cv-ready"));
  await page.keyboard.press("Escape");
  await expect(step).toHaveCount(0);
  await expect(column.locator('[data-kind="cv"] .ui-file-mark')).toHaveAttribute("data-mark", "ready");
  await expect(column.locator('[data-kind="cv"] .ui-file-sheet'), "the step is gone, so the CV takes the keyboard").toBeFocused();
});

test("a CV chosen in another window is never deleted unasked", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  const draft = { ...cv(6, "Robin CV, OpenAI.txt"), media_type: "text/plain" };
  const role = await installRole(page, { saved: true, stage: "researching", documents: { drafts: [], for_review: [draft], submissions: [] } });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${URL_OF}?tab=workspace`);
  await detail(page).getByRole("button", { name: msg("applications-step-review-cv"), exact: true }).click();
  const reader = page.getByRole("dialog", { name: draft.filename });
  const use = { name: msg("applications-cv-use") };
  await expect(reader.getByRole("button", use)).toBeVisible();

  role.documents = { ...role.documents, drafts: [cv(7, "Robin CV, my own.pdf")] };
  await reader.getByRole("button", use).click();
  const asked = reader.getByRole("group", { name: msg("applications-cv-use-confirm", { file: "Robin CV, my own.pdf", since: "yes" }) });
  await expect(asked, "the person is asked, as if this page had shown it").toBeVisible();
  expect(role.writes).toEqual([]);
  await expect(detail(page).locator('[data-kind="cv"] .ui-file-mark'), "the page shows the other CV by now").toHaveCount(1);
  await asked.getByRole("button", use).click();
  await expect(reader).toContainText(msg("applications-cv-ready"));
  expect(role.writes).toEqual(["choose 6"]);
});

/** A CV that went with an application, open in its reader. */
async function openSent(page: Page, posting: "kept" | "not_kept") {
  const sent = cv(6, "Robin CV, OpenAI.pdf");
  await installRole(page, {
    saved: true, stage: "applied",
    documents: { drafts: [], for_review: [], submissions: [{ id: 9, sent_at: new Date().toISOString(), posting, documents: [sent] }] },
  });
  await mockGet(page, `/api/jobs/${ID}/pursuit/submissions/9/posting`, (route) => route.fulfill({ json: {
    kept: "kept", title: "Ledger Lead", description_text: "Keep the ledger",
    description_sections: [
      { key: "about", title: "The work", content: "What you own\nKeep the ledger", lines: ["heading", "paragraph"] },
      { key: "pay_and_benefits", title: "Pay", content: "$200,000 a year", lines: ["paragraph"] },
    ],
  } }));
  await page.goto(`${URL_OF}?tab=workspace`);
  await detail(page).locator(".jd-aside").getByRole("button", { name: msg("applications-cv-open") }).click();
  const reader = page.getByRole("dialog", { name: sent.filename });
  await reader.getByRole("button", { name: msg("applications-posting-then"), exact: true }).click();
  return reader;
}

test("the kept posting's title, headings and text each read a step under the one before, at any width", async ({ page }) => {
  const reader = await openSent(page, "kept");
  await expect(reader.getByRole("heading", { name: "Ledger Lead" })).toBeVisible();
  const size = (name: string) => reader.getByRole("heading", { name }).evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  for (const width of [1280, 800]) {
    await page.setViewportSize({ width, height: 800 });
    const [title, section, pay, inside] = [await size("Ledger Lead"), await size("The work"), await size("Pay"), await size("What you own")];
    expect(pay, `every section's heading is one size (${width})`).toBe(section);
    expect(title, `the title leads (${width})`).toBeGreaterThan(section);
    expect(section, `a section leads the headings inside it (${width})`).toBeGreaterThan(inside);
    const words = await reader.getByText("Keep the ledger").evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
    expect(inside, `no heading is smaller than the text (${width})`).toBeGreaterThanOrEqual(words);
  }
});

test("a send that kept no posting says so in the middle of its reader", async ({ page }) => {
  const reader = await openSent(page, "not_kept");
  const note = (await reader.getByText(msg("applications-posting-then-none")).boundingBox())!;
  const body = (await reader.locator(".app-cv-reader-body").boundingBox())!;
  expect(Math.abs(note.x + note.width / 2 - (body.x + body.width / 2))).toBeLessThan(2);
  expect(Math.abs(note.y + note.height / 2 - (body.y + body.height / 2))).toBeLessThan(2);
});

for (const language of ["en", "es", "zh-Hans"]) {
  test(`a CV just marked sent keeps its state and controls on one line, and on a phone the controls on one under it (${language})`, async ({ page }) => {
    const draft = cv(6, "Robin CV, OpenAI.pdf");
    const role = await installRole(page, { saved: true, stage: "applied", documents: { drafts: [draft], for_review: [], submissions: [] } });
    await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language, region: null } }));
    await mockApi(page, "POST", `/api/jobs/${ID}/pursuit/submissions`, (route) => {
      // The longest day and time the head says: one of another year.
      const sent = { id: 9, sent_at: new Date(new Date().getFullYear() - 1, 10, 28, 22, 48).toISOString(), posting: "kept" as const, documents: [draft] };
      role.documents = { drafts: [], for_review: [], submissions: [sent] };
      return route.fulfill({ json: { documents: role.documents } });
    });
    await page.goto(`${URL_OF}?tab=workspace`);
    await expect(page.locator("html")).toHaveAttribute("lang", language);
    await page.locator('.jd-aside [data-kind="cv"] button').first().click();
    const head = page.getByRole("dialog", { name: draft.filename }).locator(".app-cv-reader-head");
    // Mark as sent is the first control of a draft to send.
    await head.getByRole("button").first().click();
    await expect(head.getByRole("button")).toHaveCount(4);
    for (const [width, rows] of [[1280, 1], [390, 2]]) {
      await page.setViewportSize({ width, height: 800 });
      const line = await head.evaluate((el) => {
        const box = (one: Element) => one.getBoundingClientRect();
        const says = [...el.querySelector(".app-cv-reader-title")!.children].map(box);
        const controls = [...el.querySelectorAll("button")].map(box);
        const rows = (all: DOMRect[]) => new Set(all.map((one) => Math.round((one.top + one.height / 2) / 4))).size;
        const all = [...says, ...controls];
        const edge = box(el);
        return {
          rows: rows(all), controlRows: rows(controls),
          inside: all.every((one) => one.left >= edge.left && one.right <= edge.right),
          over: all.some((one, at) => all.slice(at + 1).some((two) =>
            one.left < two.right && two.left < one.right && one.top < two.bottom && two.top < one.bottom)),
        };
      });
      expect(line, `${width} wide`).toEqual({ rows, controlRows: 1, inside: true, over: false });
    }
  });
}

test("the reader's head keeps its controls on one line, and Ask for changes keeps the draft in view", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await assistants(page, ["claude-code", "codex"]);
  await installRole(page, {
    saved: true, stage: "applied", documents: { drafts: [], for_review: [cv(6, "Robin CV, OpenAI.pdf")], submissions: [] },
  });
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`${URL_OF}?tab=workspace`);
  await detail(page).locator(".jd-aside").getByRole("button", { name: msg("applications-cv-draft-open") }).click();
  const reader = page.getByRole("dialog", { name: "Robin CV, OpenAI.pdf" });
  const oneLine = async () => {
    const boxes = await reader.locator(".app-cv-reader-head button:visible").evaluateAll((all) => all.map((el) => el.getBoundingClientRect()));
    const head = (await reader.locator(".app-cv-reader-head").boundingBox())!;
    return { rows: new Set(boxes.map((b) => Math.round(b.top + b.height / 2))).size, inside: boxes.every((b) => b.right <= head.x + head.width) };
  };
  expect(await oneLine()).toEqual({ rows: 1, inside: true });
  await reader.getByRole("button", { name: msg("applications-cv-ask-changes") }).click();
  await expect(reader.getByRole("link", { name: msg("shared-hand-off-open", { app: "Codex" }) })).toBeVisible();
  await expect(reader.locator(".app-cv-reader-body")).toBeInViewport({ ratio: 0.5 });
  await expect(reader.locator(".ui-btn-primary"), "Use this CV stays the one filled control").toHaveCount(1);

  // Escape leaves the sentence, then the reader.
  await page.keyboard.press("Escape");
  await expect(reader.getByRole("link")).toHaveCount(0);
  await expect(reader).toBeVisible();
  // Chosen once the role is applied to, it can be marked as the CV that went.
  await reader.getByRole("button", { name: msg("applications-cv-use") }).click();
  await expect(reader.getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) })).toBeVisible();
  expect(await oneLine()).toEqual({ rows: 1, inside: true });
});

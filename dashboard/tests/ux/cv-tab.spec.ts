/* The CV tab: the notes the person's assistant left on a role's CV, beside the
   CV itself. The pages are drawn here from the file, by a worker the page's
   policy must allow, and the lines the notes quote are marked where they stand. */

import { agentAccessFixture, applicationCardFixture, applicationDetailFixture, jobDetailFixture } from "../../src/test/fixtures";
import { msg } from "../../src/test/msg";
import { detail, installBoardRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test, type Locator, type Page } from "./fixtures";

const ID = 101;
const LINES = ["Led nine engineers through the move", "Owned the event pipeline"];

const HELVETICA = ["<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
/** A Chinese font as reportlab writes one: not in the file, and read by a character map it only names. */
const song = (map: string) => [
  `<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /${map} /DescendantFonts [6 0 R] >>`,
  "<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /DW 1000 /FontDescriptor 7 0 R"
    + " /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 0 >> >>",
  "<< /Type /FontDescriptor /FontName /STSong-Light /Flags 6 /FontBBox [-25 -254 1000 880] /ItalicAngle 0"
    + " /Ascent 752 /Descent -271 /CapHeight 737 /StemV 58 >>",
];
const CHINESE = ["带领九名工程师", "负责支付系统"];
/** The two lines as each map reads them. The second is small enough for a build to write into the code. */
const MAPS = {
  "UniGB-UCS2-H": CHINESE.map((line) => Array.from(line, (char) => char.charCodeAt(0).toString(16).padStart(4, "0")).join("")),
  "GB-EUC-H": ["b4f8c1ecbec5c3fbb9a4b3cccaa6", "b8bad4f0d6a7b8b6cfb5cdb3"],
};

/** A real one-page PDF with a line of text at each height. */
function pdf(lines: string[], fonts = HELVETICA): Buffer {
  const text = lines.map((line, index) => `BT /F1 14 Tf 72 ${700 - index * 200} Td ${line} Tj ET`).join("\n");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${text.length} >>\nstream\n${text}\nendstream`,
    ...fonts,
  ];
  let file = "%PDF-1.4\n";
  const at = objects.map((object, index) => {
    const start = file.length;
    file += `${index + 1} 0 obj\n${object}\nendobj\n`;
    return start;
  });
  const table = file.length;
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${at.map((start) => `${String(start).padStart(10, "0")} 00000 n \n`).join("")}`;
  return Buffer.from(`${file}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${table}\n%%EOF\n`, "latin1");
}

/** Whether anything is drawn on the white of the page: grey at this size. */
const hasInk = (sheet: Locator) => sheet.locator("canvas").evaluate((el: HTMLCanvasElement) => {
  const { data } = el.getContext("2d")!.getImageData(0, 0, el.width, el.height);
  return data.some((value, index) => index % 4 === 0 && value < 200 && data[index + 3] === 255);
});

/** What the page's policy refuses while the test runs. */
function refusals(page: Page): string[] {
  const refused: string[] = [];
  page.on("console", (message) => {
    if (/Content Security Policy/i.test(message.text())) refused.push(message.text());
  });
  return refused;
}

async function openCvTab(page: Page, lines = LINES, file = pdf(lines.map((line) => `(${line})`))) {
  const cv = { id: 6, kind: "cv" as const, filename: "Robin CV.pdf", media_type: "application/pdf", size_bytes: file.length, attached_at: new Date().toISOString() };
  const documents = { drafts: [] as typeof cv[], for_review: [cv], submissions: [] };
  await installBoardRoutes(page);
  await mockGet(page, "/api/intelligence/agents", (route) => route.fulfill({ json: agentAccessFixture }));
  await mockGet(page, `/api/jobs/${ID}`, (route) => route.fulfill({ json: jobDetailFixture({
    id: ID, title: "Engineering Manager", company: "openai", is_favorite: true,
    pursuit: {
      id: 10, job_id: ID, stage: "researching", priority: 3, notes: null, next_action: null, next_action_due: null,
      created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
    },
  }) }));
  await mockGet(page, `/api/applications/${ID}/activity`, (route) => route.fulfill({ json: { items: [] } }));
  await mockGet(page, `/api/applications/${ID}`, (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({ job_id: ID, pursuit_id: 10, title: "Engineering Manager", company: "openai", stage: "researching" }),
    documents,
    cv_notes: {
      revision: 1, saved_at: new Date().toISOString(), document_id: 6, of_earlier_draft: false, quotes: "checked",
      open: [{ question: "Did you hire any of the nine?", why: "They ask for a team built from scratch." }],
      points: [
        { asks: "4+ years managing engineers", standing: "thin", note: "No years.", lines: [{ text: lines[0], place: "Northwind", page: 1 }] },
        { asks: "Runs systems at scale", standing: "strong", note: "", lines: [{ text: lines[1], place: "Contoso", page: 1 }] },
        ...Array.from({ length: 12 }, (_, index) => ({ asks: `Something else they ask, ${index}`, standing: "missing" as const, note: "Nothing on it.", lines: [] })),
      ],
      score: 60, usual_score: 45,
    },
  }) }));
  await mockGet(page, `/api/jobs/${ID}/pursuit/documents/6`, (route) => route.fulfill({ contentType: "application/pdf", body: file }));
  const chosen: string[] = [];
  await mockApi(page, ["PUT", "DELETE"], `/api/jobs/${ID}/pursuit/documents/6/choice`, (route, request) => {
    chosen.push(request.method());
    documents.drafts = request.method() === "PUT" ? [cv] : [];
    documents.for_review = request.method() === "PUT" ? [] : [cv];
    return route.fulfill({ json: request.method() === "PUT" ? { documents, step: null } : { documents } });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/company/openai/job/${ID}?tab=cv`);
  return { panel: detail(page), chosen };
}

test("a point pressed lights its own line on the CV's page, and the CV is taken from beside it", async ({ page }) => {
  const refused = refusals(page);
  const { panel, chosen } = await openCvTab(page);
  await expect(panel.getByRole("tab", { name: msg("role-job-detail-tab-cv") })).toHaveAttribute("aria-selected", "true");
  const side = panel.getByRole("region", { name: msg("applications-cv-draft") });
  await expect(side.getByRole("img", { name: msg("applications-cv-score-said", { score: 60 }) })).toBeVisible();

  // The page is the file's own, drawn.
  const sheet = side.locator(".app-cv-sheet");
  const marks = sheet.locator("i");
  await expect(marks).toHaveCount(2);
  await expect.poll(() => hasInk(sheet)).toBe(true);

  // The first line stands at 700 of 792 points, the second 200 under it.
  const page1 = (await sheet.boundingBox())!;
  const height = async (index: number) => {
    const box = (await marks.nth(index).boundingBox())!;
    return (box.y + box.height / 2 - page1.y) / page1.height;
  };
  await expect(sheet.locator("i[data-on]")).toHaveCount(0);
  await panel.getByRole("button", { name: "4+ years managing engineers" }).click();
  await expect(sheet.locator("i[data-on]")).toHaveCount(1);
  expect(await height(0)).toBeCloseTo((792 - 704) / 792, 1);
  expect(await height(1)).toBeCloseTo((792 - 504) / 792, 1);
  await expect(marks.nth(0)).toHaveAttribute("data-on", "");

  await side.getByRole("button", { name: msg("applications-cv-use") }).click();
  const ready = panel.getByRole("region", { name: msg("applications-cv-ready") });
  await ready.getByRole("button", { name: msg("applications-cv-mark-sent-undo") }).click();
  await expect(side.getByRole("button", { name: msg("applications-cv-use") })).toBeVisible();
  expect(chosen).toEqual(["PUT", "DELETE"]);
  expect(refused).toEqual([]);
});

for (const [map, written] of Object.entries(MAPS)) {
  test(`a Chinese CV whose font only names its characters, by ${map}, is drawn, and its lines are marked`, async ({ page }) => {
    const refused = refusals(page);
    const { panel } = await openCvTab(page, CHINESE, pdf(written.map((line) => `<${line}>`), song(map)));
    const sheet = panel.locator(".app-cv-sheet");
    await expect(sheet.locator("i")).toHaveCount(2);
    await expect.poll(() => hasInk(sheet)).toBe(true);
    expect(refused).toEqual([]);
  });
}

test("the score and the pages stay in view while the points scroll, and a group's name holds under the tabs", async ({ page }) => {
  const { panel } = await openCvTab(page);
  const score = panel.getByRole("img", { name: msg("applications-cv-score-said", { score: 60 }) });
  await expect(score).toBeVisible();
  await panel.getByRole("button", { name: "Something else they ask, 11" }).scrollIntoViewIfNeeded();
  await expect(score).toBeInViewport({ ratio: 1 });
  const tabs = (await panel.locator(".jd-tabs").boundingBox())!;
  const group = (await panel.getByRole("heading", { name: msg("applications-cv-missing") }).boundingBox())!;
  expect(group.y).toBeCloseTo(tabs.y + tabs.height, 0);
});

test("in a contrast theme the lines of the point the person is on still stand out on the page", async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active" });
  const { panel } = await openCvTab(page);
  test.skip(!(await page.evaluate(() => matchMedia("(forced-colors: active)").matches)), "this browser draws no contrast themes");
  await panel.getByRole("button", { name: "4+ years managing engineers" }).click();
  const marks = panel.locator(".app-cv-sheet i");
  await expect(marks).toHaveCount(2);
  const drawn = await marks.evaluateAll((all) => all.map((one) => {
    const { boxShadow, outlineStyle } = getComputedStyle(one);
    return { on: one.hasAttribute("data-on"), boxShadow, outlineStyle };
  }));
  const on = drawn.find((one) => one.on)!;
  const off = drawn.find((one) => !one.on)!;
  expect(off.boxShadow).not.toBe("none");
  expect(on.boxShadow).not.toBe(off.boxShadow);
  expect([on.outlineStyle, off.outlineStyle]).toEqual(["solid", "none"]);
});

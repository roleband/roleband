/* A saved role's star on a Radar row opens the pipeline's stage menu, the role
   page's: the stages, the endings and Remove from pipeline at every stage, and
   Undo puts the role back at the stage it left. */

import { msg } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobFixture, jobListFixture } from "../../src/test/fixtures";
import type { PursuitStage } from "../../src/api";
import { installBoardRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test } from "./fixtures";

const ID = 69704;
const TITLE = "Head of Partnerships, Northern Europe";

test("a saved role's star opens its stage menu on the row, and Remove takes it out at Applied with Undo", async ({ page }, testInfo) => {
  await installBoardRoutes(page);
  // The server's side: the row's star and stage, as the board's rule names them.
  let saved = true;
  let stage: PursuitStage | null = "applied";
  const writes: string[] = [];
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: {
    ...jobListFixture, total: 1,
    items: [{ ...jobFixture, id: ID, title: TITLE, is_favorite: saved, pipeline_stage: stage }],
  } }));
  await mockGet(page, `/api/applications/${ID}`, (route) => (stage
    ? route.fulfill({ json: applicationDetailFixture({
      application: applicationCardFixture({ job_id: ID, title: TITLE, stage, pursuit_id: 9, starred: saved }),
    }) })
    : route.fulfill({ status: 404, json: { detail: { code: "application-not-found" } } })));
  await mockApi(page, ["PUT", "DELETE"], `/api/jobs/${ID}/favorite**`, async (route, request) => {
    const restore = new URL(request.url()).searchParams.get("restore") === "true";
    writes.push(`${request.method()}${restore ? " restore" : ""}`);
    saved = request.method() === "PUT";
    stage = saved ? (restore ? "applied" : "saved") : null;
    await route.fulfill({ json: { job_id: ID, is_favorite: saved } });
  });

  await page.goto("/");
  const row = page.locator(".job-row").filter({ hasText: TITLE });
  const atApplied = msg("applications-stage-star", { stage: "Applied" });
  const star = row.getByRole("button", { name: atApplied });
  await expect(star).toHaveAttribute("aria-haspopup", "dialog");
  if (testInfo.project.name !== "mobile") {
    // A saved star is a fact about the row: it shows at rest, with no pointer on the row.
    await page.mouse.move(0, 0);
    await expect(star).toHaveCSS("opacity", "1");
  }

  await star.click();
  const menu = page.getByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) });
  await expect(menu).toBeVisible();
  await expect(star).toHaveAttribute("aria-expanded", "true");
  await expect(menu.getByRole("button", { name: msg("taxonomy-stage-withdrawn"), exact: true })).toBeVisible();
  expect(writes, "opening the menu writes nothing").toEqual([]);

  await menu.getByRole("button", { name: msg("applications-menu-remove") }).click();
  await expect(menu).toBeHidden();
  await expect(row.getByRole("button", { name: msg("jobs-save") })).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText(msg("applications-removed", { title: TITLE }))).toBeVisible();
  await expect(page.getByText(msg("applications-remove-failed", { title: TITLE }))).toHaveCount(0);

  await page.getByRole("button", { name: msg("applications-move-undo") }).click();
  await expect(row.getByRole("button", { name: atApplied })).toBeVisible();
  expect(writes).toEqual(["DELETE", "PUT restore"]);
});

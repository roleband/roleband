import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { applicationCardFixture, applicationDetailFixture, jobFixture } from "../../../src/test/fixtures";
import { msg } from "../../../src/test/msg";
import { mockGet } from "../../../tests/ux/fixtures";
import { installEveryRoute } from "../../../tests/ux/routesHarness";
import type { MoveProofState } from "./state";

/* A role in the Pipeline at Interviewing, opened on its Workspace: the block
   names (Notes, Activity, Next steps) and, from the interview button, the
   interview form with its Optional rule and its Round and Format names
   (`features/applications/`). */
const card = applicationCardFixture({ job_id: 101, pursuit_id: 7, stage: "interviewing" });

const routes = async (page: Page) => {
  await installEveryRoute(page);
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: {
    ...jobFixture, is_favorite: true,
    pursuit: { id: 7, job_id: 101, stage: card.stage, priority: card.priority, notes: null,
      next_action: null, next_action_due: null, created_at: "2026-10-20T09:00:00Z", updated_at: "2026-11-04T12:00:00Z" },
  } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({ json: applicationDetailFixture({ application: card }) }));
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));
};

const workspace = async (page: Page) => {
  await expect(page.getByRole("region", { name: msg("applications-notes-title") })).toBeVisible();
  await expect(page.getByRole("region", { name: msg("applications-ws-next") })).toBeVisible();
};

export const pipeline: MoveProofState[] = [
  {
    name: "pipeline-workspace",
    path: "/company/openai/job/101?tab=workspace",
    routes,
    ready: workspace,
  },
  {
    name: "pipeline-interview-form",
    path: "/company/openai/job/101?tab=workspace",
    routes,
    ready: async (page) => {
      await workspace(page);
      await page.getByRole("button", { name: msg("applications-interview-add") }).click();
      const form = page.getByRole("dialog", { name: msg("applications-interview-add-title") });
      await expect(form.getByText(msg("applications-interview-round"), { exact: true })).toBeVisible();
      await expect(form.getByText(msg("applications-interview-format"), { exact: true })).toBeVisible();
    },
  },
];

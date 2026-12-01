import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { jobDetailFixture, jobDetailRowFixture, twinProposalFixture } from "../../../src/test/fixtures";
import { msg } from "../../../src/test/msg";
import { mockGet } from "../../../tests/ux/fixtures";
import { installEveryRoute } from "../../../tests/ux/routesHarness";
import type { MoveProofState } from "./state";

/* A posting not yet in the Pipeline (`features/job-detail/`): its pay panel
   and the panel's small copy in the side column, the related-roles deck
   opened onto a direct twin and a member reached only through the group, and
   the Next steps kicker at the end of the read. The requirements panel is
   switched off, so its labels draw nowhere. */
const routes = async (page: Page) => {
  await installEveryRoute(page);
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: jobDetailFixture({ twin_count: 1 }) }));
  await mockGet(page, "/api/jobs/101/twins", (route) => route.fulfill({ json: {
    job_id: 101,
    size: 3,
    direct_count: 1,
    members: [
      { job: jobDetailRowFixture(), direct: false, link: null },
      {
        job: jobDetailRowFixture({ id: 102, req_id: "req-102", title: "Staff Product Manager, Platform" }),
        direct: true,
        link: twinProposalFixture({ id: 31, job_id: 102, prior_job_id: 101, method: "manual", status: "confirmed", decision: "twin" }),
      },
      { job: jobDetailRowFixture({ id: 103, req_id: "req-103" }), direct: false, link: null },
    ],
  } }));
};

export const jobDetail: MoveProofState[] = [
  {
    name: "job-detail-posting",
    path: "/company/openai/job/101",
    routes,
    ready: async (page) => {
      await page.getByRole("button", { name: msg("role-twin-deck-has-related-roles", { count: 1, length: "" }) }).click();
      await expect(page.getByText(/not directly related/)).toBeVisible();
      await expect(page.getByRole("heading", { name: msg("role-job-detail-next-kicker") })).toBeVisible();
    },
  },
];

import type { ActivityItem, ApplicationCard, ApplicationInterview, ApplicationProposal } from "../../src/api";
import { msg } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture } from "../../src/test/fixtures";
import { installBoardRoutes } from "./boardHarness";
import { expect, mockApi, mockGet, test, viewChoices, type Page } from "./fixtures";

/* Changes to a role's rounds proposed from outside the page: from a
 * recruiter's mail the person's assistant read, or an invite in their
 * calendar (docs/decisions/0057). Each waits over the rounds, says where it
 * came from, and only the person's answer acts on it. The API is a small
 * store: accepting adds the round and its History entry, dismissing changes
 * nothing but the proposal. */

const CARD: ApplicationCard = applicationCardFixture({
  job_id: 505, pursuit_id: 50, stage: "interviewing", title: "Group Product Manager", company: "stripe",
});

const SCREEN: ApplicationInterview = {
  id: 31, position: 1, label: "Screen", scheduled_at: new Date(2026, 10, 6, 15, 0).toISOString(), all_day: false,
  format: null, link: null, outcome: null, notes: null, prepared: [], calendar_uid: "interview-31@roleband",
  created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
};

const proposal = (id: number, over: Partial<ApplicationProposal>): ApplicationProposal => ({
  id, kind: "round_add", interview_id: null, fields: { all_day: false }, reason: null, actor: "agent", source: "mail",
  status: "pending", created_at: "2026-11-03T09:00:00Z", resolved_at: null, ...over,
});

async function installProposals(page: Page, start: ApplicationProposal[]) {
  let rounds: ApplicationInterview[] = [SCREEN];
  let proposals = start.map((one) => ({ ...one }));
  let history: ActivityItem[] = [];
  const answers: string[] = [];
  await viewChoices(page, { "pipeline.board-hidden": [] });
  await installBoardRoutes(page);
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [CARD] } }));
  await mockGet(page, "/api/applications/calendar**", (route) => route.fulfill({ json: { items: [] } }));
  await mockGet(page, "/api/applications/505", (route) => route.fulfill({
    json: applicationDetailFixture({ application: CARD, interviews: rounds, proposals }),
  }));
  await mockGet(page, "/api/applications/505/activity", (route) => route.fulfill({ json: { items: history } }));
  await mockGet(page, "/api/jobs/505", (route) => route.fulfill({ json: jobDetailFixture({
    id: 505, company: CARD.company, title: CARD.title, is_favorite: true,
    pursuit: {
      id: 50, job_id: 505, stage: "interviewing", priority: CARD.priority, notes: null,
      next_action: null, next_action_due: null,
      created_at: "2026-10-20T09:00:00Z", updated_at: "2026-11-04T12:00:00Z",
    },
  }) }));
  await mockApi(page, "POST", "/api/jobs/505/pursuit/proposals/*/*", async (route, request) => {
    const [, id, answer] = new URL(request.url()).pathname.match(/proposals\/(\d+)\/(\w+)$/)!;
    answers.push(`${answer} ${id}`);
    const answered = proposals.find((one) => one.id === Number(id))!;
    proposals = proposals.filter((one) => one !== answered);
    if (answer === "dismiss") {
      await route.fulfill({ json: { proposal: { ...answered, status: "dismissed" } } });
      return;
    }
    const added: ApplicationInterview = {
      ...SCREEN, id: 32, position: 2, label: answered.fields.label!, scheduled_at: answered.fields.scheduled_at ?? null,
      calendar_uid: "interview-32@roleband",
    };
    rounds = [...rounds, added];
    history = [{
      kind: "event", id: 900, created_at: "2026-11-04T10:00:00Z", actor: "user", source: answered.source,
      event_type: "updated", from_stage: "interviewing", to_stage: "interviewing", changed: ["interviews"],
      interview: { id: 32, action: "added", label: added.label, scheduled_at: added.scheduled_at, all_day: false },
    }];
    await route.fulfill({ json: { proposal: { ...answered, status: "accepted" }, interview: added } });
  });
  return { answers };
}

const posting = (page: Page) => page.locator(".cover.job-detail");
const waiting = (page: Page) => posting(page).getByRole("list", { name: msg("applications-proposals") });
const names = (page: Page) => posting(page).locator(".app-ws-round .app-ws-round-name");

test("a round proposed from mail waits over the rounds, and accepting adds it last and tells History", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const { answers } = await installProposals(page, [
    proposal(7, {
      fields: { label: "Technical", scheduled_at: new Date(2026, 10, 12, 15, 0).toISOString(), all_day: false },
      reason: "The recruiter asks to meet the team on Thursday at 3pm.",
    }),
  ]);

  await page.goto("/company/stripe/job/505?tab=workspace");
  const line = waiting(page).getByRole("listitem");
  await expect(line).toHaveCount(1);
  await expect(line).toContainText("Technical");
  await expect(line).toContainText(msg("applications-proposal-from-mail"));
  await expect(line).toContainText("The recruiter asks to meet the team on Thursday at 3pm.");
  await expect(names(page), "nothing changes before the answer").toHaveText(["Screen"]);

  await line.getByRole("button", { name: msg("applications-proposal-accept") }).click();

  await expect(waiting(page)).toHaveCount(0);
  await expect(names(page)).toHaveText(["Screen", "Technical"]);
  expect(answers).toEqual(["accept 7"]);
  const history = posting(page).getByRole("region", { name: msg("applications-feed-title") });
  await expect(history.getByText(msg("applications-feed-round-added", { label: "Technical" }))).toBeVisible();
  await expect(history.getByText(msg("applications-feed-from-mail"))).toBeVisible();
});

test("a dismissed calendar invite leaves the page and the rounds as they were", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones are not supported");
  await page.clock.setFixedTime(new Date(2026, 10, 4, 10, 0));
  const { answers } = await installProposals(page, [
    proposal(8, {
      actor: "calendar", source: "calendar",
      fields: { label: "Stripe onsite", scheduled_at: new Date(2026, 10, 13, 10, 0).toISOString(), all_day: false },
    }),
  ]);

  await page.goto("/company/stripe/job/505?tab=workspace");
  const line = waiting(page).getByRole("listitem");
  await expect(line).toContainText(msg("applications-proposal-from-calendar"));

  await line.getByRole("button", { name: msg("applications-proposal-dismiss") }).click();

  await expect(waiting(page)).toHaveCount(0);
  await page.reload();
  await expect(waiting(page)).toHaveCount(0);
  await expect(names(page)).toHaveText(["Screen"]);
  expect(answers).toEqual(["dismiss 8"]);
});

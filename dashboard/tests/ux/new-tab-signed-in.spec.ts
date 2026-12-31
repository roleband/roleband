import type { Locator } from "@playwright/test";
import type { ApplicationInterview } from "../../src/api";
import { msg } from "../../src/test/msg";
import { applicationCardFixture, applicationDetailFixture, jobFixture, jobListFixture } from "../../src/test/fixtures";
import { googleDetail, installCompanyProfileRoutes } from "./companiesHarness";
import { HANDOFF, test } from "./engineAuthentication";
import { expect, mockApi, mockGet, type Page } from "./fixtures";
import { installEveryRoute } from "./routesHarness";

/* On an engine that authenticates, a tab's key is in its sessionStorage and
 * nowhere else, so a tab the app opens beside the person's work is signed in
 * only if it starts with a copy (docs/ui.md, Controls). Each link here opens
 * its real screen, whether the link asks for a new tab or the person does. */

const ROUND: ApplicationInterview = {
  id: 31, position: 1, label: "Screen", scheduled_at: null, all_day: false, format: null, link: null,
  outcome: null, notes: null, prepared: [], calendar_uid: "interview-31@roleband",
  created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
};

test.skip(({ isMobile }) => isMobile, "phones are not supported");

test.beforeEach(async ({ page }) => {
  await installEveryRoute(page);
  await installCompanyProfileRoutes(page);
  const card = applicationCardFixture({ job_id: 101, company: "google", stage: "interviewing" });
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: { ...jobFixture, company: "google", is_favorite: true } }));
  await mockGet(page, "/api/applications", (route) => route.fulfill({ json: { applications: [card] } }));
  await mockGet(page, "/api/applications/101", (route) => route.fulfill({
    json: applicationDetailFixture({ application: card, interviews: [ROUND] }),
  }));
});

/** Follows `link` to its new tab, whose own `screen` must load signed in. */
async function opensSignedIn(page: Page, link: Locator, address: RegExp, screen: (tab: Page) => Locator) {
  const popup = page.waitForEvent("popup");
  await link.click();
  const tab = await popup;
  await expect(tab).toHaveURL(address);
  await expect(screen(tab)).toBeVisible();
  await expect(tab.getByText(msg("error-engine-locked"))).toHaveCount(0);
  await tab.close();
}

const profile = (tab: Page) => tab.getByRole("heading", { name: googleDetail.display_name, exact: true });

test("the company read up on beside a role in the pipeline opens signed in", async ({ page, refused }) => {
  await page.goto(`/company/google/job/101?tab=workspace${HANDOFF}`);
  const role = page.getByRole("main", { name: /^Role:/ });
  const named = { name: msg("shared-company-chip-aria", { company: "Google" }) };
  await opensSignedIn(page, role.locator(".jd-hero").getByRole("link", named), /\/company\/google$/, profile);
  await opensSignedIn(page, role.locator(".app-ws-round").getByRole("link", { name: msg("applications-prep-company", { company: "Google" }) }),
    /\/company\/google$/, profile);

  // The tab they came from keeps its own key.
  await page.reload();
  await expect(role.locator(".jd-hero").getByRole("link", named)).toBeVisible();
  expect(refused).toEqual([]);
});

test("every company's levels open signed in beside the level being chosen", async ({ page, refused }) => {
  await mockGet(page, "/api/settings", (route) => route.fulfill({ json: { enabled_role_tracks: [] } }));
  await page.goto(`/profile/direction${HANDOFF}`);
  await page.getByRole("tablist", { name: "Steps" }).getByRole("tab", { name: "Level", exact: true }).click();
  await page.getByRole("button", { name: /What this means at each company/ }).click();
  await opensSignedIn(page, page.getByRole("link", { name: msg("profile-stage-dimmer-see-every-company") }),
    /\/statistics\/levels/, (tab) => tab.getByRole("searchbox", { name: "Company or level" }));
  expect(refused).toEqual([]);
});

test("the employer's page gets no hold on the tab that opened it", async ({ page }) => {
  await page.context().route("https://example.test/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html><title>employer</title>" }));
  await mockGet(page, "/api/jobs/101", (route) => route.fulfill({ json: jobFixture }));
  await mockApi(page, "PUT", "/api/jobs/101/favorite", (route) => route.fulfill({ json: { job_id: 101, is_favorite: true } }));
  await page.goto(`/company/openai/job/101${HANDOFF}`);
  const popup = page.waitForEvent("popup");
  await page.getByRole("main", { name: /^Role:/ }).locator(".cover-bar")
    .getByRole("link", { name: msg("role-job-detail-view-apply") }).click();
  const tab = await popup;
  await tab.waitForURL(jobFixture.url);
  expect(await tab.evaluate(() => window.opener)).toBeNull();
});

const ASKS_FOR_A_TAB: [string, Parameters<Locator["click"]>[0]][] = [
  ["Ctrl or Cmd", { modifiers: ["ControlOrMeta"] }],
  ["Shift", { modifiers: ["Shift"] }],
  ["the middle button", { button: "middle" }],
];

for (const [gesture, click] of ASKS_FOR_A_TAB) {
  test(`a company on the Radar clicked with ${gesture} opens signed in, with no hold on the Radar`, async ({ page, refused }) => {
    await mockGet(page, "/api/jobs?**", (route) => route.fulfill({
      json: { ...jobListFixture, items: [{ ...jobFixture, company: "google" }] },
    }));
    await page.goto(`/${HANDOFF}`);
    const company = page.locator(".job-row").first().locator(".job-fact-company").getByRole("link");
    await expect(company).toHaveAttribute("href", "/company/google");
    const opened = page.context().waitForEvent("page");
    await company.click(click);
    const tab = await opened;
    await expect(tab).toHaveURL(/\/company\/google$/);
    await expect(profile(tab)).toBeVisible();
    await expect(tab.getByText(msg("error-engine-locked"))).toHaveCount(0);
    expect(await tab.evaluate(() => window.opener)).toBeNull();

    // One tab, and the Radar stays where it was.
    expect(page.context().pages()).toHaveLength(2);
    await expect(page).toHaveURL(/\/$/);
    await expect(company).toBeVisible();
    expect(refused).toEqual([]);
  });
}

test("an address typed in a new tab stays locked beside a signed-in one", async ({ page }) => {
  await page.goto(`/company/google${HANDOFF}`);
  await expect(profile(page)).toBeVisible();
  const typed = await page.context().newPage();
  await typed.goto(new URL("/company/google", page.url()).href);
  await expect(typed.getByRole("main").getByText(msg("error-engine-locked"))).toBeVisible();
  await expect(profile(typed)).toHaveCount(0);
});

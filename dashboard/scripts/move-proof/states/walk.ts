import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import {
  facetsFixture, jobListFixture, notificationsFixture, picksStateFixture, statsFixture, statusFixture, usageStateFixture,
} from "../../../src/test/fixtures";
import { mockGet, viewChoices } from "../../../tests/ux/fixtures";
import { companyList, scopeCatalog, scopePreview } from "../../../tests/ux/scopeFixtures";
import type { MoveProofState } from "./state";

/* Profile › Direction, the walk (`features/scope/walk/`), with the routes
   profile.spec.ts answers. */
export const installProfileRoutes = async (page: Page) => {
  await viewChoices(page);
  await mockGet(page, "/api/picks/state", (route) => route.fulfill({ json: picksStateFixture() }));
  await mockGet(page, "/api/companies/names", (route) => route.fulfill({ json: { names: {} } }));
  await mockGet(page, "/api/compare-selection**", (route) => route.fulfill({ json: { job_ids: [] } }));
  await mockGet(page, "/api/settings/locale", (route) => route.fulfill({ json: { language: "en", region: null } }));
  await mockGet(page, "/api/usage", (route) => route.fulfill({ json: usageStateFixture("declined") }));
  await mockGet(page, "/api/scope/rules", (route) => route.fulfill({ json: { rules: [] } }));
  await mockGet(page, "/api/stats", (route) => route.fulfill({ json: statsFixture }));
  await mockGet(page, "/api/status", (route) => route.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/companies/directory/status", (route) => route.fulfill({ json: {
    size: 0, following: false, since: null, checked: 0, to_check: 0, with_roles: 0, waiting_for_power: false,
  } }));
  await mockGet(page, "/api/facets**", (route) => route.fulfill({ json: facetsFixture }));
  await mockGet(page, "/api/notifications**", (route) => route.fulfill({ json: notificationsFixture }));
  await mockGet(page, "/api/jobs?**", (route) => route.fulfill({ json: jobListFixture }));
  await mockGet(page, "/api/scope/catalog", (route) => route.fulfill({ json: scopeCatalog }));
  await page.route("/api/scope/preview", (route) => route.fulfill({ json: scopePreview }));
  await mockGet(page, "/api/scope/places?**", (route) => route.fulfill({ json: { places: [], unions: [] } }));
  await mockGet(page, "/api/profile", (route) => route.fulfill({ json: { profile: null, scope_configured: true } }));
  await mockGet(page, "/api/profile/suggestions", (route) => route.fulfill({ json: { suggestions: [] } }));
  await mockGet(page, "/api/profile/pay-floor", (route) => route.fulfill({ json: { pay_floor: null } }));
  await mockGet(page, "/api/companies", (route) => route.fulfill({ json: companyList }));
};
const walkLists = (page: Page) => page.getByRole("group", { name: "Choose a list, then tick what goes in it" });
const openWorld = async (page: Page) => {
  await page.getByRole("tablist", { name: "Steps" }).getByRole("tab", { name: "World", exact: true }).click();
  await expect(walkLists(page)).toBeVisible();
};
export const walk: MoveProofState[] = [
  {
    name: "walk-world",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: openWorld,
  },
  {
    /* A tick in "Not interested in", read from the other list: its card
       carries the tag that names the list it is in. */
    name: "walk-world-other-list",
    path: "/profile/direction",
    routes: installProfileRoutes,
    ready: async (page) => {
      await openWorld(page);
      await walkLists(page).getByRole("radio", { name: "Not interested in" }).check();
      await page.getByRole("group", { name: "Not interested in" }).getByLabel("Logistics & Fulfillment").check();
      await walkLists(page).getByRole("radio", { name: "Interested in", exact: true }).check();
      await expect(page.locator(".walk-cards .select-card.is-other").first()).toBeVisible();
    },
  },
];

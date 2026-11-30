import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { msg } from "../../../src/test/msg";
import { mockGet } from "../../../tests/ux/fixtures";
import {
  googleWithSharedBenefitDetail,
  installCompanyProfileRoutes,
  researchedListFixture,
} from "../../../tests/ux/companiesHarness";
import type { MoveProofState } from "./state";

/* The Companies route (`features/company-profiles/`). Google sits in the
   dataset, so the roster draws both section heads ("Researched companies" and
   the "Other companies" group that is its own section) and a sector fold; its
   profile draws field labels, offer facts with their source chips and two
   benefit groups, one of them the shared sentences. Reddit's disputed ticker,
   in edit mode, draws the review choices with their sources. */
const routes = async (page: Page) => {
  await installCompanyProfileRoutes(page);
  await mockGet(page, "/api/company-profiles", (r) => r.fulfill({ json: researchedListFixture }));
  await mockGet(page, "/api/company-profiles/google", (r) => r.fulfill({ json: googleWithSharedBenefitDetail }));
};

/* The price chart draws after its chunk loads; a capture taken before that
   holds a loading bar in its place. */
const chartDrawn = async (page: Page) => {
  await expect(page.getByTestId("stock-panel").getByRole("img").first()).toHaveAttribute("aria-busy", "false");
};

const panel = (page: Page, heading: string) =>
  page.locator(".panel").filter({ has: page.getByRole("heading", { name: heading }) });

export const companies: MoveProofState[] = [
  {
    name: "companies-profile",
    path: "/company/google",
    routes,
    ready: async (page) => {
      await expect(page.getByRole("heading", { name: msg("profiles-roster-dataset") })).toBeVisible();
      await expect(page.getByRole("button", { name: msg("companies-model-other-companies") })).toBeVisible();
      await expect(panel(page, msg("profiles-offer-heading"))).toContainText(msg("vocab-source-reported"));
      await expect(page.getByRole("heading", { name: msg("profiles-benefits-shared") })).toBeVisible();
      await chartDrawn(page);
    },
  },
  {
    name: "companies-profile-review",
    path: "/company/reddit",
    routes,
    ready: async (page) => {
      await page.getByRole("button", { name: msg("profiles-company-profiles-view-enrich-fields") }).click();
      await expect(page.getByRole("button", { name: /Set Ticker to RDDT from SEC EDGAR/i })).toBeVisible();
      await expect(page.getByLabel(/Custom value for Ticker/i)).toBeVisible();
      await chartDrawn(page);
    },
  },
];

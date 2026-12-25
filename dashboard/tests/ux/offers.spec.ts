import AxeBuilder from "@axe-core/playwright";
import { expect, mockGet, test, type Page } from "./fixtures";
import { applicationCardFixture, applicationDetailFixture, jobFixture } from "../../src/test/fixtures";
import { detail, installBoardRoutes } from "./boardHarness";
import { msg } from "../../src/test/msg";
import type { KeptOffer } from "../../src/api";

/* An application at Offer shows its offer in the Workspace (docs/pay.md, "An
   application's offer"): the terms by the year, then what the posting states
   and what is estimated for the role, each under its own heading and never in
   one row. The offer here is from a private company, its equity valued at the
   valuation the person tests. */

const DAY = 24 * 60 * 60 * 1000;

const PURSUIT = {
  id: 10, job_id: 404, stage: "offer", priority: 3, notes: null, next_action: null,
  next_action_due: null, created_at: "2026-10-20T09:00:00Z", updated_at: "2026-11-29T09:00:00Z",
};

const ROLE = { ...jobFixture, id: 404, company: "openai", title: "Principal Product Manager, Research Platform", pursuit: PURSUIT };

function privateOffer(expiresAt: string): KeptOffer {
  return {
    id: 7,
    revision: 2,
    role: { job_id: 404, company: "openai", title: ROLE.title, stage: "offer" },
    terms: {
      company: "openai", listed: false, base: 310000, bonus_pct: null, vehicle: "rsu", grant_unit: "shares",
      grant: 4000, strike: null, price: null, vesting: [25, 25, 25, 25], sign_on: [50000, null],
    },
    currency: "USD",
    start_date: "2027-01-11",
    expires_at: expiresAt,
    notes: "Ask for a larger grant: the estimate's total range sits above this offer.",
    saved_at: "2026-12-01T09:00:00Z",
    comparison: {
      offer: {
        currency: "USD", base: 310000, bonus: null, equity: 250000, equity_missing: null,
        vesting_from: "you", valued: "entered", sign_on: 50000, total: 560000,
      },
      stated: {
        status: "compared", ref: "job:404:stated", basis: "base", currency: "USD", period: "year",
        checked_at: "2026-11-02T09:00:00Z",
        measure: { figure: "base", low: 240000, middle: 287000, high: 334000, offer: 310000, position: "within", difference: 23000 },
      },
      estimated: {
        status: "compared", ref: "job:404:estimate:roleband", source: "roleband", provider: null, provenance: "estimated",
        as_of: "2026-11-01", currency: "USD", level: "principal", place: "US",
        base: { figure: "base", low: 260000, middle: 300000, high: 340000, offer: 310000, position: "within", difference: 10000 },
        total: { figure: "total", low: 600000, middle: 700000, high: 800000, offer: 560000, position: "below", difference: -140000 },
      },
    },
  };
}

async function openOffer(page: Page, offers: KeptOffer[], placeCountries: string[] = []) {
  await installBoardRoutes(page);
  await mockGet(page, "/api/jobs/404", (route) => route.fulfill({ json: ROLE }));
  await mockGet(page, "/api/jobs/404/similar**", (route) => route.fulfill({ json: { scope: "cross", items: [] } }));
  await mockGet(page, "/api/applications/404/activity", (route) => route.fulfill({ json: { items: [] } }));
  await mockGet(page, "/api/applications/404", (route) => route.fulfill({ json: applicationDetailFixture({
    application: applicationCardFixture({
      job_id: 404, pursuit_id: 10, stage: "offer", company: "openai", title: ROLE.title,
      stage_since: new Date(Date.now() - 2 * DAY).toISOString(),
    }),
  }) }));
  await mockGet(page, "/api/offers", (route) => route.fulfill({ json: { offers, place_countries: placeCountries } }));
  await page.goto("/company/openai/job/404?tab=workspace");
  const block = detail(page).locator(".app-offer");
  if (offers.length) await expect(block.getByRole("table")).toBeVisible();
  return block;
}

const row = (scope: ReturnType<Page["locator"]>, name: string) => scope.getByRole("row").filter({ has: scope.page().getByRole("rowheader", { name, exact: true }) });

test("an offer with private-company equity reads its terms, then the stated and the estimated pay apart", async ({ page }) => {
  const block = await openOffer(page, [privateOffer(new Date(Date.now() + 2 * DAY + 3_600_000).toISOString())]);
  const table = block.getByRole("table");

  // The terms by the year: the private grant is valued, and says at which valuation.
  await expect(row(table, msg("offers-base"))).toContainText("$310,000");
  const equity = row(table, msg("offers-equity"));
  await expect(equity).toContainText("$250,000");
  await expect(equity).toContainText(msg("offers-valued", { valued: "entered" }));
  await expect(row(table, msg("offers-total"))).toContainText("$560,000");
  await expect(row(table, msg("offers-bonus"))).toContainText(msg("offers-not-given"));
  await expect(row(table, msg("offers-expires"))).toContainText(msg("offers-expires-in", { days: 2 }));

  // Two groups, each with its own heading and only its own figures.
  const stated = table.locator('tbody[data-kind="stated"]');
  const estimated = table.locator('tbody[data-kind="estimated"]');
  await expect(stated.getByRole("columnheader", { name: msg("offers-stated") })).toBeVisible();
  await expect(estimated.getByRole("columnheader", { name: msg("offers-estimated") })).toBeVisible();
  await expect(stated).toContainText("$240,000–$334,000");
  await expect(stated).toContainText(msg("offers-position", { position: "within" }));
  await expect(stated).not.toContainText("$260,000");
  await expect(stated).not.toContainText(msg("offers-range-total"));
  await expect(estimated).toContainText(msg("offers-estimated-by", { source: "roleband" }));
  await expect(estimated).toContainText("$260,000–$340,000");
  await expect(row(estimated, msg("offers-range-total"))).toContainText(msg("offers-position", { position: "below" }));
  await expect(estimated).not.toContainText("$240,000");

  // The negotiation notes sit beside the numbers.
  const notes = block.getByLabel(msg("offers-notes"));
  await expect(notes).toHaveValue(/larger grant/);
  // They wear the box of the Workspace's other text field, not the browser's.
  // That field shows its box once it holds a word.
  const box = (el: Element) => {
    const { backgroundColor, borderTopColor, borderTopWidth, borderTopLeftRadius, color, fontSize } = getComputedStyle(el);
    return { backgroundColor, borderTopColor, borderTopWidth, borderTopLeftRadius, color, fontSize };
  };
  const field = page.getByRole("textbox", { name: msg("applications-comment-label"), exact: true });
  await field.fill("Called the recruiter");
  await field.blur();
  expect(await notes.evaluate(box)).toEqual(await field.evaluate(box));

  const scan = await new AxeBuilder({ page }).include(".app-offer").analyze();
  expect(scan.violations.map((v) => v.id)).toEqual([]);
});

test("a private grant with no valuation says what it needs, and the total is not guessed", async ({ page }) => {
  const offer = privateOffer(new Date(Date.now() - DAY).toISOString());
  offer.comparison.offer = { ...offer.comparison.offer!, equity: null, equity_missing: "valuation", valued: null, total: null };
  offer.comparison.stated = { ...offer.comparison.stated, status: "not_stated", ref: null, basis: null, measure: null };
  offer.comparison.estimated = {
    ...offer.comparison.estimated,
    total: { ...offer.comparison.estimated.total!, offer: null, position: null, difference: null },
  };
  const block = await openOffer(page, [offer]);
  const table = block.getByRole("table");

  await expect(row(table, msg("offers-equity"))).toContainText(msg("offers-equity-missing", { what: "valuation", currency: "USD" }));
  await expect(row(table, msg("offers-total"))).toContainText(msg("offers-not-given"));
  await expect(row(table, msg("offers-expires"))).toContainText(msg("offers-expired"));
  await expect(table.locator('tbody[data-kind="stated"]')).toContainText(msg("offers-stated-none"));
  // The estimate's base is still compared; its total range stands unplaced.
  const estimated = table.locator('tbody[data-kind="estimated"]');
  await expect(row(estimated, msg("offers-range-base"))).toContainText(msg("offers-position", { position: "within" }));
  for (const position of ["below", "within", "above"]) {
    await expect(row(estimated, msg("offers-range-total"))).not.toContainText(msg("offers-position", { position }));
  }
});

test("a new offer for a person whose places are in the UK starts in pounds", async ({ page }) => {
  const block = await openOffer(page, [], ["uk"]);
  await block.getByRole("button", { name: msg("offers-record") }).click();
  await expect(page.getByRole("textbox", { name: msg("offers-field-currency") })).toHaveValue("GBP");
});

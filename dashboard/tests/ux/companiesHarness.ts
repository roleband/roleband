import type { Page } from "./fixtures";
import { mockGet } from "./fixtures";
import type { CompanyPrices, CompanyProfileDetail, CompanyProfileList } from "../../src/api";
import {
  companyCardFixture,
  companyProfileFieldsFixture,
  facetsFixture,
  jobFixture,
  jobListFixture,
  levelGuideFixture,
  notificationsFixture,
  profileFieldFixture,
  profileSectorOrderFixture,
  statsFixture,
  statusFixture,
  PLUGIN_SOURCE,
  PLUGIN_ATTRIBUTION,
  PLUGIN_NAME,
  OUR_SECTION,
  PLUGIN_SECTION,
} from "../../src/test/fixtures";

// Company Profiles: resolved values must be shown WITH their provenance, and a
// disagreement between sources must surface as a conflict — not be silently
// dropped. The Reddit fixture is that case: one source gives a ticker while
// another still says private (identity disputes are among RoleBand's own
// sources).
// Both outside the dataset, so they share the one group that opens on landing:
// these specs are about a profile, and the roster's folds have their own below.
export const listFixture = {
  attribution: PLUGIN_ATTRIBUTION,
  sectors: profileSectorOrderFixture,
  items: [
    {
      slug: "google", display_name: "Google", logo_url: null, brand_color: null, is_public: true, ticker: "GOOG",
      equity_vehicle: "rsu", headcount: 258750,
      data_health: "ok", conflict_fields: [], mapped_levels: 5, sectors: [], in_dataset: false,
      price: 213.95, change_pct: -0.48, currency: "USD", price_as_of: "2026-07-13",
    },
    {
      slug: "reddit", display_name: "Reddit", logo_url: null, brand_color: null, is_public: true, ticker: "RDDT",
      equity_vehicle: "options", headcount: 1820,
      data_health: "conflict", conflict_fields: ["ticker", "is_public"],
      mapped_levels: 3, sectors: [], in_dataset: false,
      price: 168.4, change_pct: 1.21, currency: "USD", price_as_of: "2026-07-13",
    },
  ],
} satisfies CompanyProfileList;

export const prices = (slug: string, ticker: string, price: number, change: number) => ({
  slug, range: "3m", currency: "USD",
  latest: { ticker, price, currency: "USD", change_abs: Math.sign(change), change_pct: change, as_of: "2026-07-13" },
  bars: [
    { date: "2026-07-10", open: price - 3, high: price + 1, low: price - 4, close: price - 2, volume: 1 },
    { date: "2026-07-13", open: price - 2, high: price + 2, low: price - 3, close: price, volume: 1 },
  ],
  attribution: "Price data: Tiingo",
  feed_configured: true,
} satisfies CompanyPrices);

const field = profileFieldFixture;

export const googleDetail = {
  slug: "google", display_name: "Google", logo_url: null, brand_color: null, data_health: "ok", needs_review: [],
  fields: companyProfileFieldsFixture({ is_public: field(true), ticker: field("GOOG"), headcount: field(258750) }),
  comp_levels: [{
    level_label: "L7", band: "principal", currency: "USD", tc_median: 907556,
    base_amount: 315444, stock_amount: 499333, bonus_amount: 92778,
    base_pct: 0.3476, stock_pct: 0.5502, bonus_pct: 0.1022,
    source: PLUGIN_SOURCE, source_url: "https://pay.example/x",
  }],
  benefits: [{ category: "retirement_financial", items: [
    { name: "401k", benefit_type: "us_401k", value_usd: 9750, value_text: null, description: null,
      source: PLUGIN_SOURCE, provider: PLUGIN_SOURCE, builtin: false, kind: "provider", country: null,
      reviewed: false, mentions: 0, wordings: [] },
  ]}],
  level_base: [],
  benefit_notes: [],
  offer_policy: {
    verified_on: "2026-10-09",
    facts: [
      { fact: "equity_rule", value: "dollar_grant_by_level", stated_by: "estimated" },
      { fact: "bonus_rule", value: "pct_of_base", stated_by: "employer" },
      { fact: "annual_refresh", value: null, stated_by: null },
    ],
    unknown_fields: [],
  },
  comp_notes: null, open_roles: 3,
  /* Five US cities rather than one, and under TOP_N (6) so no section
     collapses. A single-item list cannot exercise the offices list's COLUMNS:
     one item is one column at every width, so a column regression would be
     invisible here. */
  locations: [
    {
      city: "Mountain View, CA", open_count: 2, groups: ["silicon_valley", "united_states"],
      is_hq: true, country: "united_states",
    },
    {
      city: "Sunnyvale, CA", open_count: 2, groups: ["silicon_valley", "united_states"],
      is_hq: false, country: "united_states",
    },
    {
      city: "New York, NY", open_count: 1, groups: ["new_york", "united_states"],
      is_hq: false, country: "united_states",
    },
    {
      city: "Seattle, WA", open_count: 1, groups: ["seattle", "united_states"],
      is_hq: false, country: "united_states",
    },
    {
      city: "Austin, TX", open_count: 1, groups: ["austin", "united_states"],
      is_hq: false, country: "united_states",
    },
    { city: "London, UK", open_count: 1, groups: ["london", "uk"], is_hq: false, country: "uk" },
  ],
  attribution: PLUGIN_ATTRIBUTION,
  source_names: { [PLUGIN_SOURCE]: PLUGIN_NAME },
  // The plugin answers pay and benefits, never identity.
  sources: { pay: PLUGIN_SECTION, benefits: PLUGIN_SECTION, company_size: OUR_SECTION },
  // A followed company.
  unfollowed: false,
} satisfies CompanyProfileDetail;

const SEC_TICKER = {
  source: "sec_edgar", rank: 80,
  value: "RDDT", observed_at: "2026-07-14T00:00:00Z",
};
const AGG_TICKER = {
  source: "reported", rank: 55,
  value: null, observed_at: "2026-07-14T00:00:00Z",
};

export const redditDetail = {
  slug: "reddit", display_name: "Reddit", logo_url: null, brand_color: null, data_health: "conflict",
  fields: companyProfileFieldsFixture({
    is_public: field(true, {
      source: "sec_edgar", 
      conflicts: [{ source: "reported", value: false, observed_at: "2026-07-14T00:00:00Z" }],
    }),
    ticker: field("RDDT", {
      source: "sec_edgar", 
      conflicts: [{ source: "reported", value: null, observed_at: "2026-07-14T00:00:00Z" }],
    }),
  }),
  comp_levels: [{
    level_label: "IC5", band: "staff", currency: "USD", tc_median: 567618,
    base_amount: 296000, stock_amount: 271618, bonus_amount: 0,
    base_pct: 0.522, stock_pct: 0.478, bonus_pct: 0,
    source: PLUGIN_SOURCE, source_url: "https://pay.example/y",
  }],
  benefits: [], level_base: [], benefit_notes: [], offer_policy: null, comp_notes: null, open_roles: 2, locations: [],
  // A company whose health is "conflict" has a worklist to match — the two
  // sources above, offered as the choice that settles the field.
  needs_review: [{
    field: "ticker", reason: "conflict", current: "RDDT",
    suggestion: SEC_TICKER,
    candidates: [SEC_TICKER, AGG_TICKER],
  }],
  attribution: PLUGIN_ATTRIBUTION,
  source_names: { [PLUGIN_SOURCE]: PLUGIN_NAME },
  // The plugin answers pay and benefits, never identity.
  sources: { pay: PLUGIN_SECTION, benefits: PLUGIN_SECTION, company_size: OUR_SECTION },
  // A followed company.
  unfollowed: false,
} satisfies CompanyProfileDetail;

/** The same two companies with Google in the dataset: the roster draws the
 *  "Researched companies" section with a sector fold, and "Other companies"
 *  as a group that is its own section. */
export const researchedListFixture = {
  ...listFixture,
  items: listFixture.items.map((item) =>
    item.slug === "google" ? { ...item, in_dataset: true, sectors: ["faang"] } : item),
} satisfies CompanyProfileList;

/** Google with a sentence said of several benefits, its own benefit group. */
export const googleWithSharedBenefitDetail = {
  ...googleDetail,
  benefit_notes: [{ text: "Medical, Dental, and Vision Coverage", mentions: 27, benefit_types: ["medical_insurance"] }],
} satisfies CompanyProfileDetail;

/** The Companies route with Google and Reddit, both outside the dataset. */
export async function installCompanyProfileRoutes(page: Page) {
  await mockGet(page, "/api/stats", (r) => r.fulfill({ json: statsFixture }));
  await mockGet(page, "/api/status", (r) => r.fulfill({ json: statusFixture }));
  await mockGet(page, "/api/facets**", (r) => r.fulfill({ json: facetsFixture }));
  await mockGet(page, "/api/notifications**", (r) => r.fulfill({ json: notificationsFixture }));
  await mockGet(page, "/api/jobs/*/similar**", (r) => r.fulfill({ json: { scope: "cross", items: [] } }));
  await mockGet(page, "/api/jobs/101", (r) => r.fulfill({ json: jobFixture }));
  await mockGet(page, "/api/jobs?**", (r) => r.fulfill({ json: jobListFixture }));
  await mockGet(page, "/api/company-profiles", (r) => r.fulfill({ json: listFixture }));
  await mockGet(page, "/api/statistics/levels", (r) => r.fulfill({ json: levelGuideFixture }));
  await mockGet(page, "/api/company-profiles/google/prices**", (r) =>
    r.fulfill({ json: prices("google", "GOOG", 213.95, -0.48) }));
  await mockGet(page, "/api/company-profiles/reddit/prices**", (r) =>
    r.fulfill({ json: prices("reddit", "RDDT", 168.4, 1.21) }));
  await mockGet(page, "/api/company-profiles/google", (r) => r.fulfill({ json: googleDetail }));
  await mockGet(page, "/api/company-profiles/reddit", (r) => r.fulfill({ json: redditDetail }));
  await mockGet(page, "/api/companies/*/card", (r) =>
    r.fulfill({ json: companyCardFixture }));
}

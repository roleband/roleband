import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CompanyDirectoryStatus, CompanyDiscoveryCompany, CompanyDiscoveryState } from "../../api";
import { api } from "../../api";
import { AppProviders } from "../../context/AppProviders";
import { statsFixture, statusFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { setReducedMotion } from "../../test/reducedMotion";
import { ToastProvider } from "../../ui/Toast";
import { CompaniesDataProvider } from "./CompaniesData";
import { CompaniesSection } from "./CompaniesSection";

/* The register's index jumps to a section: smoothly, unless the person asked
 * for reduced motion, and then at once. A sector and the end of the register
 * (Add more companies) each take the jump through their own code. */

vi.mock("../../api", () => ({
  api: {
    companyDiscovery: vi.fn(),
    companyOpenCounts: vi.fn(),
    searchCompanyDirectory: vi.fn(),
    companyDirectoryStatus: vi.fn(),
    setCompanySelection: vi.fn(),
    syncTargets: vi.fn(),
    status: vi.fn(),
    stats: vi.fn(),
    compareSelection: vi.fn().mockResolvedValue({ job_ids: [] }),
    setCompareSelection: vi.fn((_scope: string, jobIds: number[]) => Promise.resolve({ job_ids: jobIds })),
  },
}));

const company = (slug: string, over: Partial<CompanyDiscoveryCompany> = {}): CompanyDiscoveryCompany => ({
  slug,
  display: slug[0].toUpperCase() + slug.slice(1),
  careers_url: "https://example.com/careers",
  sectors: ["faang"],
  aliases: [],
  connector_state: "live",
  parked_reason: null,
  selectable: true,
  tracked: false,
  enabled: false,
  visible: true,
  builtin: true,
  curated: true,
  directory: false,
  directed: false, scan_on_schedule: false, wall: null,
  consented: false,
  status: null,
  ...over,
});

const state: CompanyDiscoveryState = {
  reads_waiting: [],
  sectors: [{ slug: "faang", company_count: 2, ready_count: 0, selected_count: 0 }],
  companies: [company("google"), company("apple")],
};

const noSet: CompanyDirectoryStatus = {
  size: 0, following: false, since: null, checked: 0, to_check: 0, with_roles: 0, waiting_for_power: false,
};

/** Each scroll the page was asked for, and how. */
let scrolls: { behavior: ScrollBehavior | undefined }[];

beforeEach(() => {
  vi.clearAllMocks();
  scrolls = [];
  Element.prototype.scrollIntoView = vi.fn((arg?: boolean | ScrollIntoViewOptions) => {
    scrolls.push({ behavior: typeof arg === "object" ? arg.behavior : undefined });
  });
  vi.mocked(api.companyDiscovery).mockResolvedValue(state);
  vi.mocked(api.companyOpenCounts).mockResolvedValue({
    counts: {}, not_counted: {}, unplaced: {}, unsorted: {}, last_read: {},
  });
  vi.mocked(api.companyDirectoryStatus).mockResolvedValue(noSet);
  vi.mocked(api.syncTargets).mockResolvedValue({ companies: [], freshness_max_hours: 26 });
  vi.mocked(api.stats).mockResolvedValue(statsFixture);
  vi.mocked(api.status).mockResolvedValue(statusFixture);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function renderRegister() {
  render(
    <MemoryRouter initialEntries={["/settings/companies"]}>
      <AppProviders>
        <ToastProvider>
          <CompaniesDataProvider>
            <CompaniesSection />
          </CompaniesDataProvider>
        </ToastProvider>
      </AppProviders>
    </MemoryRouter>,
  );
  await screen.findByRole("checkbox", { name: "Apple" });
  await act(async () => {});
}

const indexEntry = (name: RegExp | string) =>
  within(screen.getByRole("navigation", { name: msg("companies-index-sectors-aria") })).getByRole("button", { name });

describe("jumping from the register's index", () => {
  it.each([
    ["a sector", /FAANG/, false],
    ["the end of the register", msg("companies-index-add-more-companies"), true],
  ])("takes %s there with a smooth scroll", async (_where, name, endOfRegister) => {
    setReducedMotion(false);
    await renderRegister();

    await userEvent.click(indexEntry(name));

    expect(scrolls.length).toBeGreaterThan(0);
    expect(scrolls.map((scroll) => scroll.behavior), "every scroll of the jump").toEqual(scrolls.map(() => "smooth"));
    expect(document.activeElement, "the keyboard lands where the view does").toBe(
      endOfRegister
        ? screen.getByRole("heading", { name: msg("companies-index-add-more-companies") })
        : screen.getByRole("heading", { name: /FAANG/ }),
    );
  });

  it.each([
    ["a sector", /FAANG/],
    ["the end of the register", msg("companies-index-add-more-companies")],
  ])("takes %s there at once when the person asked for reduced motion", async (_where, name) => {
    setReducedMotion(true);
    await renderRegister();

    await userEvent.click(indexEntry(name));

    expect(scrolls.length).toBeGreaterThan(0);
    expect(scrolls.map((scroll) => scroll.behavior), "every scroll of the jump").toEqual(scrolls.map(() => "auto"));
  });
});

import { msg } from "../../test/msg";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CompanyDirectoryStatus, CompanyDiscoveryCompany, CompanyDiscoveryState } from "../../api";
import { api } from "../../api";
import { statsFixture, statusFixture } from "../../test/fixtures";
import { AppProviders } from "../../context/AppProviders";
import { ToastProvider } from "../../ui/Toast";
import type { NamedCompany } from "../../routing/setupMode";
import { SetupCompanies } from "./SetupCompanies";

/* First-run setup's companies step. Its two wider answers are the register's
   own bulk follows, so what is held here is the order of things: nothing is
   followed without the confirmation the register asks, the words of that
   confirmation are what is recorded as consent, a cancel keeps the person on
   the step, and the profile is saved only once every asked follow is
   answered yes. */

vi.mock("../../api", () => ({
  api: {
    companyDiscovery: vi.fn(),
    companyOpenCounts: vi.fn(),
    searchCompanyDirectory: vi.fn(),
    companyDirectoryStatus: vi.fn(),
    followCompanyDirectory: vi.fn(),
    setCompanySelection: vi.fn(),
    syncTargets: vi.fn(),
    sync: vi.fn(),
    cancelSync: vi.fn(),
    status: vi.fn(),
    stats: vi.fn(),
    compareSelection: vi.fn().mockResolvedValue({ job_ids: [] }),
    setCompareSelection: vi.fn((_scope: string, jobIds: number[]) => Promise.resolve({ job_ids: jobIds })),
  },
}));

const company = (over: Partial<CompanyDiscoveryCompany>): CompanyDiscoveryCompany => ({
  slug: "acme",
  display: "Acme",
  careers_url: "https://example.com/careers",
  sectors: ["technology"],
  aliases: [],
  connector_state: "live",
  parked_reason: null,
  selectable: true,
  tracked: false,
  enabled: false,
  visible: true,
  builtin: true,
  curated: false,
  directory: false,
  directed: false, scan_on_schedule: false, wall: null,
  consented: false,
  status: null,
  ...over,
});

/* An install whose follows are not the curated list: two curated companies
   followed, one followed though not curated, one curated though not followed,
   and two named ones not followed, one of which limits collection, so
   following it needs consent. */
const STATE: CompanyDiscoveryState = {
  reads_waiting: [],
  sectors: [{ slug: "technology", company_count: 6, ready_count: 0, selected_count: 3 }],
  companies: [
    company({ slug: "apple", display: "Apple", curated: true, tracked: true, enabled: true }),
    company({ slug: "stripe", display: "Stripe", curated: true, tracked: true, enabled: true }),
    company({ slug: "figma", display: "Figma", tracked: true, enabled: true }),
    company({ slug: "datadog", display: "Datadog", curated: true }),
    company({ slug: "databricks", display: "Databricks" }),
    company({ slug: "google", display: "Google", wall: "robots" }),
  ],
};

const DIRECTORY: CompanyDirectoryStatus = {
  size: 10214, following: false, since: null, checked: 0, to_check: 10214, with_roles: 0, waiting_for_power: false,
};

let onStart: ReturnType<typeof vi.fn<() => Promise<void>>>;
let onBack: ReturnType<typeof vi.fn<() => void>>;

function renderStep(kept: { keptChoice?: string; onChoice?: (choice: string) => void; named?: NamedCompany[] } = {}) {
  return render(
    <MemoryRouter>
      <AppProviders>
        <ToastProvider>
          <SetupCompanies footClassName="walk-step-foot" saving={false} onBack={onBack} onStart={onStart} {...kept} />
        </ToastProvider>
      </AppProviders>
    </MemoryRouter>,
  );
}

const choose = (label: string) => userEvent.click(screen.getByRole("radio", { name: new RegExp(`^${label}`) }));
const start = () => userEvent.click(screen.getByRole("button", { name: msg("companies-setup-start", { choice: "no" }) }));
const dialogText = (dialog: HTMLElement) =>
  [within(dialog).getByRole("heading").textContent, ...within(dialog).getAllByText(/./, { selector: "p" })
    .map((p) => p.textContent)].join("\n\n");

beforeEach(() => {
  vi.clearAllMocks();
  onStart = vi.fn(() => Promise.resolve());
  onBack = vi.fn();
  vi.mocked(api.companyDiscovery).mockResolvedValue(STATE);
  vi.mocked(api.companyOpenCounts).mockResolvedValue({ counts: {}, not_counted: {}, unplaced: {}, unsorted: {}, last_read: {} });
  vi.mocked(api.searchCompanyDirectory).mockResolvedValue({ size: 0, match_count: 0, matches: [] });
  vi.mocked(api.companyDirectoryStatus).mockResolvedValue(DIRECTORY);
  vi.mocked(api.followCompanyDirectory).mockResolvedValue({ ...DIRECTORY, following: true, since: "2026-10-27T08:00:00Z" });
  vi.mocked(api.setCompanySelection).mockImplementation(async () => STATE);
  vi.mocked(api.syncTargets).mockResolvedValue({ companies: [], freshness_max_hours: 26 });
  vi.mocked(api.status).mockResolvedValue(statusFixture);
  vi.mocked(api.stats).mockResolvedValue(statsFixture);
});

describe("SetupCompanies", () => {
  it("names the companies followed now and starts on them by default, following nothing more", async () => {
    renderStep();

    const named = await screen.findByText("Apple");
    const list = named.closest("ul");
    // What is followed, whether or not it is on the curated list; a curated
    // company the install does not follow is not claimed.
    expect(list).toHaveTextContent("Stripe");
    expect(list).toHaveTextContent("Figma");
    expect(list).not.toHaveTextContent("Datadog");
    expect(list).not.toHaveTextContent("Databricks");
    expect(screen.getByRole("radio", { name: /^Well-known companies/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Well-known companies/ }))
      .toHaveAccessibleName(expect.stringContaining(msg("companies-setup-well-known-detail", { count: 3 })));

    await start();

    expect(onStart).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    expect(api.followCompanyDirectory).not.toHaveBeenCalled();
  });

  it("every listed company asks the register's question, records its words as consent, then starts", async () => {
    renderStep();
    await screen.findByText("Apple");
    await choose(msg("companies-setup-every-listed"));
    await start();

    const ask = await screen.findByRole("dialog");
    // The person has not answered yet: nothing is followed and nothing saved.
    expect(onStart).not.toHaveBeenCalled();
    const shown = dialogText(ask);
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-all", { count: 3 }) }));

    await waitFor(() => expect(api.setCompanySelection).toHaveBeenCalledTimes(1));
    const [sent, consents] = vi.mocked(api.setCompanySelection).mock.calls[0];
    expect([...sent.follow].sort()).toEqual(["databricks", "datadog", "google"]);
    expect(consents).toEqual([{ slug: "google", text: shown, locale: "en", scan_on_schedule: true }]);
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(api.followCompanyDirectory).not.toHaveBeenCalled();
  });

  it("a cancelled question keeps the person on the step, follows nothing and saves nothing", async () => {
    renderStep();
    await screen.findByText("Apple");
    await choose(msg("companies-setup-every-listed"));
    await start();

    const ask = await screen.findByRole("dialog");
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-keep", { curatedList: msg("shared-curated-list") }) }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    expect(onStart).not.toHaveBeenCalled();
    // The step is still there, ready to answer again.
    expect(screen.getByRole("button", { name: msg("companies-setup-start", { choice: "no" }) })).toBeEnabled();
  });

  it("every company asks one question, records its words as consent, follows the list and the rest, then starts", async () => {
    renderStep();
    await screen.findByText("Apple");
    await choose("Plus other companies");
    await start();

    const ask = await screen.findByRole("dialog", { name: msg("companies-follow-copy-follow-every-company-question") });
    expect(onStart).not.toHaveBeenCalled();
    expect(ask).toHaveTextContent(msg("companies-follow-copy-some-of-these-companies-limit"));
    expect(ask).toHaveTextContent(msg("companies-follow-copy-by-picking-this"));
    const shown = dialogText(ask);
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-every-company") }));

    await waitFor(() => expect(api.followCompanyDirectory).toHaveBeenCalledWith(true));
    expect(api.setCompanySelection).toHaveBeenCalledTimes(1);
    const [sent, consents] = vi.mocked(api.setCompanySelection).mock.calls[0];
    expect([...sent.follow].sort()).toEqual(["databricks", "datadog", "google"]);
    expect(consents).toEqual([{ slug: "google", text: shown, locale: "en", scan_on_schedule: true }]);
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    // One question for one choice: no second dialog follows the yes.
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("waits for the wider set to be saved before it starts", async () => {
    let land!: (status: CompanyDirectoryStatus) => void;
    vi.mocked(api.followCompanyDirectory).mockReturnValue(new Promise((resolve) => { land = resolve; }));
    renderStep();
    await screen.findByText("Apple");
    await choose("Plus other companies");
    await start();
    await userEvent.click(within(await screen.findByRole("dialog"))
      .getByRole("button", { name: msg("companies-follow-copy-follow-every-company") }));
    await waitFor(() => expect(api.followCompanyDirectory).toHaveBeenCalledWith(true));

    expect(onStart).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: msg("companies-setup-start", { choice: "yes" }) })).toBeDisabled();
    land({ ...DIRECTORY, following: true, since: "2026-10-27T08:00:00Z" });
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
  });

  it("stays on the step and says so when the wider set could not be followed, and Start tries it again", async () => {
    let refuse!: (reason: Error) => void;
    vi.mocked(api.followCompanyDirectory).mockReturnValueOnce(new Promise((_, reject) => { refuse = reject; }));
    renderStep();
    await screen.findByText("Apple");
    await choose("Plus other companies");
    const answerYes = async () => {
      await start();
      await userEvent.click(within(await screen.findByRole("dialog"))
        .getByRole("button", { name: msg("companies-follow-copy-follow-every-company") }));
    };
    await answerYes();
    await waitFor(() => expect(api.followCompanyDirectory).toHaveBeenCalledTimes(1));
    refuse(new Error("offline"));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      msg("companies-data-wider-market-failed", { direction: "start" }),
    );
    expect(onStart).not.toHaveBeenCalled();

    await answerYes();
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(api.followCompanyDirectory).toHaveBeenCalledTimes(2);
  });

  it("a cancelled every-company question follows nothing, starts no scan and stays on the step", async () => {
    renderStep();
    await screen.findByText("Apple");
    await choose("Plus other companies");
    await start();

    const ask = await screen.findByRole("dialog");
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-cancel") }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    expect(api.followCompanyDirectory).not.toHaveBeenCalled();
    expect(onStart).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: msg("companies-setup-start", { choice: "no" }) })).toBeEnabled();
  });

  it("every company with the whole list already followed asks without a consent and only starts the rest", async () => {
    const followed = STATE.companies.map((entry) => ({ ...entry, tracked: true, enabled: true }));
    vi.mocked(api.companyDiscovery).mockResolvedValue({ ...STATE, companies: followed });
    renderStep();
    await screen.findByText("Apple");
    await choose("Plus other companies");
    await start();

    const ask = await screen.findByRole("dialog", { name: msg("companies-follow-copy-follow-every-company-question") });
    expect(ask).not.toHaveTextContent(msg("companies-follow-copy-some-of-these-companies-limit"));
    expect(ask).not.toHaveTextContent(msg("companies-follow-copy-by-picking-this"));
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-every-company") }));

    await waitFor(() => expect(api.followCompanyDirectory).toHaveBeenCalledWith(true));
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
  });

  /* The companies the person named to their assistant are not asked for
     again: the step names them and Start follows them, asking first about a
     site that needs the person's agreement. */
  const NAMED = (slug: string, name: string, walled = false): NamedCompany => ({ slug, name, walled, directed: false });
  const followedBy = () => vi.mocked(api.setCompanySelection).mock.calls.flatMap(([sent]) => [...sent.follow]).sort();

  it("names the companies named to the assistant and follows them at Start, one in the register and one beyond it", async () => {
    renderStep({ named: [NAMED("databricks", "Databricks"), NAMED("monzo", "Monzo"), NAMED("stripe", "Stripe")] });
    await screen.findByText("Apple");
    // Stripe is followed already: it is not named again, nor followed twice.
    expect(screen.getByText(msg("companies-setup-named", { names: "Databricks and Monzo" }))).toBeVisible();

    await start();

    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(followedBy()).toEqual(["databricks", "monzo"]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.followCompanyDirectory).not.toHaveBeenCalled();
  });

  it("with nothing named, says nothing of it and follows nothing at Start", async () => {
    renderStep({ named: [] });
    await screen.findByText("Apple");
    // No sentence of the named-companies kind, whatever names it would hold.
    const [before, after] = msg("companies-setup-named", { names: "\u0000" }).split("\u0000");
    expect(screen.queryByText((text) => text.startsWith(before) && text.endsWith(after))).toBeNull();
    await start();
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(api.setCompanySelection).not.toHaveBeenCalled();
  });

  it("asks for the agreement a named company's site needs, records its words, then starts", async () => {
    renderStep({ named: [NAMED("google", "Google", true), NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await start();

    const ask = await screen.findByRole("dialog");
    // Monzo needs no agreement and is followed; Start waits on Google's answer.
    await waitFor(() => expect(followedBy()).toEqual(["monzo"]));
    expect(onStart).not.toHaveBeenCalled();
    const shown = dialogText(ask);
    expect(shown).toContain(msg("companies-follow-copy-follow", { display: "Google" }));
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-company", { display: "Google" }) }));

    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(followedBy()).toEqual(["google", "monzo"]);
    const google = vi.mocked(api.setCompanySelection).mock.calls.find(([sent]) => sent.follow.includes("google"))!;
    expect(google[1]).toEqual([expect.objectContaining({ slug: "google", locale: "en" })]);
  });

  it("a no to a named company's agreement leaves it unfollowed and still starts", async () => {
    renderStep({ named: [NAMED("google", "Google", true)] });
    await screen.findByText("Apple");
    await start();

    const ask = await screen.findByRole("dialog");
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-cancel") }));

    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(api.setCompanySelection).not.toHaveBeenCalled();
  });

  it("asks the set's question first, and follows the named companies only after its yes", async () => {
    renderStep({ named: [NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await choose(msg("companies-setup-every-listed"));
    await start();

    const ask = await screen.findByRole("dialog");
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-all", { count: 3 }) }));

    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(followedBy()).toEqual(["databricks", "datadog", "google", "monzo"]);
  });

  it("waits for the register before Start when companies were named, and offers the read again", async () => {
    vi.mocked(api.companyDiscovery).mockRejectedValueOnce(new Error("offline"));
    renderStep({ named: [NAMED("monzo", "Monzo")] });
    await screen.findByText(msg("companies-setup-load-failed"));
    const go = screen.getByRole("button", { name: msg("companies-setup-start", { choice: "no" }) });
    expect(go).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: msg("common-try-again") }));
    await screen.findByText("Apple");
    expect(go).toBeEnabled();
    await start();
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(followedBy()).toEqual(["monzo"]);
  });

  it("stays on the step when a named follow fails, and Start again follows only what is left", async () => {
    vi.mocked(api.setCompanySelection).mockImplementation(async (sent) => {
      if (sent.follow.includes("monzo")) throw new Error("offline");
      return STATE;
    });
    renderStep({ named: [NAMED("databricks", "Databricks"), NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await start();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      msg("companies-data-follow-failed", { direction: "follow", name: "Monzo" }),
    );
    expect(onStart).not.toHaveBeenCalled();

    vi.mocked(api.setCompanySelection).mockClear();
    vi.mocked(api.setCompanySelection).mockImplementation(async () => STATE);
    await start();
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a follow that fails while another company's agreement is asked keeps the step and says so", async () => {
    vi.mocked(api.setCompanySelection).mockImplementation(async (sent) => {
      if (sent.follow.includes("monzo")) throw new Error("offline");
      return STATE;
    });
    renderStep({ named: [NAMED("google", "Google", true), NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await start();

    const ask = await screen.findByRole("dialog");
    // Monzo's follow fails while Google's question is still open.
    await waitFor(() => expect(vi.mocked(api.setCompanySelection).mock.calls.some(([sent]) => sent.follow.includes("monzo"))).toBe(true));
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-company", { display: "Google" }) }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      msg("companies-data-follow-failed", { direction: "follow", name: "Monzo" }),
    );
    expect(onStart).not.toHaveBeenCalled();
  });

  it("a follow that fails again at the second Start keeps the step again", async () => {
    vi.mocked(api.setCompanySelection).mockImplementation(async (sent) => {
      if (sent.follow.includes("monzo")) throw new Error("offline");
      return STATE;
    });
    renderStep({ named: [NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await start();
    await screen.findByRole("alert");

    vi.mocked(api.setCompanySelection).mockClear();
    await start();
    await waitFor(() => expect(api.setCompanySelection).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      msg("companies-data-follow-failed", { direction: "follow", name: "Monzo" }),
    );
    expect(onStart).not.toHaveBeenCalled();
  });

  it("does not ask again about a named company the set's yes already follows", async () => {
    renderStep({ named: [NAMED("google", "Google", true), NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await choose(msg("companies-setup-every-listed"));
    await start();

    const ask = await screen.findByRole("dialog");
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-follow-all", { count: 3 }) }));
    await waitFor(() => expect(onStart).toHaveBeenCalledTimes(1));
    // One question, the set's; Google is followed by it, once, and Monzo after it.
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(followedBy().filter((slug) => slug === "google")).toEqual(["google"]);
    expect(followedBy()).toContain("monzo");
  });

  it("a cancelled set question follows no named company either", async () => {
    renderStep({ named: [NAMED("monzo", "Monzo")] });
    await screen.findByText("Apple");
    await choose(msg("companies-setup-every-listed"));
    await start();
    const ask = await screen.findByRole("dialog");
    await userEvent.click(within(ask).getByRole("button", { name: msg("companies-follow-copy-keep", { curatedList: msg("shared-curated-list") }) }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.setCompanySelection).not.toHaveBeenCalled();
    expect(onStart).not.toHaveBeenCalled();
  });

  /* A reload of setup's last step keeps the answer: the walk hands back the
     choice it kept for the tab, and is told of each new one. */
  it("opens on the choice kept for the tab, and hands on each new one", async () => {
    const onChoice = vi.fn();
    renderStep({ keptChoice: "listed", onChoice });
    await screen.findByText("Apple");
    expect(screen.getByRole("radio", { name: /^Every listed company/ })).toBeChecked();
    await choose("Plus other companies");
    expect(onChoice).toHaveBeenLastCalledWith("everything");
  });

  it("a kept choice the install no longer offers, or of another shape, opens on the default", async () => {
    vi.mocked(api.companyDirectoryStatus).mockResolvedValue({ ...DIRECTORY, following: true });
    const { unmount } = renderStep({ keptChoice: "everything" });
    await screen.findByText("Apple");
    expect(screen.queryByRole("radio", { name: /^Plus other companies/ })).toBeNull();
    expect(screen.getByRole("radio", { name: /^Well-known companies/ })).toBeChecked();
    await start();
    expect(api.followCompanyDirectory).not.toHaveBeenCalled();
    unmount();
    renderStep({ keptChoice: "all of them" });
    await screen.findByText("Apple");
    expect(screen.getByRole("radio", { name: /^Well-known companies/ })).toBeChecked();
  });

  it("names Settings as the place to follow single companies later, and Back goes back", async () => {
    renderStep();
    await screen.findByText("Apple");
    expect(screen.getByText(msg("companies-setup-later"))).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: msg("companies-setup-back") }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });
});

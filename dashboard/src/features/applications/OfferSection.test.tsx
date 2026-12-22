import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type KeptOffer } from "../../api";
import { ApiError } from "../../api/transport";
import { activate } from "../../copy/activate";
import { applicationCardFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { companyName } from "../../format";
import { fmtMoney } from "../../money";
import { ToastProvider } from "../../ui";
import { OfferDialog, offerFrom } from "./OfferDialog";
import { OfferSection } from "./OfferSection";
import { deadlineLeft, estimatedWhy, placement, statedWhy } from "./offerView";

/* The Offer block at Offer: its figures, the pay the posting states and the
 * pay estimated for the role, each under its own heading; another offer
 * beside it; the negotiation notes, saved against the revision read. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    offers: vi.fn(),
    writeOffer: vi.fn(),
    updateOffer: vi.fn(),
    removeOffer: vi.fn(),
    attachOffer: vi.fn(),
  },
}));

const NOW = new Date("2026-11-21T12:00:00Z");
const card = applicationCardFixture({ job_id: 101, company: "northwind", title: "Staff Product Manager", stage: "offer" });

const measure = (figure: "base" | "total", low: number, middle: number, high: number, offer: number | null,
                 position: "below" | "within" | "above" | null) => ({
  figure, low, middle, high, offer, position, difference: offer == null ? null : offer - middle,
});

function kept(over: Partial<KeptOffer> = {}): KeptOffer {
  return {
    id: 1,
    revision: 3,
    role: { job_id: 101, company: "northwind", title: "Staff Product Manager", stage: "offer" },
    terms: {
      company: "northwind", listed: false, base: 200_000, bonus_pct: 10, vehicle: "options", grant_unit: "shares",
      grant: 20_000, strike: 15, price: null, vesting: [25, 25, 25, 25], sign_on: [40_000, null],
    },
    currency: "USD",
    start_date: "2027-01-04",
    expires_at: "2026-11-23T23:59:59Z",
    notes: "Cite the posted band",
    saved_at: "2026-11-20T10:00:00Z",
    comparison: {
      offer: {
        currency: "USD", base: 200_000, bonus: 20_000, equity: 100_000, equity_missing: null,
        vesting_from: "you", valued: "entered", sign_on: 40_000, total: 320_000,
      },
      stated: {
        status: "compared", ref: "job:101:stated", basis: "base", currency: "USD", period: "year",
        checked_at: "2026-11-02T00:00:00Z", measure: measure("base", 180_000, 200_000, 220_000, 200_000, "within"),
      },
      estimated: {
        status: "compared", ref: "job:101:estimate:roleband", source: "roleband", provider: "levels",
        provenance: "measured", as_of: "2026-10-01", currency: "USD", level: "staff", place: "US",
        base: measure("base", 190_000, 210_000, 230_000, 200_000, "within"),
        total: measure("total", 260_000, 300_000, 360_000, 320_000, "within"),
      },
    },
    ...over,
  };
}

const contoso = kept({
  id: 2, revision: 1, notes: null, expires_at: null,
  role: { job_id: 202, company: "contoso", title: "Group Product Manager", stage: "offer" },
  comparison: {
    ...kept().comparison,
    stated: { status: "currency_differs", ref: "job:202:stated", basis: "base", currency: "EUR", period: "year",
              checked_at: null, measure: measure("base", 150_000, 165_000, 180_000, null, null) },
    estimated: { ...kept().comparison.estimated, status: "no_estimate", base: null, total: null, ref: null },
  },
});

function renderOffer() {
  return render(<ToastProvider><OfferSection card={card} now={NOW} /></ToastProvider>);
}

const table = () => screen.getByRole("table");
/** The rows under one of the table's group headings. */
const group = (name: string) => within(table()).getByText(name).closest("tbody") as HTMLElement;

beforeEach(() => {
  vi.mocked(api.offers).mockReset().mockResolvedValue({ offers: [kept(), contoso], place_countries: [] });
  vi.mocked(api.updateOffer).mockReset();
  vi.mocked(api.writeOffer).mockReset();
  vi.mocked(api.removeOffer).mockReset();
});

describe("OfferSection", () => {
  it("reads the offer against what the posting states and what is estimated, under headings of their own", async () => {
    renderOffer();
    await screen.findByRole("table");

    const stated = group(msg("offers-stated"));
    const estimated = group(msg("offers-estimated"));
    expect(stated).not.toBe(estimated);
    expect(within(stated).getByText(`${fmtMoney(180_000, "USD")}–${fmtMoney(220_000, "USD")}`)).toBeInTheDocument();
    expect(within(estimated).getByText(`${fmtMoney(260_000, "USD")}–${fmtMoney(360_000, "USD")}`)).toBeInTheDocument();
    // Neither group shows the other's range.
    expect(within(stated).queryByText(`${fmtMoney(260_000, "USD")}–${fmtMoney(360_000, "USD")}`)).toBeNull();
    expect(within(estimated).getByText(msg("offers-estimated-by", { source: "roleband" }))).toBeInTheDocument();
    // The private company's equity says which valuation values it.
    expect(screen.getByText(msg("offers-valued", { valued: "entered" }))).toBeInTheDocument();
    expect(screen.getByText(msg("offers-expires-in", { days: 2 }))).toBeInTheDocument();
  });

  it("shows a bonus percent typed without a base on its own, and a bonus with neither as not given", async () => {
    const noBase = kept();
    noBase.terms = { ...noBase.terms!, base: null, bonus_pct: 15 };
    noBase.comparison = { ...noBase.comparison, offer: { ...noBase.comparison.offer!, base: null, bonus: null } };
    vi.mocked(api.offers).mockResolvedValue({ offers: [noBase], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");
    const bonusRow = () => within(table()).getByRole("rowheader", { name: msg("offers-bonus") }).closest("tr") as HTMLElement;
    expect(within(bonusRow()).getByText(msg("offers-bonus-share", { pct: "15" }))).toBeInTheDocument();

    cleanup();
    const tiny = kept();
    tiny.terms = { ...tiny.terms!, base: null, bonus_pct: 0.004 };
    tiny.comparison = { ...tiny.comparison, offer: { ...tiny.comparison.offer!, base: null, bonus: null } };
    vi.mocked(api.offers).mockResolvedValue({ offers: [tiny], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");
    expect(within(bonusRow()).getByText(msg("offers-bonus-share", { pct: "0.004" }))).toBeInTheDocument();

    cleanup();
    const none = kept();
    none.terms = { ...none.terms!, base: null, bonus_pct: null };
    none.comparison = { ...none.comparison, offer: { ...none.comparison.offer!, base: null, bonus: null } };
    vi.mocked(api.offers).mockResolvedValue({ offers: [none], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");
    expect(within(bonusRow()).getByText(msg("offers-not-given"))).toBeInTheDocument();
  });

  it("puts a second offer beside the first, saying why its evidence is not compared", async () => {
    renderOffer();
    await screen.findByRole("table");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: msg("offers-compare") }), String(contoso.id));

    const heads = within(table()).getAllByRole("columnheader").map((head) => head.textContent ?? "");
    expect(heads.filter((text) => text.includes("Product Manager"))).toHaveLength(2);
    expect(screen.getByText(msg("offers-stated-currency", { currency: "EUR", offer: "USD" }))).toBeInTheDocument();
    expect(screen.getByText(msg("offers-estimated-none"))).toBeInTheDocument();
  });

  it("shows an estimate borrowed from another discipline as its range, places the offer nowhere and says why", async () => {
    const borrowed = kept({
      comparison: {
        ...kept().comparison,
        estimated: {
          ...kept().comparison.estimated, status: "family_borrowed",
          provenance: "Google L6 (built-in estimate, software_engineering)",
          base: measure("base", 190_000, 210_000, 230_000, null, null),
          total: measure("total", 260_000, 300_000, 360_000, null, null),
        },
      },
    });
    vi.mocked(api.offers).mockResolvedValue({ offers: [borrowed], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");

    const estimated = group(msg("offers-estimated"));
    expect(within(estimated).getByText(`${fmtMoney(190_000, "USD")}–${fmtMoney(230_000, "USD")}`)).toBeInTheDocument();
    expect(within(estimated).getByText(msg("offers-estimated-borrowed"))).toBeInTheDocument();
    for (const position of ["below", "within", "above"]) {
      expect(within(estimated).queryByText(msg("offers-position", { position }), { exact: false })).toBeNull();
    }
  });

  it("shows each year's sign-on as typed, a second year without a first", async () => {
    const terms = { ...kept().terms!, sign_on: [null, 50_000] as [number | null, number | null] };
    vi.mocked(api.offers).mockResolvedValue({ offers: [kept({ terms })], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");

    const row = (label: string) => within(table()).getByText(label).closest("tr") as HTMLElement;
    expect(within(row(msg("offers-field-sign-on-first"))).getByText(msg("offers-not-given"))).toBeInTheDocument();
    expect(within(row(msg("offers-field-sign-on-second"))).getByText(fmtMoney(50_000, "USD"))).toBeInTheDocument();
  });

  it("says it is reading the offers while they load", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(api.offers).mockReturnValue(new Promise(() => {}));
      renderOffer();
      await vi.advanceTimersByTimeAsync(500);
      expect(screen.getByText(msg("offers-loading"))).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps notes typed while an earlier save was under way, and saves them next", async () => {
    let answer!: (value: { offer: KeptOffer }) => void;
    vi.mocked(api.updateOffer)
      .mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }))
      .mockResolvedValueOnce({ offer: kept({ revision: 5, notes: "A, then B" }) });
    renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "A");
    await userEvent.tab();
    await userEvent.type(notes, ", then B");

    answer({ offer: kept({ revision: 4, notes: "A" }) });
    await waitFor(() => expect(api.updateOffer).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(notes).toHaveValue("A, then B"));
    await userEvent.tab();
    await waitFor(() => expect(api.updateOffer).toHaveBeenLastCalledWith(101, { revision: 4, notes: "A, then B" }));
  });

  it("saves notes typed after a save still under way as the page closes, on the revision that save returns", async () => {
    let answer!: (value: { offer: KeptOffer }) => void;
    vi.mocked(api.updateOffer)
      .mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }))
      .mockResolvedValueOnce({ offer: kept({ revision: 5, notes: "A, then B" }) });
    const view = renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "A");
    await userEvent.tab();
    await userEvent.type(notes, ", then B");
    view.unmount();
    expect(api.updateOffer).toHaveBeenCalledTimes(1);

    answer({ offer: kept({ revision: 4, notes: "A" }) });
    await waitFor(() => expect(api.updateOffer).toHaveBeenCalledTimes(2));
    expect(api.updateOffer).toHaveBeenLastCalledWith(101, { revision: 4, notes: "A, then B" });
  });

  it("saves notes typed in a box still focused when the page closes, and sends nothing when none were typed", async () => {
    vi.mocked(api.updateOffer).mockResolvedValue({ offer: kept({ revision: 4, notes: "Ask about the refresh" }) });
    const untouched = renderOffer();
    await screen.findByRole("textbox", { name: msg("offers-notes") });
    untouched.unmount();
    await Promise.resolve();
    expect(api.updateOffer).not.toHaveBeenCalled();

    const typed = renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "Ask about the refresh");
    expect(notes).toHaveFocus();
    typed.unmount();

    await waitFor(() => expect(api.updateOffer).toHaveBeenCalledExactlyOnceWith(101, { revision: 3, notes: "Ask about the refresh" }));
  });

  it("names the role and keeps the notes when the save on leaving fails, and saves them on the next visit", async () => {
    vi.mocked(api.updateOffer).mockRejectedValueOnce(new Error("offline"));
    const page = (shown: boolean) => <ToastProvider>{shown && <OfferSection card={card} now={NOW} />}</ToastProvider>;
    const view = render(page(true));
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "Ask about the refresh");
    view.rerender(page(false));

    await waitFor(() =>
      expect(document.body).toHaveTextContent(msg("applications-capture-failed-on", { title: "Staff Product Manager" })));

    vi.mocked(api.updateOffer).mockResolvedValueOnce({ offer: kept({ revision: 4, notes: "Ask about the refresh" }) });
    view.rerender(page(true));
    const back = await screen.findByRole("textbox", { name: msg("offers-notes") });
    expect(back).toHaveValue("Ask about the refresh");
    await userEvent.click(back);
    await userEvent.tab();
    await waitFor(() => expect(api.updateOffer).toHaveBeenLastCalledWith(101, { revision: 3, notes: "Ask about the refresh" }));
  });

  it("reads the offer only once the last visit's notes are saved, so they are shown and saved over", async () => {
    let answer!: (value: { offer: KeptOffer }) => void;
    vi.mocked(api.updateOffer).mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
    const first = renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "A");
    first.unmount();
    await waitFor(() => expect(api.updateOffer).toHaveBeenCalledTimes(1));

    const saved = kept({ revision: 4, notes: "A" });
    vi.mocked(api.offers).mockClear();
    renderOffer();
    await Promise.resolve();
    expect(api.offers).not.toHaveBeenCalled();
    vi.mocked(api.offers).mockResolvedValue({ offers: [saved], place_countries: [] });
    vi.mocked(api.updateOffer).mockResolvedValueOnce({ offer: kept({ revision: 5, notes: "A, then B" }) });
    answer({ offer: saved });

    const back = await screen.findByRole("textbox", { name: msg("offers-notes") });
    expect(back).toHaveValue("A");
    await userEvent.type(back, ", then B");
    await userEvent.tab();
    await waitFor(() => expect(api.updateOffer).toHaveBeenLastCalledWith(101, { revision: 4, notes: "A, then B" }));
  });

  it("names each role in the compare menu, so two offers at one company stay apart", async () => {
    const second = kept({ id: 3, revision: 1, role: { job_id: 303, company: "northwind", title: "Principal Product Manager", stage: "offer" } });
    vi.mocked(api.offers).mockResolvedValue({ offers: [kept(), second, contoso], place_countries: [] });
    renderOffer();
    const menu = await screen.findByRole("combobox", { name: msg("offers-compare") });
    const labels = within(menu).getAllByRole("option").map((option) => option.textContent);

    expect(labels).toContain(msg("offers-compare-role", { company: companyName("northwind"), title: "Principal Product Manager" }));
    expect(labels).toContain(msg("offers-compare-role", { company: companyName("contoso"), title: "Group Product Manager" }));
    expect(new Set(labels).size).toBe(labels.length);
  });

  it("opens Edit on the offer the notes save returned, so the form keeps the notes just typed", async () => {
    let answer!: (value: { offer: KeptOffer }) => void;
    vi.mocked(api.updateOffer).mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    vi.mocked(api.writeOffer).mockImplementation(async (_id, write) => ({ offer: kept({ revision: 5, notes: write.notes }) }));
    renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "Ask for 15% more base");
    // Clicking Edit leaves the notes: their save starts and is still under way.
    await userEvent.click(screen.getByRole("button", { name: msg("offers-edit") }));
    expect(api.updateOffer).toHaveBeenCalledWith(101, { revision: 3, notes: "Ask for 15% more base" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    answer({ offer: kept({ revision: 4, notes: "Ask for 15% more base" }) });
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: msg("offers-save") }));

    expect(api.writeOffer).toHaveBeenCalledWith(101, expect.objectContaining({ revision: 4, notes: "Ask for 15% more base" }));
  });

  it("saves the notes against the revision read, and reads the offer again when it moved", async () => {
    vi.mocked(api.updateOffer).mockRejectedValueOnce(new ApiError("moved", 409, "offer-moved", { current: 4, expected: 3 }));
    renderOffer();
    const notes = await screen.findByRole("textbox", { name: msg("offers-notes") });
    await userEvent.clear(notes);
    await userEvent.type(notes, "Ask for 15% more base");
    await userEvent.tab();

    expect(api.updateOffer).toHaveBeenCalledWith(101, { revision: 3, notes: "Ask for 15% more base" });
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-offer-moved"));
    await waitFor(() => expect(api.offers).toHaveBeenCalledTimes(2));
  });

  it("keeps a removed offer gone when reading the list again fails", async () => {
    vi.mocked(api.removeOffer).mockResolvedValue({ deleted: true, id: 1 });
    renderOffer();
    await userEvent.click(await screen.findByRole("button", { name: msg("offers-remove") }));
    vi.mocked(api.offers).mockRejectedValue(new Error("offline"));
    const confirm = screen.getByRole("group", { name: msg("offers-remove-confirm") });
    await userEvent.click(within(confirm).getByRole("button", { name: msg("offers-remove") }));

    expect(api.removeOffer).toHaveBeenCalledWith(101, 3);
    expect(await screen.findByText(msg("offers-none"))).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: msg("offers-notes") })).not.toBeInTheDocument();
  });

  it("offers the Stock tab's offer to a role that has none", async () => {
    const stock = kept({ id: 9, revision: 2, role: null });
    vi.mocked(api.offers).mockResolvedValue({ offers: [stock], place_countries: [] });
    vi.mocked(api.attachOffer).mockResolvedValue({ offer: kept({ id: 9, revision: 3 }) });
    renderOffer();

    expect(await screen.findByText(msg("offers-none"))).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: msg("offers-use-stock") }));

    expect(api.attachOffer).toHaveBeenCalledWith(101, 2);
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });
});

describe("offerFrom", () => {
  const fields = {
    currency: "usd", base: "200000", bonus: "", signOn: ["40000", ""] as [string, string], vehicle: "rsu" as const,
    unit: "dollars" as const, grant: "400000", strike: "12", price: "", listed: true,
    vesting: ["10", "20", "", ""] as [string, string, string, string], start: "", expires: "2026-11-23",
  };

  it("sends blanks as not given, never zero, and the deadline as the end of the day picked", () => {
    const sent = offerFrom(fields, card, null)!;
    expect(sent.revision).toBe(0);
    expect(sent.currency).toBe("USD");
    expect(sent.terms.bonus_pct).toBeNull();
    expect(sent.terms.sign_on).toEqual([40_000, null]);
    // RSUs have no strike, and trailing empty years are no part of the schedule.
    expect(sent.terms.strike).toBeNull();
    expect(sent.terms.vesting).toEqual([10, 20]);
    const deadline = new Date(sent.expires_at!);
    expect([deadline.getDate(), deadline.getHours(), deadline.getMinutes()]).toEqual([23, 23, 59]);
  });

  it("sends nothing while a figure or the currency cannot be read", () => {
    expect(offerFrom({ ...fields, base: "-5" }, card, null)).toBeNull();
    expect(offerFrom({ ...fields, base: "lots" }, card, null)).toBeNull();
    expect(offerFrom({ ...fields, currency: "dollars" }, card, null)).toBeNull();
  });

  it("leaves out a share price typed before the grant became dollars of RSUs", () => {
    const sent = offerFrom({ ...fields, price: "lots" }, card, null);
    expect(sent?.terms.price).toBeNull();
    expect(offerFrom({ ...fields, unit: "shares", price: "lots" }, card, null)).toBeNull();
    expect(offerFrom({ ...fields, unit: "shares", price: "30" }, card, null)?.terms.price).toBe(30);
  });

  it("sends nothing while a figure is more than the offer holds", () => {
    expect(offerFrom({ ...fields, bonus: "1001" }, card, null)).toBeNull();
    expect(offerFrom({ ...fields, vesting: ["101", "", "", ""] }, card, null)).toBeNull();
    expect(offerFrom({ ...fields, base: "10000000000000" }, card, null)).toBeNull();
    // The most each holds is still taken.
    const most = offerFrom({ ...fields, bonus: "1000", vesting: ["100", "", "", ""], base: "9999999999999" }, card, null);
    expect([most?.terms.bonus_pct, most?.terms.vesting, most?.terms.base]).toEqual([1000, [100], 9_999_999_999_999]);
  });

  it("keeps a figure and the deadline as they were when their fields are left as opened", async () => {
    const terms = { ...kept().terms!, strike: 0.00001 };
    const offer = kept({ terms, expires_at: "2026-11-24T07:59:59Z" });
    const onSubmit = vi.fn(async () => true);
    render(<ToastProvider><OfferDialog card={card} offer={offer} placeCountries={[]} onCancel={vi.fn()} onSubmit={onSubmit} /></ToastProvider>);
    const base = screen.getByRole("textbox", { name: msg("offers-field-base") });
    await userEvent.clear(base);
    await userEvent.type(base, "210000");
    await userEvent.click(screen.getByRole("button", { name: msg("offers-save") }));

    const [sent] = onSubmit.mock.calls[0] as unknown as [ReturnType<typeof offerFrom>];
    expect(sent?.terms.base).toBe(210_000);
    // The form shows four places and a day; neither rounds what was kept.
    expect(sent?.terms.strike).toBe(0.00001);
    expect(sent?.expires_at).toBe("2026-11-24T07:59:59Z");
  });

  it("names the revision of the offer it edits and keeps its notes", () => {
    const sent = offerFrom(fields, card, kept())!;
    expect(sent.revision).toBe(3);
    expect(sent.notes).toBe("Cite the posted band");
  });
});

describe("OfferDialog", () => {
  it("says beside a figure it cannot read why the offer was not saved", async () => {
    const onSubmit = vi.fn(async () => true);
    render(<ToastProvider><OfferDialog card={card} offer={null} placeCountries={[]} onCancel={vi.fn()} onSubmit={onSubmit} /></ToastProvider>);
    const base = screen.getByRole("textbox", { name: msg("offers-field-base") });
    await userEvent.type(base, "lots");
    await userEvent.click(screen.getByRole("button", { name: msg("offers-save") }));

    expect(onSubmit).not.toHaveBeenCalled();
    const why = screen.getByText(msg("offers-figure-invalid"));
    expect(why).toBeVisible();
    expect(why).not.toHaveClass("sr-only");
    expect(base).toHaveAttribute("aria-invalid", "true");
    expect(base).toHaveAccessibleDescription(msg("offers-figure-invalid"));
    // A figure that reads is told nothing.
    expect(screen.getByRole("textbox", { name: msg("offers-field-bonus") })).not.toHaveAttribute("aria-describedby");
  });

  it("says the most a bonus or a year of vesting holds when one is over it", async () => {
    const onSubmit = vi.fn(async () => true);
    render(<ToastProvider><OfferDialog card={card} offer={null} placeCountries={[]} onCancel={vi.fn()} onSubmit={onSubmit} /></ToastProvider>);
    const bonus = screen.getByRole("textbox", { name: msg("offers-field-bonus") });
    await userEvent.type(bonus, "1500");
    await userEvent.type(screen.getByRole("textbox", { name: msg("offers-field-vesting-year", { year: 1 }) }), "120");
    await userEvent.click(screen.getByRole("button", { name: msg("offers-save") }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(bonus).toHaveAccessibleDescription(msg("offers-figure-most", { most: "1,000" }));
    expect(screen.getByText(msg("offers-figure-most", { most: "100" }))).toBeVisible();
  });

  it("stays open on a press outside once a figure is typed, and closes on one when nothing changed", async () => {
    const onCancel = vi.fn();
    render(<ToastProvider><OfferDialog card={card} offer={kept()} placeCountries={[]} onCancel={onCancel} onSubmit={vi.fn(async () => true)} /></ToastProvider>);
    const outside = () => document.querySelector<HTMLElement>(".ui-overlay-scrim") as HTMLElement;

    const base = screen.getByRole("textbox", { name: msg("offers-field-base") });
    const was = (base as HTMLInputElement).value;
    await userEvent.clear(base);
    await userEvent.type(base, "212000");
    await userEvent.click(outside());
    expect(onCancel).not.toHaveBeenCalled();
    expect(base).toHaveValue("212000");

    // Typed back as it opened, the form holds no change.
    await userEvent.clear(base);
    await userEvent.type(base, was);
    await userEvent.click(outside());
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("cannot be closed while its save is on its way, so a failure is said beside the figures", async () => {
    const onCancel = vi.fn();
    let land: (saved: boolean) => void = () => undefined;
    const onSubmit = vi.fn(() => new Promise<boolean>((resolve) => { land = resolve; }));
    render(<ToastProvider><OfferDialog card={card} offer={null} placeCountries={[]} onCancel={onCancel} onSubmit={onSubmit} /></ToastProvider>);
    await userEvent.type(screen.getByRole("textbox", { name: msg("offers-field-base") }), "180000");
    await userEvent.click(screen.getByRole("button", { name: msg("offers-save") }));

    expect(screen.getByRole("button", { name: msg("offers-cancel") })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    expect(onCancel).not.toHaveBeenCalled();
    land(false);
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("offers-save-failed"));
    expect(screen.getByRole("textbox", { name: msg("offers-field-base") })).toHaveValue("180000");
  });

  it("says a refused save and frees Save again, under StrictMode as in the app", async () => {
    const onSubmit = vi.fn(async () => false);
    render(
      <StrictMode>
        <ToastProvider><OfferDialog card={card} offer={kept()} placeCountries={[]} onCancel={vi.fn()} onSubmit={onSubmit} /></ToastProvider>
      </StrictMode>,
    );
    await userEvent.click(screen.getByRole("button", { name: msg("offers-save") }));

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("offers-save-failed"));
    expect(screen.getByRole("button", { name: msg("offers-save") })).not.toHaveAttribute("aria-busy");
  });
});

describe("a new offer's currency", () => {
  afterEach(() => activate("en"));

  const opened = (role = card, placeCountries: readonly string[] = [], offer: KeptOffer | null = null) => {
    cleanup();
    render(<ToastProvider><OfferDialog card={role} offer={offer} placeCountries={placeCountries} onCancel={vi.fn()} onSubmit={vi.fn(async () => true)} /></ToastProvider>);
    // Found by its id: the label is in the reader's language.
    return (document.getElementById("app-offer-currency") as HTMLInputElement).value;
  };

  it("starts in the currency the posting states its pay in, whatever the person's places", () => {
    expect(opened(applicationCardFixture({ pay_currency: "EUR" }), ["united_states"])).toBe("EUR");
  });

  it("starts in the currency of the person's first place with one when the posting states none", () => {
    expect(opened(card, ["uk", "united_states"])).toBe("GBP");
    expect(opened(card, ["sweden", "germany"])).toBe("EUR");
  });

  it("starts in the currency of the person's places in another language and region", async () => {
    await activate("es", { region: "es-ES" });
    expect(opened(card, ["spain"])).toBe("EUR");
  });

  it("starts in dollars for a person in the US, and for one whose places name no country", () => {
    expect(opened(card, ["united_states"])).toBe("USD");
    expect(opened(card, [])).toBe("USD");
  });

  it("keeps the currency an offer was kept in", () => {
    expect(opened(applicationCardFixture({ pay_currency: "USD" }), ["uk"], kept({ currency: "EUR" }))).toBe("EUR");
  });

  it("records a new offer from the Offer block in the currency of the places the offers read names", async () => {
    vi.mocked(api.offers).mockResolvedValue({ offers: [contoso], place_countries: ["germany"] });
    renderOffer();
    await userEvent.click(await screen.findByRole("button", { name: msg("offers-record") }));
    expect(screen.getByRole("textbox", { name: msg("offers-field-currency") })).toHaveValue("EUR");
  });
});

describe("an on-target earnings band", () => {
  const onTarget = (offer: number | null, position: "within" | null) => kept({
    comparison: {
      ...kept().comparison,
      stated: {
        status: offer == null ? "offer_figure_missing" : "compared", ref: "job:101:stated", basis: "total",
        currency: "USD", period: "year", checked_at: "2026-11-02T00:00:00Z",
        measure: { ...measure("total", 250_000, 275_000, 300_000, offer, position), figure: "on_target" },
      },
    },
  });

  it("stands in a row of its own, apart from a band of total pay", async () => {
    vi.mocked(api.offers).mockResolvedValue({ offers: [onTarget(280_000, "within")], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");

    const row = within(group(msg("offers-stated"))).getByRole("row", { name: new RegExp(msg("offers-range-on-target")) });
    expect(within(row).getByText(`${fmtMoney(250_000, "USD")}–${fmtMoney(300_000, "USD")}`)).toBeInTheDocument();
    expect(within(group(msg("offers-stated"))).queryByText(msg("offers-range-total"))).toBeNull();
  });

  it("asks for the base and bonus when the offer lacks them, never the equity", () => {
    expect(statedWhy(onTarget(null, null).comparison.stated, "USD")).toBe(msg("offers-stated-missing", { figure: "on_target" }));
    const total = { ...kept().comparison.stated, status: "offer_figure_missing" as const, basis: "total" as const,
                    measure: measure("total", 250_000, 275_000, 300_000, null, null) };
    expect(statedWhy(total, "USD")).toBe(msg("offers-stated-missing", { figure: "total" }));
  });
});

describe("an equity line that needs a price", () => {
  it("asks for the price per share in the offer's own currency", async () => {
    const pounds = kept({
      currency: "GBP",
      comparison: {
        ...kept().comparison,
        offer: { ...kept().comparison.offer!, currency: "GBP", equity: null, equity_missing: "price", valued: null, total: null },
      },
    });
    vi.mocked(api.offers).mockResolvedValue({ offers: [pounds], place_countries: [] });
    renderOffer();
    await screen.findByRole("table");
    expect(screen.getByText(msg("offers-equity-missing", { what: "price", currency: "GBP" }))).toBeInTheDocument();
  });
});

describe("statedWhy", () => {
  it("says nothing for a posting not read yet, and why for one that states no range", () => {
    const stated = { ...kept().comparison.stated, measure: null, checked_at: null };
    expect(statedWhy({ ...stated, status: "not_read" }, "USD")).toBeNull();
    expect(statedWhy({ ...stated, status: "not_stated" }, "USD")).toBe(msg("offers-stated-none"));
  });
});

describe("estimatedWhy", () => {
  const missing = { ...kept().comparison.estimated, status: "offer_figure_missing" as const };

  it("asks for the base when the offer has none, and for the parts of its total when it has one", () => {
    const noBase = kept({ comparison: { ...kept().comparison, offer: { ...kept().comparison.offer!, base: null } } });
    expect(estimatedWhy(missing, noBase)).toBe(msg("offers-stated-missing", { figure: "base" }));
    expect(estimatedWhy(missing, kept())).toBe(msg("offers-stated-missing", { figure: "total" }));
  });
});

describe("placement", () => {
  it("places an offer past a range's one edge without a middle to measure from", () => {
    const edge = { figure: "base" as const, low: null, middle: null, high: 220_000, offer: 230_000,
                   position: "above" as const, difference: null };
    expect(placement(edge, "USD")).toBe(msg("offers-position", { position: "above" }));
    expect(placement({ ...edge, offer: 200_000, position: null }, "USD")).toBeNull();
  });
});

describe("deadlineLeft", () => {
  const now = new Date("2026-11-21T12:00:00Z");

  it("says what the bell says: days left, within a day, or expired", () => {
    expect(deadlineLeft("2026-11-24T13:00:00Z", now)).toBe(msg("offers-expires-in", { days: 3 }));
    // Five hours left may fall tomorrow morning: it is within a day, never "today".
    expect(deadlineLeft("2026-11-21T17:00:00Z", now)).toBe(msg("offers-expires-in", { days: 0 }));
    expect(msg("offers-expires-in", { days: 0 })).toBe("Within a day");
    expect(deadlineLeft("2026-11-21T11:00:00Z", now)).toBe(msg("offers-expired"));
  });
});

import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type PicksScopeInput, type PicksScopeResult, type PicksScopeView } from "../../api";
import { ApiError } from "../../api/transport";
import { picksScopeFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui";
import { TopPicksScopeRow } from "./TopPicksScope";

vi.mock("../../api", () => ({
  api: {
    picksScope: vi.fn(),
    changePicksScope: vi.fn(),
  },
}));

const mocked = vi.mocked(api);
const STORED = picksScopeFixture().scope;

/** The scope after a change, as the engine answers it. */
function after(overrides: Partial<PicksScopeView>): PicksScopeView {
  return { ...STORED, ...overrides, counts: { ...STORED.counts, ...overrides.counts } };
}

function answer(scope: PicksScopeView, { saved = false, undo = null as Omit<PicksScopeInput, "dry_run"> | null } = {}): PicksScopeResult {
  return {
    saved,
    changed: ["levels"],
    scope,
    before: STORED.counts,
    more_open_roles: scope.counts.open_roles - STORED.counts.open_roles,
    undo: undo && { operation: "picks.scope.patch", arguments: undo },
  };
}

function mount() {
  return render(
    <ToastProvider>
      <TopPicksScopeRow />
    </ToastProvider>,
  );
}

async function row() {
  mount();
  return screen.findByRole("group", { name: msg("ai-top-picks-card-scope") });
}

/** Every timer the dialog has set, run now: a count the draft would ask for
 *  has been asked once this returns. */
const settle = () => act(() => vi.runOnlyPendingTimersAsync());

async function editor() {
  // Fake timers that still move on their own, so a test can run the count's
  // wait out at once instead of sleeping past it.
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.click(within(await row()).getByRole("button", { name: msg("ai-top-picks-card-scope-edit") }));
  return { user, dialog: await screen.findByRole("dialog", { name: msg("ai-top-picks-card-scope") }) };
}

const save = (dialog: HTMLElement) => within(dialog).getByRole("button", { name: msg("ai-aim-line-save") });
const box = (dialog: HTMLElement, name: string) => within(dialog).getByRole("checkbox", { name });
const search = (dialog: HTMLElement) => within(dialog).getByRole("combobox", { name: msg("ai-top-picks-scope-place-search") });

beforeEach(() => {
  vi.resetAllMocks();
  mocked.picksScope.mockResolvedValue(picksScopeFixture());
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("TopPicksScopeRow: where the checks look", () => {
  it("lists each filter in words, with the open roles it lets through", async () => {
    const group = await row();

    expect(group).toHaveTextContent(msg("ai-top-picks-card-scope-roles"));
    expect(group).toHaveTextContent(msg("taxonomy-place-silicon-valley"));
    expect(group).toHaveTextContent(msg("ai-top-picks-card-scope-modes-any"));
    expect(group).toHaveTextContent(msg("ai-top-picks-card-scope-count", { count: 4 }));
    expect(group).not.toHaveTextContent(msg("ai-top-picks-card-scope-follows"));
    expect(group).not.toHaveTextContent(msg("ai-top-picks-card-scope-differs"));
    // Each value is an item of its own: no joining word outside the catalog.
    const levels = within(group).getByText(msg("ai-top-picks-card-scope-levels")).nextElementSibling as HTMLElement;
    expect(within(levels).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      msg("taxonomy-band-principal"), msg("taxonomy-band-director-plus"), msg("taxonomy-level-not-placed"),
    ]);
  });

  it("says it follows the Radar while nothing is stored, and when it differs from it", async () => {
    mocked.picksScope.mockResolvedValueOnce(picksScopeFixture({ source: "board", revision: 0 }));
    const following = await row();
    expect(following).toHaveTextContent(msg("ai-top-picks-card-scope-follows"));
    cleanup();

    mocked.picksScope.mockResolvedValueOnce(picksScopeFixture({ board_differs: ["places"] }));
    expect(await row()).toHaveTextContent(msg("ai-top-picks-card-scope-differs"));
  });

  it("offers Retry when the scope cannot be read", async () => {
    mocked.picksScope.mockRejectedValueOnce(new ApiError("down", 503));
    mount();

    expect(await screen.findByText(msg("ai-top-picks-card-scope-load-failed"))).toBeInTheDocument();
    expect(screen.getByRole("button", { name: msg("common-try-again") })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: msg("ai-top-picks-card-scope-edit") })).not.toBeInTheDocument();
  });
});

describe("TopPicksScopeRow: changing where the checks look", () => {
  it("opens on the stored values and sends nothing until one changes", async () => {
    const { dialog } = await editor();

    expect(box(dialog, msg("taxonomy-band-principal"))).toBeChecked();
    expect(box(dialog, msg("taxonomy-band-senior"))).not.toBeChecked();
    expect(within(dialog).getByText(msg("taxonomy-place-silicon-valley"))).toBeInTheDocument();
    expect(save(dialog)).toBeDisabled();
    await settle();
    expect(mocked.changePicksScope).not.toHaveBeenCalled();
  });

  it("counts a scope wider than the Radar with a dry run, then saves it and offers Undo", async () => {
    const wider = after({ revision: 2, counts: { ...STORED.counts, open_roles: 7, expected_per_day: 3 } });
    const undo: Omit<PicksScopeInput, "dry_run"> = { if_revision: 2, remove_levels: ["senior"], remove_places: ["new_york"] };
    // Every dry run counts the wider scope; the save answers its undo, and
    // the undo puts the stored scope back.
    mocked.changePicksScope.mockImplementation(async (change) => {
      if (change.dry_run) return answer(wider);
      if (change.add_levels) return answer(wider, { saved: true, undo });
      return answer(after({ revision: 3 }), { saved: true });
    });
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-senior")));
    await user.type(search(dialog), "New");
    await user.click(screen.getByRole("option", { name: msg("taxonomy-place-new-york") }));

    expect(await within(dialog).findByText(msg("ai-top-picks-scope-counts", { count: 7, change: 3, direction: "more" })))
      .toBeInTheDocument();
    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({
      if_revision: 1, dry_run: true, add_levels: ["senior"], add_places: ["new_york"],
    });

    await user.click(save(dialog));

    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({
      if_revision: 1, dry_run: false, add_levels: ["senior"], add_places: ["new_york"],
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText(msg("ai-top-picks-scope-saved"))).toBeInTheDocument();
    expect(screen.getByRole("group", { name: msg("ai-top-picks-card-scope") }))
      .toHaveTextContent(msg("ai-top-picks-card-scope-count", { count: 7 }));

    await user.click(screen.getByRole("button", { name: msg("common-undo") }));

    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({ ...undo, dry_run: false });
    expect(await screen.findByText(msg("ai-top-picks-scope-undone"))).toBeInTheDocument();
    expect(screen.getByRole("group", { name: msg("ai-top-picks-card-scope") }))
      .toHaveTextContent(msg("ai-top-picks-card-scope-count", { count: 4 }));
  });

  it("keeps Save for a draft whose own count has answered, and a failed count still saves", async () => {
    let answerCount!: (result: PicksScopeResult) => void;
    let failCount!: (reason: unknown) => void;
    let counts = 0;
    mocked.changePicksScope.mockImplementation((change) => {
      if (!change.dry_run) return Promise.resolve(answer(after({ revision: 2 }), { saved: true }));
      counts += 1;
      return new Promise((resolve, reject) => {
        if (counts === 1) answerCount = resolve;
        else failCount = reject;
      });
    });
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-senior")));
    expect(save(dialog)).toBeDisabled();
    await waitFor(() => expect(counts).toBe(1));
    expect(save(dialog)).toBeDisabled();
    answerCount(answer(after({ counts: { ...STORED.counts, open_roles: 6 } })));
    await waitFor(() => expect(save(dialog)).toBeEnabled());

    // The next draft is not the one counted: Save waits again.
    await user.click(box(dialog, msg("taxonomy-band-staff")));
    expect(save(dialog)).toBeDisabled();
    await waitFor(() => expect(counts).toBe(2));
    failCount(new ApiError("down", 503));
    expect(await within(dialog).findByText(msg("ai-top-picks-scope-count-failed"))).toBeInTheDocument();
    expect(save(dialog)).toBeEnabled();

    await user.click(save(dialog));
    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({
      if_revision: 1, dry_run: false, add_levels: ["senior", "staff"],
    });
  });

  it("says when a change brings more new roles a day than the checks read", async () => {
    const flood = after({ counts: { ...STORED.counts, open_roles: 900, expected_per_day: 1400, over_daily_cap: true } });
    mocked.changePicksScope.mockResolvedValue(answer(flood));
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-senior")));

    expect(await within(dialog).findByText(msg("ai-top-picks-scope-over-limit", { perDay: 1400, cap: 1000 })))
      .toBeInTheDocument();
  });

  it("blocks Save and sends nothing while a filter is left with nothing chosen", async () => {
    const { user, dialog } = await editor();

    await user.click(within(dialog).getByRole("button", { name: msg("ai-top-picks-scope-place-remove", { place: msg("taxonomy-place-silicon-valley") }) }));

    expect(within(dialog).getByText(msg("ai-top-picks-scope-empty", { filter: "places" }))).toBeInTheDocument();
    expect(save(dialog)).toBeDisabled();
    await settle();
    expect(mocked.changePicksScope).not.toHaveBeenCalled();
  });

  it("counts an unknown level alone as no level", async () => {
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-principal")));
    await user.click(box(dialog, msg("taxonomy-band-director-plus")));

    expect(box(dialog, msg("taxonomy-level-not-placed"))).toBeChecked();
    expect(within(dialog).getByText(msg("ai-top-picks-scope-empty", { filter: "levels" }))).toBeInTheDocument();
    expect(save(dialog)).toBeDisabled();
  });

  it("reloads the values when they changed elsewhere while counting, and keeps the dialog open on them", async () => {
    mocked.changePicksScope.mockRejectedValue(new ApiError("moved", 409, "picks-scope-moved", { current: 2 }));
    const moved = picksScopeFixture({ revision: 2, filters: { ...STORED.filters, levels: ["senior", "unstated"] } });
    const { user, dialog } = await editor();
    mocked.picksScope.mockResolvedValue(moved);

    await user.click(box(dialog, msg("taxonomy-band-staff")));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(msg("error-picks-scope-moved"));
    await waitFor(() => expect(box(dialog, msg("taxonomy-band-senior"))).toBeChecked());
    expect(box(dialog, msg("taxonomy-band-staff"))).not.toBeChecked();
    expect(box(dialog, msg("taxonomy-band-principal"))).not.toBeChecked();
  });

  it("reads the values again when they changed elsewhere before Save, and says so", async () => {
    const wider = after({ counts: { ...STORED.counts, open_roles: 6 } });
    mocked.changePicksScope.mockImplementation(async (change) => {
      if (change.dry_run) return answer(wider);
      throw new ApiError("moved", 409, "picks-scope-moved", { current: 2 });
    });
    const moved = picksScopeFixture({ revision: 2, filters: { ...STORED.filters, levels: ["senior", "unstated"] } });
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-staff")));
    await within(dialog).findByText(msg("ai-top-picks-scope-counts", { count: 6, change: 2, direction: "more" }));
    mocked.picksScope.mockResolvedValue(moved);
    await user.click(save(dialog));

    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({ if_revision: 1, dry_run: false, add_levels: ["staff"] });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(msg("error-picks-scope-moved"));
    await waitFor(() => expect(box(dialog, msg("taxonomy-band-senior"))).toBeChecked());
    expect(box(dialog, msg("taxonomy-band-staff"))).not.toBeChecked();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("says why the engine refused a save, and keeps the draft", async () => {
    const wider = after({ counts: { ...STORED.counts, open_roles: 6 } });
    mocked.changePicksScope.mockImplementation(async (change) => {
      if (change.dry_run) return answer(wider);
      throw new ApiError("refused", 422, "picks-scope-refused", { reason: "empty_filter" });
    });
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-senior")));
    await within(dialog).findByText(msg("ai-top-picks-scope-counts", { count: 6, change: 2, direction: "more" }));
    await user.click(save(dialog));

    expect(await within(dialog).findByRole("alert"))
      .toHaveTextContent(msg("error-picks-scope-refused", { reason: "empty_filter" }));
    expect(box(dialog, msg("taxonomy-band-senior"))).toBeChecked();
    expect(save(dialog)).toBeEnabled();
  });

  it("holds every field while a save is out, and gives them back when it fails", async () => {
    const wider = after({ counts: { ...STORED.counts, open_roles: 6 } });
    let fail!: (reason: unknown) => void;
    mocked.changePicksScope.mockImplementation((change) => change.dry_run
      ? Promise.resolve(answer(wider))
      : new Promise((_, reject) => { fail = reject; }));
    const { user, dialog } = await editor();

    await user.click(box(dialog, msg("taxonomy-band-senior")));
    await within(dialog).findByText(msg("ai-top-picks-scope-counts", { count: 6, change: 2, direction: "more" }));
    await user.click(save(dialog));

    const remove = within(dialog).getByRole("button", { name: msg("ai-top-picks-scope-place-remove", { place: msg("taxonomy-place-silicon-valley") }) });
    const field = search(dialog);
    for (const control of [box(dialog, msg("taxonomy-band-staff")), box(dialog, msg("vocab-track-management")), remove, field]) {
      expect(control).toBeDisabled();
    }
    await user.click(box(dialog, msg("taxonomy-band-staff")));
    expect(box(dialog, msg("taxonomy-band-staff"))).not.toBeChecked();

    fail(new ApiError("refused", 422, "picks-scope-refused", { reason: "other" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(msg("error-picks-scope-refused", { reason: "other" }));
    expect(box(dialog, msg("taxonomy-band-staff"))).toBeEnabled();
    expect(remove).toBeEnabled();
    expect(field).toBeEnabled();
  });
});

/** Countries a search for "s" finds, in catalog order: two that only hold an
 *  "s" come first, so the names that begin with it have to be put ahead of
 *  them, and Sweden is the ninth of those. */
const MANY_PLACES = [
  "United States", "Australia", "Seattle", "Singapore", "Spain", "Stockholm",
  "Switzerland", "Sydney", "Shanghai", "Santiago", "Sweden", "Norway",
].map((display) => ({ slug: display.toLowerCase().replace(/ /g, "_"), display, kind: "country" as const }));

describe("TopPicksScopeRow: many places", () => {
  /** Thirty-one countries, as the engine lists the places a change can name. */
  const COUNTRIES = Array.from({ length: 31 }, (_, i) => ({ slug: `country_${i + 1}`, display: `Country ${i + 1}`, kind: "country" as const }));
  const valuesOf = (group: HTMLElement) =>
    within(within(group).getByText(msg("ai-top-picks-card-scope-places")).nextElementSibling as HTMLElement)
      .getAllByRole("listitem").map((item) => item.textContent);
  const chipsOf = (dialog: HTMLElement) =>
    within(within(dialog).getByRole("group", { name: msg("ai-top-picks-card-scope-places") })).queryAllByRole("listitem");

  it("reads every place as Anywhere, one chip whose removal clears them all", async () => {
    const read = picksScopeFixture();
    const every = read.places.map((place) => place.slug);
    mocked.picksScope.mockResolvedValue({ ...read, scope: { ...read.scope, filters: { ...read.scope.filters, places: every } } });

    expect(valuesOf(await row())).toEqual([msg("ai-top-picks-card-scope-places-any")]);

    const { user, dialog } = await editor();
    expect(chipsOf(dialog).map((chip) => chip.textContent)).toEqual([msg("ai-top-picks-card-scope-places-any")]);
    await user.click(within(dialog).getByRole("button", {
      name: msg("ai-top-picks-scope-place-remove", { place: msg("ai-top-picks-card-scope-places-any") }),
    }));
    expect(chipsOf(dialog)).toHaveLength(0);
    expect(save(dialog)).toBeDisabled();
    expect(dialog).toHaveTextContent(msg("ai-top-picks-scope-empty", { filter: "places" }));
  });

  it("names every place rather than Anywhere while a city excepted on Radar still stays out", async () => {
    const read = picksScopeFixture();
    const every = read.places.map((place) => place.slug);
    mocked.picksScope.mockResolvedValue({
      ...read,
      scope: { ...read.scope, filters: { ...read.scope.filters, places: every }, copied_along: { ...read.scope.copied_along, excepted_places: ["city_lisbon"] } },
    });

    const values = valuesOf(await row());
    expect(values).toHaveLength(read.places.length);
    expect(values).not.toContain(msg("ai-top-picks-card-scope-places-any"));
    const { dialog } = await editor();
    expect(chipsOf(dialog).map((chip) => chip.textContent)).not.toContain(msg("ai-top-picks-card-scope-places-any"));
  });

  it("names the first places of a long list and counts the rest, and the window shows them on request", async () => {
    const read = picksScopeFixture();
    const thirty = COUNTRIES.slice(0, 30).map((place) => place.slug);
    mocked.picksScope.mockResolvedValue({ ...read, places: COUNTRIES, scope: { ...read.scope, filters: { ...read.scope.filters, places: thirty } } });

    const values = valuesOf(await row());
    expect(values).toHaveLength(13);
    expect(values[values.length - 1]).toBe(msg("ai-top-picks-card-scope-more", { count: 18 }));

    const { user, dialog } = await editor();
    expect(chipsOf(dialog).filter((chip) => chip.classList.contains("intel-scope-place"))).toHaveLength(24);
    await user.click(within(dialog).getByRole("button", { name: msg("ai-top-picks-scope-places-more", { count: 6 }) }));
    expect(chipsOf(dialog).filter((chip) => chip.classList.contains("intel-scope-place"))).toHaveLength(30);
  });
});

describe("TopPicksScopeRow: adding a place", () => {
  beforeEach(() => {
    const read = picksScopeFixture();
    mocked.picksScope.mockResolvedValue({ ...read, places: [read.places[0], ...MANY_PLACES] });
    mocked.changePicksScope.mockResolvedValue(answer(after({ revision: 2 })));
  });

  const names = () => within(screen.getByRole("listbox", { name: msg("ai-top-picks-card-scope-places") }))
    .getAllByRole("option").map((option) => option.textContent);

  it("lists every match, names that begin with the words first, and leaves out a place already chosen", async () => {
    const { user, dialog } = await editor();

    await user.type(search(dialog), "s");

    expect(names()).toEqual([
      "Seattle", "Singapore", "Spain", "Stockholm", "Switzerland", "Sydney", "Shanghai", "Santiago", "Sweden",
      "United States", "Australia",
    ]);
    expect(names()).not.toContain(msg("taxonomy-place-silicon-valley"));
  });

  it("reaches the ninth match with the arrows, and Enter adds it and empties the field for the next", async () => {
    const { user, dialog } = await editor();
    const field = search(dialog);

    await user.type(field, "s");
    await user.keyboard("{ArrowDown>8/}");
    expect(field).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: "Sweden" }).id);
    await user.keyboard("{Enter}");

    expect(within(dialog).getByRole("button", { name: msg("ai-top-picks-scope-place-remove", { place: "Sweden" }) }))
      .toBeInTheDocument();
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    await settle();
    expect(mocked.changePicksScope).toHaveBeenLastCalledWith({ if_revision: 1, dry_run: true, add_places: ["sweden"] });
  });

  it("says so in one line when nothing matches", async () => {
    const { user, dialog } = await editor();

    await user.type(search(dialog), "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz");

    expect(screen.queryByRole("option")).not.toBeInTheDocument();
    expect(screen.getByText(msg("ai-top-picks-scope-place-none"))).toBeInTheDocument();
  });

  it("puts the matches away on Escape and keeps the window open with the words in it", async () => {
    const { user, dialog } = await editor();
    const field = search(dialog);

    await user.type(field, "s");
    expect(screen.getByRole("listbox")).toBeInTheDocument();
    await user.keyboard("{Escape}");

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: msg("ai-top-picks-card-scope") })).toBeInTheDocument();
    expect(field).toHaveValue("s");
    expect(field).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("listbox")).toBeInTheDocument();
  });
});

import { StrictMode, type ReactNode } from "react";
import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type DismissResult } from "../../api";
import { facetsFixture, jobFixture, jobListFixture } from "../../test/fixtures";
import { readEntry, writeEntry } from "../../hooks/filterMemory";
import { DISMISS_TTL_MS, useBoardController } from "./useBoardController";
import { BOARD_MEMORY_SCOPE, RESET_FILTERS } from "./filters";
import { msg } from "../../test/msg";
import { WithRowStageMenu, rowMenuName } from "../../test/rowStageMenu";

const app = vi.hoisted(() => ({
  search: "", newSignalsOnly: false, repostsOnly: false, favVersion: 0, refreshStats: vi.fn(),
}));
vi.mock("../../context/MissionState", () => ({
  useMissionState: () => app,
  useBoardQuery: () => app,
  useMissionActions: () => app,
}));
const epoch = vi.hoisted(() => ({ notificationVersion: 0, referenceVersion: 0, runVersion: 0 }));
vi.mock("../../context/SyncState", () => ({ useSyncEpoch: () => epoch }));
vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: () => app, useJobActions: () => app }));
const toasts = vi.hoisted(() => ({ toast: vi.fn(), dismiss: vi.fn() }));
vi.mock("../../ui", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../ui")>()),
  useToast: () => toasts,
}));

const direct = {
  ...jobListFixture, query_kind: "exact_title" as const, related_total: 55,
  related_items: [{ ...jobFixture, id: 202, title: "Senior Platform Product Manager" }],
};
const lens = { companyParam: [] as string[], onCompanyParamChange: vi.fn(), mode: "open" as const, onModeChange: vi.fn() };
/** How many times the LIST was fetched. `api.jobs` also serves two counting
 *  voices that ask for one row and render a number — the unfiltered baseline
 *  and the three mode tabs — so a raw call count does not mean
 *  "the list reloaded". */
const listCalls = () =>
  vi.mocked(api.jobs).mock.calls
    .filter(([params]) => params.limit !== 1).length;
/** The params of the last LIST fetch — the baseline's one-row count never names a company. */
const lastList = () =>
  vi.mocked(api.jobs).mock.calls
    .filter(([params]) => params.limit !== 1).slice(-1)[0]?.[0];
/** The real serializer, captured before `beforeEach` spies over it: an empty
 *  status is lost BELOW `api.jobs`, so a test that mocks the method cannot see it. */
const realJobs = api.jobs;
const dismissal: DismissResult = {
  job_id: jobFixture.id, is_dismissed: true, reason: null,
  company: jobFixture.company, department: "Product", team: "API",
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
beforeEach(() => {
  Object.assign(app, { search: "", newSignalsOnly: false, repostsOnly: false, favVersion: 0 });
  epoch.referenceVersion = 0;
  epoch.runVersion = 0;
  app.refreshStats.mockClear();
  lens.onCompanyParamChange.mockClear();
  lens.onModeChange.mockClear();
  vi.spyOn(api, "facets").mockResolvedValue(facetsFixture);
  vi.spyOn(api, "jobs").mockResolvedValue(direct);
});
afterEach(() => vi.restoreAllMocks());

describe("Board controller behavior", () => {
  it("pages related results, but filter, sort and external-lens edits collapse them", async () => {
    app.search = "Staff Product Manager, API";
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.filters.q).toBe(app.search));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    expect(result.current.pageableTotal).toBe(0);
    act(() => result.current.update({ include_related: true, offset: 20 }));
    await waitFor(() => expect(result.current.expanded).toBe(true));
    expect(result.current.pageableTotal).toBe(55);
    // The list read carries its abort signal, so a superseded request stops costing.
    expect(api.jobs).toHaveBeenLastCalledWith(
      expect.objectContaining({ include_related: true, offset: 20 }), expect.any(AbortSignal),
    );

    // A control writes the URL itself, and holds the value locally while the
    // location lands — so the box it checked stays checked.
    act(() => result.current.updateFilters({ company: ["amazon"], offset: 0 }));
    expect(lens.onCompanyParamChange).toHaveBeenLastCalledWith(["amazon"]);
    expect(result.current.filters).toMatchObject({ company: ["amazon"], include_related: false, offset: 0 });
    // The address arriving is then nothing new: no second write, no refetch.
    const landed = listCalls();
    rerender({ ...lens, companyParam: ["amazon"] });
    expect(lens.onCompanyParamChange).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(lastList()?.company).toEqual(["amazon"]));
    expect(listCalls()).toBe(landed);
    act(() => result.current.update({ include_related: true, offset: 40 }));
    act(() => result.current.onSort("company"));
    expect(result.current.filters).toMatchObject({ sort: "company", order: "desc", include_related: false, offset: 0 });
    act(() => result.current.onSort("company"));
    expect(result.current.filters.order).toBe("asc");
    act(() => result.current.update({ include_related: true, offset: 20 }));
    app.newSignalsOnly = true;
    rerender({ ...lens, companyParam: ["amazon"] });
    expect(result.current.filters).toMatchObject({ include_related: false, offset: 0 });
    await waitFor(() => expect(api.jobs).toHaveBeenLastCalledWith(expect.objectContaining({
      company: ["amazon"], new_today_only: true, include_related: false, offset: 0,
    }), expect.any(AbortSignal)));
  });

  /* The side bar's Radar entry is a link to `/`, and the board stays MOUNTED
     while the address drops `?company=`. A filters -> URL mirror would still
     hold the company and write it straight back,
     so the link would reach the list it was clicked from. */
  it("keeps a page turned before the search box first settles: an unchanged query resets nothing", async () => {
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    // Inside the search box's debounce window after mount, with nothing typed.
    act(() => result.current.update({ offset: 20 }));
    await act(() => new Promise((resolve) => setTimeout(resolve, 400)));
    expect(result.current.filters.offset).toBe(20);
    expect(lastList()).toMatchObject({ offset: 20 });
  });

  it("follows the URL when the company leaves it, and never writes it back", async () => {
    const { result, rerender } = renderHook((props) => useBoardController(props), {
      initialProps: { ...lens, companyParam: ["amazon"] },
    });
    await waitFor(() => expect(lastList()?.company).toEqual(["amazon"]));
    const before = listCalls();

    rerender({ ...lens, companyParam: [] });
    expect(result.current.filters.company).toEqual([]);
    await waitFor(() => expect(lastList()?.company).toEqual([]));
    expect(listCalls() - before).toBe(1);
    // Nothing on the board answered the URL by writing a company.
    expect(lens.onCompanyParamChange).not.toHaveBeenCalled();
  });

  it("Reset all clears the company with the same single URL write as everything else", async () => {
    const { result } = renderHook((props) => useBoardController(props), {
      initialProps: { ...lens, companyParam: ["amazon"] },
    });
    await waitFor(() => expect(result.current.filters.company).toEqual(["amazon"]));
    act(() => result.current.update({ level_band: ["L7"] }));
    act(() => result.current.update(RESET_FILTERS));
    expect(lens.onCompanyParamChange).toHaveBeenCalledTimes(1);
    expect(lens.onCompanyParamChange).toHaveBeenLastCalledWith([]);
    expect(result.current.filters).toMatchObject({ level_band: [], company: [] });
  });

  /* `/api/jobs` reads an ABSENT `status` as "open" and an explicit
     `status=` as "no status condition", so the register's All option
     (BoardFilters STATUS `["", "All"]`) has to reach the wire as an empty
     param or it silently means Open. */
  it("puts the register's 'All' status on the wire, so the board stops meaning 'Open'", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, status: 200, statusText: "OK", json: async () => jobListFixture,
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(api, "jobs").mockImplementation(realJobs);
    const sent = (): URLSearchParams[] => fetchMock.mock.calls
      .map((call) => new URL(String(call[0]), "https://roleband.test").searchParams);
    const last = () => sent()[fetchMock.mock.calls.length - 1];

    try {
      const { result } = renderHook(() => useBoardController(lens));
      await waitFor(() => expect(fetchMock).toHaveBeenCalled());
      // The default board names its status outright; only "All" is the empty one.
      expect(sent()[0].get("status")).toBe("open");

      act(() => result.current.updateFilters({ status: "" }));
      await waitFor(() => expect(last().has("status")).toBe(true));
      expect(last().get("status")).toBe("");

      // No other empty filter may ride along: `viewed` is a Literal on the
      // wire and DEFAULT_FILTERS carries `viewed: ""`, so `viewed=` is a 422.
      for (const params of sent()) expect(params.has("viewed")).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it.each(["exact", "related"])("rolls a failed %s favorite back without disturbing the other section", async (section) => {
    const pending = deferred<{ job_id: number; is_favorite: boolean }>();
    const save = vi.spyOn(api, "setFavorite").mockReturnValue(pending.promise);
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    const job = section === "exact" ? direct.items[0] : direct.related_items[0];
    act(() => result.current.toggleFav(job));
    // Sent through the role's write queue, a microtask after the click.
    await waitFor(() => expect(save).toHaveBeenCalledWith(job.id, true));
    const rows = () => [...result.current.list!.items, ...result.current.list!.related_items!];
    expect(rows().filter((row) => row.is_favorite).map((row) => row.id)).toEqual([job.id]);
    await act(async () => pending.reject(new Error("Save failed")));
    expect(result.current.list).toEqual(direct);
    expect(app.refreshStats).not.toHaveBeenCalled();
  });

  it.each(["exact", "related"])("opens a saved %s role's stage menu from its star, past Considering too, and writes nothing", async (section) => {
    const saved = { ...jobFixture, is_favorite: true, pipeline_stage: "applied" as const };
    const list = section === "exact"
      ? { ...direct, items: [{ ...saved, id: 101 }] }
      : { ...direct, related_items: [{ ...saved, id: 202, title: "Senior Platform Product Manager" }] };
    vi.mocked(api.jobs).mockResolvedValue(list);
    const save = vi.spyOn(api, "setFavorite").mockResolvedValue(undefined as never);
    const { result } = renderHook(() => useBoardController(lens), {
      wrapper: ({ children }: { children: ReactNode }) => <WithRowStageMenu>{children}</WithRowStageMenu>,
    });
    await waitFor(() => expect(result.current.list).toEqual(list));
    const job = section === "exact" ? list.items[0] : list.related_items[0];
    const star = document.createElement("button");
    star.setAttribute("aria-label", "the row's star");

    act(() => result.current.toggleFav(job, star));
    expect(result.current.stageMenu.openFor).toBe(job.id);
    expect(save).not.toHaveBeenCalled();
    expect(toasts.toast).not.toHaveBeenCalled();

    render(<>{result.current.stageMenu.menu}</>);
    const menu = await screen.findByRole("dialog", { name: rowMenuName(job.title) });
    expect(menu).toHaveAttribute("data-opened-by", "the row's star");
    await userEvent.click(within(menu).getByRole("button", { name: msg("applications-menu-remove") }));
    const row = () => [...result.current.list!.items, ...(result.current.list!.related_items ?? [])].find((r) => r.id === job.id)!;
    expect(row(), "the menu paints the row").toMatchObject({ is_favorite: false, pipeline_stage: null });
    expect(result.current.stageMenu.openFor).toBeNull();

    // Unsaved, the same star saves in one press.
    act(() => result.current.toggleFav(row(), star));
    await waitFor(() => expect(save).toHaveBeenCalledWith(job.id, true));
  });

  it("removes the last exact row without hiding related results, and refetches a failed dismissal", async () => {
    const pending = deferred<DismissResult>();
    vi.spyOn(api, "dismissJob").mockReturnValue(pending.promise);
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    act(() => result.current.dismiss(jobFixture));
    expect(result.current.list).toMatchObject({ items: [], total: 0, related_total: 55, related_items: direct.related_items });
    expect(result.current.dismissal).toBeNull();
    await act(async () => pending.reject(new Error("Dismiss failed")));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    expect(listCalls()).toBe(2);
    expect(result.current.dismissal).toBeNull();
  });

  /* A Hide or Restore that did not land says so and puts the row back where
     it was, from what the screen already holds: the server that refused the
     write may refuse the read too, and the row must not wait on it. */
  it.each([
    ["exact", () => direct.items[0]],
    ["related", () => direct.related_items[0]],
  ] as const)("says a failed Hide of a %s role and puts its row back, though the list cannot be read either", async (_section, pick) => {
    vi.spyOn(api, "dismissJob").mockRejectedValue(new Error("offline"));
    toasts.toast.mockClear();
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    const job = pick();
    await act(async () => result.current.dismiss(job));
    expect(toasts.toast).toHaveBeenCalledWith(
      expect.objectContaining({ text: msg("radar-hide-failed", { title: job.title }), tone: "error" }),
    );
    await waitFor(() => expect(listCalls()).toBe(2));
    expect(result.current.list).toEqual(direct);
    expect(result.current.dismissal).toBeNull();
  });

  it("puts a row back between its neighbours", async () => {
    const [middle] = direct.related_items;
    const three = { ...direct, related_items: [{ ...middle, id: 301 }, middle, { ...middle, id: 303 }] };
    vi.mocked(api.jobs).mockResolvedValue(three);
    vi.spyOn(api, "dismissJob").mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(three));
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    await act(async () => result.current.dismiss(middle));
    expect(result.current.list?.related_items?.map((row) => row.id)).toEqual([301, middle.id, 303]);
    expect(result.current.list?.related_total).toBe(three.related_total);
  });

  it("puts a row back beside the neighbour that is left when the one after it was hidden too", async () => {
    const [row] = direct.related_items;
    const four = { ...direct, related_items: [301, 302, 303, 304].map((id) => ({ ...row, id })) };
    vi.mocked(api.jobs).mockResolvedValue(four);
    const answers = new Map<number, ReturnType<typeof deferred<DismissResult>>>();
    vi.spyOn(api, "dismissJob").mockImplementation((id) => {
      const answer = deferred<DismissResult>();
      answers.set(id, answer);
      return answer.promise;
    });
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(four));
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    const ids = () => result.current.list?.related_items?.map((job) => job.id);
    // The second row and the first, each with the row after it hidden next.
    for (const id of [302, 303]) await act(async () => result.current.dismiss({ ...row, id }));
    await act(async () => answers.get(302)!.reject(new Error("offline")));
    expect(ids()).toEqual([301, 302, 304]);
    for (const id of [301, 302]) await act(async () => result.current.dismiss({ ...row, id }));
    await act(async () => answers.get(301)!.reject(new Error("offline")));
    expect(ids()).toEqual([301, 304]);
  });

  it("does not put a role back into a list asked for since", async () => {
    const pending = deferred<DismissResult>();
    vi.spyOn(api, "dismissJob").mockReturnValue(pending.promise);
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    act(() => result.current.dismiss(jobFixture));
    const other = { ...direct, items: [], total: 0 };
    vi.mocked(api.jobs).mockResolvedValue(other);
    act(() => result.current.updateFilters({ level_band: ["L7"] }));
    await waitFor(() => expect(result.current.list).toEqual(other));
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    await act(async () => pending.reject(new Error("offline")));
    expect(result.current.list?.items).toEqual([]);
  });

  it("says a failed Restore from Hidden and keeps the role in the list", async () => {
    const hidden = { ...direct, items: [{ ...jobFixture, is_dismissed: true }] };
    vi.mocked(api.jobs).mockResolvedValue(hidden);
    vi.spyOn(api, "undismissJob").mockRejectedValue(new Error("offline"));
    toasts.toast.mockClear();
    const { result } = renderHook(() => useBoardController({ ...lens, mode: "dismissed" }));
    await waitFor(() => expect(result.current.list).toEqual(hidden));
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    await act(async () => result.current.dismiss(hidden.items[0]));
    expect(toasts.toast).toHaveBeenCalledWith(
      expect.objectContaining({ text: msg("radar-restore-failed", { title: jobFixture.title }), tone: "error" }),
    );
    expect(result.current.list).toEqual(hidden);
  });

  /* The way back: ONE dismissal at a time, for DISMISS_TTL_MS. It
     records WHERE the row was — before the row that followed it, in its
     section — so the list can seam it and the pill can be level with it. A
     second dismissal REPLACES the first (the pill moves; it never stacks),
     Undo takes it away at once, and the clock takes it away on its own. */
  it("keeps one way back, replaces it on the next dismissal, and Undo clears it", async () => {
    vi.spyOn(api, "dismissJob").mockResolvedValue(dismissal);
    vi.spyOn(api, "undismissJob").mockResolvedValue(undefined as never);
    const { result } = renderHook(() => useBoardController(lens), {
      wrapper: ({ children }: { children: ReactNode }) => <StrictMode>{children}</StrictMode>,
    });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    // The only exact row: it was last in its section.
    await act(async () => result.current.dismiss(jobFixture));
    expect(result.current.dismissal).toEqual({ job: jobFixture, section: "items", beforeId: null });
    // A related row: the way back is now THAT row's — the first is gone from
    // the margin (it waits in Hidden), not stacked under it.
    const [first] = direct.related_items;
    await act(async () => result.current.dismiss(first));
    expect(result.current.dismissal).toMatchObject({ job: first, section: "related_items", beforeId: null });
    await act(async () => result.current.undoDismiss(first));
    expect(result.current.dismissal).toBeNull();
    expect(api.undismissJob).toHaveBeenCalledWith(first.id);
    expect(api.undismissJob).not.toHaveBeenCalledWith(jobFixture.id);
  });

  it("keeps the way back when Undo fails, says so, and brings the role back on a second try", async () => {
    // Clearing the pill before the request, with a rejection going nowhere,
    // would leave the role hidden with no way back.
    vi.spyOn(api, "dismissJob").mockResolvedValue(dismissal);
    const landing = deferred<never>();
    const undo = vi.spyOn(api, "undismissJob")
      .mockRejectedValueOnce(new Error("offline"))
      .mockReturnValueOnce(landing.promise);
    toasts.toast.mockClear();
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    await act(async () => result.current.dismiss(jobFixture));

    // Neither the write nor a read gets through: the role is still hidden.
    vi.mocked(api.jobs).mockRejectedValue(new Error("offline"));
    await act(async () => result.current.undoDismiss(jobFixture));
    expect(result.current.dismissal).toEqual({ job: jobFixture, section: "items", beforeId: null });
    expect(result.current.list).toMatchObject({ items: [], total: 0 });
    expect(toasts.toast).toHaveBeenCalledWith(
      expect.objectContaining({ text: msg("radar-restore-failed", { title: jobFixture.title }), tone: "error" }),
    );

    vi.mocked(api.jobs).mockResolvedValue(direct);
    const read = listCalls();
    await act(async () => result.current.undoDismiss(jobFixture));
    expect(result.current.dismissal).toBeNull();
    expect(undo).toHaveBeenCalledTimes(2);
    expect(result.current.list, "back in its place before the write lands").toEqual(direct);
    expect(listCalls(), "a read now could be answered from before the write").toBe(read);
    await act(async () => landing.resolve(undefined as never));
    await waitFor(() => expect(listCalls()).toBe(read + 1));
  });

  it("takes the way back away on its own after DISMISS_TTL_MS, and a new dismissal restarts the clock", async () => {
    vi.useFakeTimers();
    try {
      vi.spyOn(api, "dismissJob").mockResolvedValue(dismissal);
      const { result } = renderHook(() => useBoardController(lens));
      await act(async () => { await vi.runOnlyPendingTimersAsync(); });
      await act(async () => { await vi.advanceTimersByTimeAsync(300); });
      expect(result.current.list).toEqual(direct);

      await act(async () => result.current.dismiss(jobFixture));
      expect(result.current.dismissal?.job).toEqual(jobFixture);
      await act(async () => { await vi.advanceTimersByTimeAsync(DISMISS_TTL_MS - 1000); });
      expect(result.current.dismissal?.job).toEqual(jobFixture);

      // Dismissing another role with 1s left gives THAT one the full clock.
      const [first] = direct.related_items;
      await act(async () => result.current.dismiss(first));
      await act(async () => { await vi.advanceTimersByTimeAsync(DISMISS_TTL_MS - 1000); });
      expect(result.current.dismissal?.job).toEqual(first);
      await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
      expect(result.current.dismissal).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  /* Filter memory. Everything the register narrows by comes back
     as the reader left it — across a reload, and across leaving the screen,
     which the address alone never covered because the nav rail lands on `/`. */
  it("asks for the remembered filters on the FIRST request, not on a second one", async () => {
    writeEntry(BOARD_MEMORY_SCOPE, { level_band: ["staff"], viewed: "unread", base_min: 200000 });
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    // One list request, already narrowed. Restoring from an effect instead
    // would show the unfiltered board first and then replace it.
    expect(listCalls()).toBe(1);
    expect(lastList()).toMatchObject({ level_band: ["staff"], viewed: "unread", base_min: 200000 });
  });

  it("keeps a remembered Salary disclosed, which the register shows and can switch off", async () => {
    writeEntry(BOARD_MEMORY_SCOPE, { level_band: ["staff"], discloses_pay: true });
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    expect(lastList()).toMatchObject({ level_band: ["staff"], discloses_pay: true });
    expect(result.current.filters.discloses_pay).toBe(true);

    act(() => result.current.update({ discloses_pay: false, offset: 0 }));
    await waitFor(() => expect(lastList()).toMatchObject({ level_band: ["staff"], discloses_pay: false }));
    await waitFor(() =>
      expect(readEntry(BOARD_MEMORY_SCOPE)).toMatchObject({ level_band: ["staff"], discloses_pay: false }),
    );
  });

  it("writes a remembered company into the address, once, so `/` still means unfiltered", async () => {
    writeEntry(BOARD_MEMORY_SCOPE, { company: ["openai"] });
    const { result, rerender } = renderHook((props) => useBoardController(props), {
      initialProps: lens,
    });
    await waitFor(() => expect(result.current.filters.company).toEqual(["openai"]));
    // The register shows it AND the address says it: the side bar's Radar
    // entry, a link to `/`, is the way back to the unfiltered board,
    // and it can only work if the company it is clearing is actually there.
    expect(lens.onCompanyParamChange).toHaveBeenCalledTimes(1);
    expect(lens.onCompanyParamChange).toHaveBeenLastCalledWith(["openai"]);

    // ...and the address is still the only writer: the link lands as an empty
    // param and the company goes, memory or no memory.
    rerender({ ...lens, companyParam: ["openai"] });
    rerender({ ...lens, companyParam: [] });
    expect(result.current.filters.company).toEqual([]);
    expect(lens.onCompanyParamChange).toHaveBeenCalledTimes(1);
  });

  it("lets a link's company outrank the remembered one, and leaves memory alone", async () => {
    writeEntry(BOARD_MEMORY_SCOPE, { company: ["openai"] });
    const { result } = renderHook((props) => useBoardController(props), {
      initialProps: { ...lens, companyParam: ["amazon"] },
    });
    await waitFor(() => expect(lastList()?.company).toEqual(["amazon"]));
    // Nothing was written to the address: it already said what it wanted.
    expect(lens.onCompanyParamChange).not.toHaveBeenCalled();
    expect(result.current.filters.company).toEqual(["amazon"]);
  });

  it("remembers what Reset all left behind, so a reset survives the trip", async () => {
    writeEntry(BOARD_MEMORY_SCOPE, { level_band: ["staff"], workplace_type: ["remote"] });
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.filters.level_band).toEqual(["staff"]));
    act(() => result.current.update(RESET_FILTERS));
    await waitFor(() =>
      expect(readEntry(BOARD_MEMORY_SCOPE)).toMatchObject({ level_band: [], workplace_type: [] }),
    );
  });

  it("never lets memory choose which population the board shows", async () => {
    // The mode is the one thing in `More filters` that is not remembered: open
    // roles is the board, and the side bar's Radar entry is the link back to it.
    writeEntry(BOARD_MEMORY_SCOPE, { status: "closed", dismissed_only: true, viewed: "unread" });
    const { result } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.filters.viewed).toBe("unread"));
    expect(result.current.filters).toMatchObject({ status: "open", dismissed_only: false });
    expect(result.current.mode).toBe("open");
  });

  it("does not record a dismissal that completes after unmount", async () => {
    const pending = deferred<DismissResult>();
    vi.spyOn(api, "dismissJob").mockReturnValue(pending.promise);
    const { result, unmount } = renderHook(() => useBoardController(lens));
    await waitFor(() => expect(result.current.list).toEqual(direct));
    act(() => result.current.dismiss(jobFixture));
    unmount();
    await act(async () => pending.resolve(dismissal));
    expect(result.current.dismissal).toBeNull();
  });
});


describe("Board controller and the reference set", () => {
  it("re-reads the page in place when estimates moved, keeping the rows on screen", async () => {
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    const before = listCalls();
    epoch.referenceVersion = 1;
    rerender(lens);
    await waitFor(() => expect(listCalls()).toBe(before + 1));
    expect(result.current.list).toEqual(direct);
  });
});

describe("Best fit that has nothing to rank by", () => {
  it("is said when the list comes back without an intent ranking, and not when it has one", async () => {
    // Fail-first: the Board never read `ranked_by`, so the sort kept saying
    // Best fit over a newest-first list.
    vi.spyOn(api, "jobs").mockResolvedValue({ ...jobListFixture });
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    act(() => result.current.update({ sort: "relevance" }));
    await waitFor(() => expect(result.current.list).not.toBeNull());
    await waitFor(() => expect(result.current.bestFitUnranked).toBe(true));

    vi.spyOn(api, "jobs").mockResolvedValue({ ...jobListFixture, ranked_by: "intent" });
    act(() => result.current.update({ offset: 0, limit: 21 }));
    rerender(lens);
    await waitFor(() => expect(result.current.bestFitUnranked).toBe(false));
  });

  it("is never said for another sort", async () => {
    vi.spyOn(api, "jobs").mockResolvedValue({ ...jobListFixture });
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    act(() => result.current.update({ sort: "first_seen" }));
    await waitFor(() => expect(result.current.list).not.toBeNull());
    expect(result.current.bestFitUnranked).toBe(false);
  });
});


describe("Board controller and a save made anywhere", () => {
  it("re-reads the page in place: the rows never leave, and one read goes out with the same filters", async () => {
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    const before = listCalls();
    const filters = lastList();
    app.favVersion = 1;
    rerender(lens);
    // The same render that saw the save still holds the rows: no skeleton.
    expect(result.current.list).toEqual(direct);
    await waitFor(() => expect(listCalls()).toBe(before + 1));
    expect(lastList()).toEqual(filters);
    expect(result.current.list).toEqual(direct);
  });
});


describe("Board reads", () => {
  it("a query already in the box at mount is in the first request, and nothing unfiltered goes first", async () => {
    app.search = "platform";
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });

    expect(listCalls()).toBe(1);
    expect(lastList()).toMatchObject({ q: "platform", sort: "relevance" });
  });

  /* The clock is faked only once the mount's own wait has run out, and
     without shouldAdvanceTime: real time leaking into the fake clock would
     blur the one millisecond this test turns on. */
  it("asks for a typed query 250 ms after the last keystroke, and not per keystroke", async () => {
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
    const before = listCalls();
    vi.useFakeTimers();
    try {
      app.search = "plat";
      rerender(lens);
      act(() => vi.advanceTimersByTime(200));
      // A keystroke inside the wait starts it again.
      app.search = "platform";
      rerender(lens);
      act(() => vi.advanceTimersByTime(249));
      expect(listCalls()).toBe(before);

      act(() => vi.advanceTimersByTime(1));
      expect(listCalls()).toBe(before + 1);
      expect(lastList()).toMatchObject({ q: "platform", sort: "relevance", offset: 0 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("a finished scan offers the changed list and moves no row until it is taken", async () => {
    const first = { ...jobListFixture, total: 2, items: [jobFixture, { ...jobFixture, id: 2, title: "Second" }] };
    const after = { ...first, total: 3, items: [{ ...jobFixture, id: 3, title: "Third" }, ...first.items] };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(first));
    const facetReads = vi.mocked(api.facets).mock.calls.length;

    vi.mocked(api.jobs).mockResolvedValue(after);
    epoch.runVersion = 1;
    rerender({ ...lens });
    await waitFor(() => expect(result.current.fresh).toEqual({ more: 1 }));
    expect(result.current.list).toEqual(first);
    expect(vi.mocked(api.facets).mock.calls.length).toBe(facetReads + 1);

    act(() => result.current.showFresh());
    expect(result.current.list).toEqual(after);
    expect(result.current.fresh).toBeNull();
  });

  it("a finished scan that changed nothing on this list offers nothing", async () => {
    vi.mocked(api.jobs).mockResolvedValue(jobListFixture);
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(jobListFixture));
    const reads = vi.mocked(api.jobs).mock.calls.length;

    epoch.runVersion = 1;
    rerender({ ...lens });
    await waitFor(() => expect(vi.mocked(api.jobs).mock.calls.length).toBeGreaterThan(reads));
    await act(async () => { await Promise.resolve(); });
    expect(result.current.fresh).toBeNull();
  });

  it("an edit to the filters withdraws an offered update", async () => {
    const first = { ...jobListFixture, total: 1 };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(first));
    vi.mocked(api.jobs).mockResolvedValue({ ...first, total: 4, items: [{ ...jobFixture, id: 9 }] });
    epoch.runVersion = 1;
    rerender({ ...lens });
    await waitFor(() => expect(result.current.fresh).not.toBeNull());

    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    expect(result.current.fresh).toBeNull();
  });

  it("a filter edit keeps the rows on screen, marked stale, until its own answer comes", async () => {
    const first = { ...jobListFixture, total: 2, items: [jobFixture, { ...jobFixture, id: 2, title: "Second" }] };
    const remote = { ...jobListFixture, total: 1, items: [{ ...jobFixture, id: 2, title: "Second" }] };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(first));
    expect(result.current.listStale).toBe(false);

    const answer = deferred<typeof remote>();
    vi.mocked(api.jobs).mockReturnValue(answer.promise);
    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    // No loading state: the board keeps its rows and its counts.
    expect(result.current.list).toEqual(first);
    expect(result.current.listStale).toBe(true);
    expect(result.current.total).toBe(2);
    await waitFor(() => expect(lastList()).toMatchObject({ workplace_type: ["remote"] }));

    await act(async () => answer.resolve(remote));
    expect(result.current.list).toEqual(remote);
    expect(result.current.listStale).toBe(false);
  });

  it("a row act on the stale rows does nothing, and works again once the answer comes", async () => {
    const first = { ...jobListFixture, total: 1 };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const favorite = vi.spyOn(api, "setFavorite").mockResolvedValue(undefined as never);
    const dismissJob = vi.spyOn(api, "dismissJob").mockResolvedValue(dismissal);
    const rule = vi.spyOn(api, "createScopeRule");
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(first));

    const answer = deferred<typeof first>();
    vi.mocked(api.jobs).mockReturnValue(answer.promise);
    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    expect(result.current.listStale).toBe(true);
    // A key on a focused row reaches these as a click would.
    act(() => result.current.toggleFav(jobFixture));
    act(() => result.current.dismiss(jobFixture));
    act(() => result.current.excludeVocabulary({ company: jobFixture.company, kind: "team", value: "API" }));
    expect(favorite).not.toHaveBeenCalled();
    expect(dismissJob).not.toHaveBeenCalled();
    expect(rule).not.toHaveBeenCalled();
    expect(result.current.list).toEqual(first);

    await act(async () => answer.resolve(first));
    expect(result.current.listStale).toBe(false);
    act(() => result.current.toggleFav(jobFixture));
    await waitFor(() => expect(favorite).toHaveBeenCalledWith(jobFixture.id, !jobFixture.is_favorite));
  });

  it("closes an open stage menu while a filter edit reads, and leaves it closed when the row comes back", async () => {
    const saved = { ...jobFixture, id: 101, is_favorite: true, pipeline_stage: "applied" as const };
    const first = { ...direct, items: [saved] };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const { result } = renderHook((props) => useBoardController(props), {
      initialProps: lens,
      wrapper: ({ children }: { children: ReactNode }) => <WithRowStageMenu>{children}</WithRowStageMenu>,
    });
    await waitFor(() => expect(result.current.list).toEqual(first));
    act(() => result.current.toggleFav(saved, document.createElement("button")));
    expect(result.current.stageMenu.openFor).toBe(saved.id);

    const answer = deferred<typeof first>();
    vi.mocked(api.jobs).mockReturnValue(answer.promise);
    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    expect(result.current.listStale).toBe(true);
    await waitFor(() => expect(result.current.stageMenu.openFor, "the drawn row answers nothing now").toBeNull());
    expect(result.current.stageMenu.menu).toBeNull();

    await act(async () => answer.resolve(first));
    expect(result.current.stageMenu.openFor).toBeNull();
  });

  it("an open related section stays drawn while the edit that closes it reads", async () => {
    app.search = "Staff Product Manager, API";
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    act(() => result.current.update({ include_related: true, offset: 0 }));
    await waitFor(() => expect(result.current.expanded).toBe(true));

    const answer = deferred<typeof direct>();
    vi.mocked(api.jobs).mockReturnValue(answer.promise);
    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    expect(result.current.listStale).toBe(true);
    expect(result.current.expanded).toBe(true);
    expect(result.current.pageableTotal).toBe(55);

    await act(async () => answer.resolve(direct));
    expect(result.current.listStale).toBe(false);
    expect(result.current.expanded).toBe(false);
  });

  it("a finished scan while a filter reads offers nothing against the old rows", async () => {
    const first = { ...jobListFixture, total: 1 };
    vi.mocked(api.jobs).mockResolvedValue(first);
    const { result, rerender } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(first));

    const answer = deferred<typeof first>();
    vi.mocked(api.jobs).mockReturnValue(answer.promise);
    act(() => result.current.updateFilters({ workplace_type: ["remote"] }));
    await waitFor(() => expect(lastList()).toMatchObject({ workplace_type: ["remote"] }));
    const reads = listCalls();

    // The old rows answer the old filters: a read for the new ones would
    // always differ from them and offer a change that is only the filter.
    epoch.runVersion = 1;
    rerender({ ...lens });
    await act(async () => { await Promise.resolve(); });
    expect(listCalls()).toBe(reads);
    expect(result.current.fresh).toBeNull();

    await act(async () => answer.resolve({ ...first, items: [{ ...jobFixture, id: 9 }] }));
    expect(result.current.listStale).toBe(false);
    expect(result.current.fresh).toBeNull();
  });
});

describe("Top picks and the Radar's lenses", () => {
  const TOP_PICKS = { topPicks: true };
  const sent = () => vi.mocked(api.jobs).mock.calls.map(([params]) => params);

  it.each([
    ["new today", { newSignalsOnly: true }, "new_today_only"],
    ["reposts", { repostsOnly: true }, "repost_today_only"],
  ] as const)("a %s lens still lit as Top picks opens narrows none of its reads", async (_, lit, param) => {
    Object.assign(app, lit);
    const { result, rerender } = renderHook((props) => useBoardController(props, TOP_PICKS), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    epoch.runVersion = 1;
    rerender({ ...lens });
    await waitFor(() => expect(vi.mocked(api.facets).mock.calls.length).toBeGreaterThan(1));
    await waitFor(() => expect(sent().filter((params) => params.limit !== 1).length).toBeGreaterThan(1));

    expect(lastList()).toMatchObject({ top_picks: true });
    expect(sent().filter((params) => params[param])).toEqual([]);
  });

  it("still narrows the Radar, which owns them", async () => {
    app.newSignalsOnly = true;
    const { result } = renderHook((props) => useBoardController(props), { initialProps: lens });
    await waitFor(() => expect(result.current.list).toEqual(direct));
    expect(lastList()).toMatchObject({ new_today_only: true });
  });
});

import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POSITION_ROUTE, positionPath } from "../../routing/paths";
import { api, type ApplicationCard } from "../../api";
import { ToastProvider } from "../../ui/Toast";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { forgetViewChoices } from "../../hooks/viewChoices";
import { ApplicationsScreen } from "./ApplicationsScreen";
import { useBoardController } from "./useBoardController";
import { ApiError } from "../../api/transport";
import { interviewFrom } from "./InterviewDialog";

/* The board's contracts: every move is reachable from a card's menu, lands at
 * once, says so with a way back, and Undo puts back exactly what the move
 * changed. Interviewing asks for its date first. A failed move does not leave
 * the card where the server never put it. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    applications: vi.fn(),
    calendar: vi.fn(async () => ({ items: [] })),
    week: vi.fn(async (start: Date, end: Date) => ({
      start: start.toISOString(), end: end.toISOString(), moved: [], due: [], still: [],
    })),
    setPursuit: vi.fn(),
    updateStep: vi.fn(),
    updateInterview: vi.fn(),
    dismissJob: vi.fn(),
    undismissJob: vi.fn(),
    setFavorite: vi.fn(),
    addInterview: vi.fn(),
    deleteInterview: vi.fn(),
    takeBack: vi.fn(),
    jobs: vi.fn(),
    viewChoices: vi.fn(),
    saveViewChoice: vi.fn(async (name: string, value: unknown) => ({ name, value })),
  },
}));

const appState = {
  openJob: vi.fn(), refreshStats: vi.fn(), favVersion: 0,
  // A write that landed bumps the version every surface re-reads on, as the provider does.
  savedChanged: vi.fn(() => { appState.favVersion += 1; }),
  compareIds: new Set<number>(), viewedIds: new Set<number>(), compareFull: false, compareCap: 3, toggleCompare: vi.fn(),
};
vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: () => appState, useJobActions: () => appState }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => appState }));

const considering = applicationCardFixture({ job_id: 1, title: "Staff Product Manager, API" });
const applied = applicationCardFixture({
  job_id: 2, pursuit_id: 20, stage: "applied", title: "Principal Engineering Manager", company: "stripe",
});
const rejected = applicationCardFixture({
  job_id: 3, pursuit_id: 30, stage: "rejected", ended_at_stage: "interviewing", title: "Head of Platform",
});

/** On the Board: the pipeline opens on its List, and these are the Board's contracts. */
const withProviders = (ui: ReactElement) => (
  <ToastProvider>
    <MemoryRouter initialEntries={["/pipeline/board"]}>
      <Routes><Route path="/pipeline/:tab" element={ui} /></Routes>
    </MemoryRouter>
  </ToastProvider>
);

const column = (name: string) => screen.getByRole("region", { name });
const tileOf = (card: ApplicationCard) => document.querySelector<HTMLElement>(`.app-tile[data-job-id="${card.job_id}"]`)!;
const openMenu = async (card: ApplicationCard) => {
  await userEvent.click(screen.getByRole("button", { name: msg("applications-card-actions", { title: card.title }) }));
  return screen.findByRole("dialog", { name: msg("applications-menu-label", { title: card.title }) });
};

/* The server's side of the board: a write changes what the next read says,
 * so a re-read after a move shows the move, as the real route does. */
let stored: ApplicationCard[] = [];

beforeEach(() => {
  vi.clearAllMocks();
  // Every column on show, as a person sets it from Columns: these contracts
  // are about the columns' content. The first visit's choice has its own test.
  forgetViewChoices({ "pipeline.board-hidden": [] });
  stored = [considering, applied, rejected];
  vi.mocked(api.applications).mockImplementation(async () => ({ applications: stored.map((card) => ({ ...card })) }));
  vi.mocked(api.setPursuit).mockImplementation(async (jobId, update) => {
    stored = stored.map((card) => (card.job_id === jobId && update.stage ? { ...card, stage: update.stage } : card));
    return {
    pursuit: {
      id: jobId * 10, stage: update.stage ?? "saved", priority: 3, notes: null,
      next_action: null, next_action_due: null, updated_at: "2026-11-04T12:00:00Z",
    },
    submission_id: null, ticked_step_id: null,
    } as Awaited<ReturnType<typeof api.setPursuit>>;
  });
  vi.mocked(api.setFavorite).mockImplementation(async (id, on) => ({ job_id: id, is_favorite: on }));
  vi.mocked(api.addInterview).mockImplementation(async (_jobId, interview) => ({
    interview: { id: 77, ...interview, outcome: null, notes: null, link: interview.link ?? null, format: interview.format ?? null,
      created_at: "2026-11-04T12:00:00Z", updated_at: "2026-11-04T12:00:00Z" },
  }) as Awaited<ReturnType<typeof api.addInterview>>);
  vi.mocked(api.deleteInterview).mockImplementation(async (_jobId, id) => ({ id, deleted: true }));
});

describe("the board", () => {
  it("at first shows Considering and the stages a role moves through, and hides the endings", async () => {
    forgetViewChoices({});
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");
    expect(screen.getAllByRole("region")).toHaveLength(5);
    for (const name of ["Considering", "Researching", "Applied", "Interviewing", "Offer"]) expect(column(name)).toBeInTheDocument();
    // A role being considered is on the board, where it can be dragged onward.
    expect(within(column("Considering")).getByText("Staff Product Manager, API")).toBeInTheDocument();
    expect(screen.queryByText("Head of Platform")).toBeNull();
    expect(screen.getByRole("button", { name: /^Columns/ })).toHaveAccessibleName(msg("applications-columns-hidden", { count: 2 }));
  });

  it("hides the columns the person hid, also when their choices are read after the board draws", async () => {
    forgetViewChoices();
    let answer!: () => void;
    vi.mocked(api.viewChoices).mockImplementationOnce(() => new Promise((resolve) => {
      answer = () => resolve({ choices: { "pipeline.board-hidden": ["saved", "offer", "decided", "closed"] } } as never);
    }));
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");
    expect(screen.getAllByRole("region"), "the first visit's columns while the read is out").toHaveLength(5);

    await act(async () => answer());
    await waitFor(() => expect(screen.getAllByRole("region")).toHaveLength(3));
    expect(screen.queryByRole("region", { name: /^Offer/ })).toBeNull();
  });

  it("puts each card in its stage's column, and an ending in its section with the stage it ended at", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");
    expect(within(column("Considering")).getByText("Staff Product Manager, API")).toBeInTheDocument();
    expect(within(column("Applied")).getByText("Principal Engineering Manager")).toBeInTheDocument();
    const closed = column(msg("applications-column-closed"));
    expect(within(closed).getByRole("group", { name: "Rejected" })).toHaveTextContent("Head of Platform");
    expect(within(closed).getByText(msg("applications-card-ended", { ending: "Rejected", stage: "Interviewing" })))
      .toBeInTheDocument();
    // An empty lane is its name and its count: no line of words under them.
    expect(column("Researching").querySelector(".app-tile")).toBeNull();
    expect(column("Researching")).toHaveTextContent(/^Researching\s*0$/);
  });

  it("draws an empty ending as its quiet heading alone, so the ending that holds a card stands out", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Head of Platform");
    const closed = column(msg("applications-column-closed"));
    const decided = column(msg("applications-column-decided"));
    expect(within(closed).getByRole("group", { name: "Rejected" })).not.toHaveAttribute("data-empty");
    const empty = [...within(decided).getAllByRole("group"), ...within(closed).getAllByRole("group")]
      .filter((group) => group.getAttribute("aria-label") !== "Rejected");
    expect(empty.length).toBeGreaterThan(0);
    for (const group of empty) {
      expect(group, `${group.getAttribute("aria-label")} is marked empty`).toHaveAttribute("data-empty");
      expect(group.textContent, "its heading and 0, and no line under it").toBe(`${group.getAttribute("aria-label")} 0`);
    }
  });

  it("moves a card from its menu at once, and Undo moves it back", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");

    const menu = await openMenu(considering);
    await userEvent.click(within(menu).getByRole("button", { name: "Researching" }));

    expect(within(column("Researching")).getByText("Staff Product Manager, API")).toBeInTheDocument();
    expect(within(column("Considering")).queryByText("Staff Product Manager, API")).toBeNull();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(1, { stage: "researching" }));

    const toast = await screen.findByText(msg("applications-moved", { title: considering.title, stage: "Researching" }));
    await userEvent.click(within(toast.closest("[role=status], .ui-toast")! as HTMLElement)
      .getByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenLastCalledWith(1, { stage: "saved" }));
    expect(api.setPursuit).toHaveBeenCalledTimes(2);
  });

  it("Undo of a move that sent the role's CV and letter takes that send back, and a move that sent nothing takes back none", async () => {
    const taken: string[] = [];
    vi.mocked(api.takeBack).mockImplementation(async (jobId, submission) => {
      taken.push(`role ${jobId}, send ${submission}`);
      return { documents: { drafts: [], for_review: [], submissions: [] } };
    });
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");
    const undo = async () => userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));

    await userEvent.click(within(await openMenu(considering)).getByRole("button", { name: "Researching" }));
    await undo();
    await waitFor(() => expect(api.setPursuit).toHaveBeenLastCalledWith(1, { stage: "saved" }));
    expect(taken).toEqual([]);

    const write = vi.mocked(api.setPursuit).getMockImplementation()!;
    vi.mocked(api.setPursuit).mockImplementationOnce(async (jobId, update) => ({ ...await write(jobId, update), submission_id: 41 }));
    await waitFor(() => expect(within(column("Considering")).getByText("Staff Product Manager, API")).toBeInTheDocument());
    await userEvent.click(within(await openMenu(considering)).getByRole("button", { name: "Applied" }));
    await undo();
    await waitFor(() => expect(taken).toEqual(["role 1, send 41"]));
    await waitFor(() => expect(within(column("Considering")).getByText("Staff Product Manager, API")).toBeInTheDocument());
    expect(api.setPursuit).toHaveBeenLastCalledWith(1, { stage: "saved" });
  });

  it("Undo of a move that ticked the Tailor your CV step opens it, before the role moves back", async () => {
    const step = stepFixture({ id: 61, text: "Tailor your CV", kind: "tailor_cv" });
    const role = applicationCardFixture({ job_id: 6, pursuit_id: 60, stage: "researching", title: "Clinic Platform Lead", steps: [step] });
    stored = [role];
    const writes: string[] = [];
    vi.mocked(api.setPursuit).mockImplementation(async (jobId, { stage }) => {
      writes.push(`move to ${stage}`);
      const ticks = stage === "applied" && stored[0].steps.length > 0;
      stored = [{ ...stored[0], stage: stage!, steps: ticks ? [] : stored[0].steps }];
      return { pursuit: { id: 60, job_id: jobId, stage }, submission_id: null, ticked_step_id: ticks ? 61 : null } as Awaited<ReturnType<typeof api.setPursuit>>;
    });
    vi.mocked(api.updateStep).mockImplementation(async (_jobId, id, { done }) => {
      writes.push(`step ${id} ${done ? "done" : "open"}`);
      stored = [{ ...stored[0], steps: done ? [] : [step] }];
      return { step, documents: { drafts: [], for_review: [], submissions: [] } };
    });
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(role.title);
    const undo = async () => userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));

    await userEvent.click(within(await openMenu(role)).getByRole("button", { name: "Applied" }));
    await undo();
    await waitFor(() => expect(writes).toEqual(["move to applied", "step 61 open", "move to researching"]));
    await waitFor(() => expect(within(column("Researching")).getByText(role.title)).toBeInTheDocument());
    await waitFor(() => expect(tileOf(role)).toHaveTextContent(msg("applications-step-tailor-cv")));

    // Ticked by the person before the move, the step is not the move's to open.
    stored = [{ ...stored[0], steps: [] }];
    writes.length = 0;
    await userEvent.click(within(await openMenu(role)).getByRole("button", { name: "Applied" }));
    await undo();
    await waitFor(() => expect(writes).toEqual(["move to applied", "move to researching"]));
  });

  it("opens the step again when the move back ticks it too", async () => {
    // A step the person opened again on a role applied to: Undo goes back to
    // Applied, and every move into Applied ticks the step.
    vi.mocked(api.setPursuit).mockImplementation(async (jobId, { stage }) => {
      stored = stored.map((card) => (card.job_id === jobId ? { ...card, stage: stage! } : card));
      return { pursuit: { id: 20, job_id: jobId, stage }, submission_id: null, ticked_step_id: 71 } as Awaited<ReturnType<typeof api.setPursuit>>;
    });
    vi.mocked(api.updateStep).mockResolvedValue({ step: stepFixture({ id: 71 }), documents: { drafts: [], for_review: [], submissions: [] } });
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(applied.title);
    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Offer" }));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenLastCalledWith(2, { stage: "applied" }));
    await waitFor(() => expect(api.updateStep).toHaveBeenCalledTimes(2));
    expect(vi.mocked(api.updateStep).mock.invocationCallOrder[1], "the last write leaves it open")
      .toBeGreaterThan(Math.max(...vi.mocked(api.setPursuit).mock.invocationCallOrder));
    expect(api.updateStep).toHaveBeenLastCalledWith(2, 71, { done: false });
  });

  it("Undo of a move away from Applied sends no draft: a send the move back makes is taken back", async () => {
    // A letter kept after applying is a draft. The server sends a role's
    // drafts on any move of the person's that applies, Undo's move included.
    const writes: string[] = [];
    vi.mocked(api.setPursuit).mockImplementation(async (jobId, { stage }) => {
      writes.push(`move to ${stage}`);
      stored = stored.map((card) => (card.job_id === jobId ? { ...card, stage: stage! } : card));
      return { pursuit: { id: 20, job_id: jobId, stage }, submission_id: stage === "applied" ? 42 : null, ticked_step_id: null } as Awaited<ReturnType<typeof api.setPursuit>>;
    });
    vi.mocked(api.takeBack).mockImplementation(async (_jobId, submission) => {
      writes.push(`take back ${submission}`);
      return { documents: { drafts: [], for_review: [], submissions: [] } };
    });
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(applied.title);
    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Researching" }));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(writes).toEqual(["move to researching", "move to applied", "take back 42"]));
    await waitFor(() => expect(within(column("Applied")).getByText(applied.title)).toBeInTheDocument());
  });

  it("writes nothing when a Networking card is moved to Researching, the column it already shows in", async () => {
    const networking = applicationCardFixture({ job_id: 4, pursuit_id: 40, stage: "networking", title: "Director of Product" });
    stored = [...stored, networking];
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Director of Product");

    const menu = await openMenu(networking);
    await userEvent.click(within(menu).getByRole("button", { name: "Researching" }));

    expect(within(column("Researching")).getByText("Director of Product")).toBeInTheDocument();
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: msg("applications-move-undo") })).toBeNull();
  });

  it("re-reads the board when a move fails, and says the move did not happen", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");
    vi.mocked(api.setPursuit).mockRejectedValueOnce(new Error("offline"));
    const reads = vi.mocked(api.applications).mock.calls.length;

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Offer" }));

    expect(await screen.findByText(msg("applications-move-failed", { title: applied.title }))).toBeInTheDocument();
    await waitFor(() => expect(vi.mocked(api.applications).mock.calls.length).toBeGreaterThan(reads));
    expect(within(column("Applied")).getByText("Principal Engineering Manager")).toBeInTheDocument();
  });

  it("offers to leave the pipeline at every stage, and Undo asks for the role back at the stage it left", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");

    const first = await openMenu(considering);
    expect(within(first).getByRole("button", { name: msg("applications-menu-remove") })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    const second = await openMenu(applied);
    expect(within(second).getByRole("button", { name: "Withdrawn" })).toBeInTheDocument();
    await userEvent.click(within(second).getByRole("button", { name: msg("applications-menu-remove") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledWith(applied.job_id, false));
    expect(screen.queryByText(msg("applications-remove-failed", { title: applied.title }))).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenLastCalledWith(applied.job_id, true, { restore: true }));
  });
});

describe("moving into Interviewing", () => {
  // The month the form opens on is the clock's: fix the date, nothing else.
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 10, 0));
  });
  afterEach(() => vi.useRealTimers());

  it("asks when the interview is first, and Cancel writes nothing", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-cancel") }));

    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(within(column("Applied")).getByText("Principal Engineering Manager")).toBeInTheDocument();
  });

  it("moves the card and records the interview, and Undo takes both back", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-round-add") }));
    await userEvent.type(within(dialog).getByLabelText(msg("applications-interview-round-name")), "Hiring manager call{Enter}");
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
    await userEvent.click(within(dialog).getByRole("button", {
      name: msg("applications-interview-submit", { stage: "Interviewing" }),
    }));

    await waitFor(() => expect(api.addInterview).toHaveBeenCalledTimes(1));
    expect(api.setPursuit).toHaveBeenCalledWith(2, { stage: "interviewing" });
    expect(vi.mocked(api.addInterview).mock.calls[0]).toEqual([2, {
      label: "Hiring manager call",
      scheduled_at: new Date(2026, 10, 12).toISOString(),
      all_day: true,
      format: null,
      link: null,
    }]);
    expect(within(column("Interviewing")).getByText("Principal Engineering Manager")).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.deleteInterview).toHaveBeenCalledWith(2, 77));
    expect(api.setPursuit).toHaveBeenLastCalledWith(2, { stage: "applied" });
  });

  it("takes back the interview when the move fails, and says so when it cannot", async () => {
    const kept = msg("applications-move-failed-interview-kept", { title: applied.title });
    const tryMove = async () => {
      await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
      const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
      await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
      await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) }));
      await waitFor(() => expect(api.deleteInterview).toHaveBeenCalledWith(2, 77));
      await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-cancel") }));
    };
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");

    // The move fails and its interview is taken back: the form said so, and
    // nothing is left behind to tell of.
    vi.mocked(api.setPursuit).mockRejectedValueOnce(new Error("offline"));
    await tryMove();
    expect(screen.queryByText(kept)).toBeNull();

    // The move fails and so does taking the interview back: it is there,
    // and the person is told before a second try adds another.
    vi.mocked(api.setPursuit).mockRejectedValueOnce(new Error("offline"));
    vi.mocked(api.deleteInterview).mockRejectedValueOnce(new Error("offline"));
    await tryMove();
    expect(await screen.findByText(kept)).toBeInTheDocument();
    expect(within(column("Applied")).getByText("Principal Engineering Manager"), "the role did not move").toBeInTheDocument();
  });

  it("keeps the interview when Undo's move back fails behind a newer move of the same role", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
    await userEvent.click(within(dialog).getByRole("button", {
      name: msg("applications-interview-submit", { stage: "Interviewing" }),
    }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(2, { stage: "interviewing" }));

    // Undo's move back hangs, a newer move of the same role is asked for
    // behind it, and then the move back fails: the newer move decides.
    let failBack: (error: Error) => void = () => undefined;
    vi.mocked(api.setPursuit).mockImplementationOnce(() => new Promise((_, reject) => { failBack = reject; }));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenLastCalledWith(2, { stage: "applied" }));
    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Researching" }));
    failBack(new Error("offline"));

    await waitFor(() => expect(api.setPursuit).toHaveBeenLastCalledWith(2, { stage: "researching" }));
    await waitFor(() => expect(within(column("Researching")).getByText("Principal Engineering Manager")).toBeInTheDocument());
    expect(api.deleteInterview, "the move back did not land, so its interview stays").not.toHaveBeenCalled();
  });

  it("says a change was not saved when the role moved back and its interview could not be taken out", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(applied.title);
    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
    await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) }));
    vi.mocked(api.deleteInterview).mockRejectedValueOnce(new Error("offline"));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));

    expect(await screen.findByText(msg("applications-change-failed", { title: applied.title }))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-undo-failed", { title: applied.title })), "it did move back").toBeNull();
    expect(within(column("Applied")).getByText(applied.title)).toBeInTheDocument();
  });

  it("keeps the form open with what was typed when its interview fails to save, and moves only once it saves", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");
    vi.mocked(api.addInterview).mockRejectedValueOnce(new Error("offline"));

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
    const save = within(dialog).getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) });
    await userEvent.click(save);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(msg("applications-move-failed", { title: applied.title }));
    expect(within(dialog).getByRole("button", { name: "Thu, Nov 12" }), "the day picked stays picked").toHaveAttribute("aria-pressed", "true");
    expect(within(column("Applied")).getByText("Principal Engineering Manager"), "nothing moved").toBeInTheDocument();
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(screen.queryByText(msg("applications-moved", { title: applied.title, stage: "Interviewing" }))).toBeNull();

    await userEvent.click(save);
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-interview-title") })).toBeNull());
    expect(api.setPursuit).toHaveBeenLastCalledWith(2, { stage: "interviewing" });
    expect(within(column("Interviewing")).getByText("Principal Engineering Manager")).toBeInTheDocument();
  });

  it("sends a timed interview at the reader's own clock time, and a blank round as Interview", () => {
    const sent = interviewFrom({ label: " ", day: "2026-11-12", clock: "14:30", format: "video", link: "" });
    expect(sent).toEqual({
      label: msg("applications-interview-default-label"),
      scheduled_at: new Date(2026, 10, 12, 14, 30).toISOString(),
      all_day: false,
      format: "video",
      link: null,
    });
  });
});

/** The page hidden or shown again, as a tab left and come back to. */
const pageIs = (state: DocumentVisibilityState) => act(async () => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
});

describe("a view left open past midnight", () => {
  const EVENING = new Date(2026, 10, 4, 23, 58);
  const due = applicationCardFixture({
    job_id: 5, pursuit_id: 50, stage: "applied", title: "Director of Platform",
    steps: [stepFixture({ id: 1, text: "Send the references", due: new Date(2026, 10, 4, 12).toISOString() })],
    next_action: "Send the references", next_action_due: new Date(2026, 10, 4, 12).toISOString(),
  });
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(EVENING);
    stored = [due];
  });
  afterEach(() => {
    vi.useRealTimers();
    Reflect.deleteProperty(document, "visibilityState");
  });
  const headings = () => screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);
  const overdue = msg("applications-upnext-overdue");

  it("moves Up next's step from Today to Overdue by itself", async () => {
    render(atRoute("/pipeline/up-next"));
    await screen.findByText("Send the references");
    expect(headings()).not.toContain(overdue);
    await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
    expect(headings()).toContain(overdue);
  });

  it("follows when the page is shown again after a night in the background", async () => {
    render(atRoute("/pipeline/up-next"));
    await screen.findByText("Send the references");
    await pageIs("hidden");
    await act(() => vi.advanceTimersByTimeAsync(10 * 3_600_000));
    await pageIs("visible");
    expect(headings()).toContain(overdue);
  });

  it("marks the board's card overdue and moves This week on to the new day", async () => {
    const { unmount } = render(atRoute("/pipeline/board"));
    await screen.findByText("Director of Platform");
    const step = () => tileOf(due).textContent;
    const today = step();
    await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
    expect(today).not.toMatch(/overdue/i);
    expect(step()).toMatch(/overdue/i);
    unmount();

    vi.setSystemTime(EVENING);
    render(atRoute("/pipeline/week"));
    await waitFor(() => expect(vi.mocked(api.week).mock.lastCall?.[1]).toEqual(new Date(2026, 10, 5)));
    await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
    expect(vi.mocked(api.week).mock.lastCall?.slice(0, 2)).toEqual([new Date(2026, 9, 30), new Date(2026, 10, 6)]);
  });
});

const atRoute = (path: string) => (
  <ToastProvider>
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path="/pipeline/:tab" element={<ApplicationsScreen />} /></Routes>
    </MemoryRouter>
  </ToastProvider>
);
/** As the app mounts a screen: anew on every path, since its route boundary
 *  is keyed on the path. Whatever a tab must remember has to outlive that. */
function RemountedOnPath() {
  return <ApplicationsScreen key={useLocation().pathname} />;
}
const atRouteRemounting = (path: string) => (
  <ToastProvider>
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path="/pipeline/:tab" element={<RemountedOnPath />} /></Routes>
    </MemoryRouter>
  </ToastProvider>
);
const columnsButton = () => screen.getByRole("button", { name: /^Columns/ });
const openColumnsMenu = async () => {
  await userEvent.click(columnsButton());
  return screen.findByRole("dialog", { name: msg("applications-columns") });
};
const openFilterMenu = async () => {
  await userEvent.click(screen.getByRole("button", { name: msg("shared-filters") }));
  return screen.findByRole("dialog", { name: msg("applications-filter-menu") });
};

describe("hiding columns", () => {
  it("hides a column from its own menu, leaving no trace on the board, and remembers it on the next visit", async () => {
    const { unmount } = render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Head of Platform");
    const closedName = msg("applications-column-closed");

    await userEvent.click(screen.getByRole("button", { name: msg("applications-column-menu", { column: closedName }) }));
    const menu = await screen.findByRole("dialog", { name: msg("applications-column-menu", { column: closedName }) });
    await userEvent.click(within(menu).getByRole("button", { name: msg("applications-column-hide") }));

    expect(screen.queryByRole("region", { name: closedName })).toBeNull();
    expect(screen.queryByText("Head of Platform")).toBeNull();
    expect(columnsButton()).toHaveAccessibleName(msg("applications-columns-hidden", { count: 1 }));
    unmount();

    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");
    expect(screen.queryByRole("region", { name: closedName })).toBeNull();
    const columns = await openColumnsMenu();
    await userEvent.click(within(columns).getByRole("checkbox", { name: new RegExp(`^${closedName}`) }));
    expect(within(column(closedName)).getByText("Head of Platform")).toBeInTheDocument();
    expect(columnsButton()).toHaveAccessibleName(msg("applications-columns"));
  });

  it("keeps the last shown column: its box and its Hide are off", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Staff Product Manager, API");
    const columns = await openColumnsMenu();
    const boxes = within(columns).getAllByRole("checkbox");
    for (const box of boxes.slice(1)) await userEvent.click(box);

    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(boxes[0]).toBeChecked();
    expect(boxes[0]).toBeDisabled();
    await userEvent.click(within(columns).getByRole("button", { name: msg("applications-columns-show-all") }));
    expect(screen.getAllByRole("region")).toHaveLength(7);
  });

  it("says so when a move sends a card into a hidden column, and keeps its Undo", async () => {
    forgetViewChoices({ "pipeline.board-hidden": ["offer"] });
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText("Principal Engineering Manager");

    await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Offer" }));

    expect(await screen.findByText(msg("applications-moved-hidden", { title: applied.title, stage: "Offer", column: "Offer" })))
      .toBeInTheDocument();
    expect(screen.queryByText("Principal Engineering Manager")).toBeNull();
    expect(screen.getByRole("button", { name: msg("applications-move-undo") })).toBeInTheDocument();
  });

  it("on the List a move says only where the role went: the hidden columns are the Board's", async () => {
    forgetViewChoices({ "pipeline.board-hidden": ["researching"] });
    vi.mocked(api.jobs).mockResolvedValue({ items: [], total: 0, limit: 500, offset: 0 } as never);
    render(atRoute("/pipeline/list"));
    await screen.findByText(considering.title);

    await userEvent.click(screen.getByRole("button", { name: msg("applications-card-actions", { title: considering.title }) }));
    const menu = await screen.findByRole("dialog", { name: msg("applications-menu-label", { title: considering.title }) });
    await userEvent.click(within(menu).getByRole("button", { name: "Researching" }));

    expect(await screen.findByText(msg("applications-moved", { title: considering.title, stage: "Researching" }))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-moved-hidden", { title: considering.title, stage: "Researching", column: "Researching" }))).toBeNull();
  });
});

describe("filtering", () => {
  const due = applicationCardFixture({
    job_id: 4, pursuit_id: 40, stage: "applied", title: "Director of Product", company: "notion",
    next_action: "Send the case study", next_action_due: new Date(Date.now() - 2 * 86_400_000).toISOString(),
  });
  beforeEach(() => {
    stored = [considering, applied, due, rejected];
  });

  it("shows only the matches, and counts each column as matches of all, an emptied one as none of all", async () => {
    render(atRoute("/pipeline/board"));
    await screen.findByText("Director of Product");

    const menu = await openFilterMenu();
    await userEvent.click(within(menu).getByRole("checkbox", { name: new RegExp(`^${msg("applications-quick-overdue")}`) }));
    await userEvent.keyboard("{Escape}");

    expect(screen.queryByText("Principal Engineering Manager")).toBeNull();
    expect(within(column("Applied")).getByText("Director of Product")).toBeInTheDocument();
    expect(within(column("Applied")).getByText(msg("applications-column-count-of", { count: 1, total: 2 }))).toBeInTheDocument();
    // A lane the filter empties says so in its count alone.
    expect(within(column("Considering")).getByText(msg("applications-column-count-of", { count: 0, total: 1 }))).toBeInTheDocument();
    expect(column("Considering").querySelector(".app-tile")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: msg("applications-filter-remove", { filter: msg("applications-quick-overdue") }) }));
    expect(screen.getByText("Principal Engineering Manager")).toBeInTheDocument();
    expect(within(column("Considering")).queryByText(msg("applications-column-count-of", { count: 0, total: 1 }))).toBeNull();
  });

  it("highlights instead: every card stays, the matches marked and the rest not", async () => {
    render(atRoute("/pipeline/board?only=overdue"));
    await screen.findByText("Director of Product");
    expect(screen.queryByText("Principal Engineering Manager")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: msg("applications-filter-highlight-instead") }));

    expect(tileOf(due)).toHaveAttribute("data-match", "true");
    expect(tileOf(applied)).toHaveAttribute("data-match", "false");
    expect(tileOf(considering)).toHaveAttribute("data-match", "false");
    await userEvent.click(screen.getByRole("button", { name: msg("applications-mode-only") }));
    expect(screen.queryByText("Principal Engineering Manager")).toBeNull();
  });

  it("searches the company and the title, and Reset all clears it", async () => {
    render(atRoute("/pipeline/board"));
    await screen.findByText("Director of Product");

    await userEvent.type(screen.getByRole("searchbox", { name: msg("applications-search-label") }), "stripe");
    expect(screen.getByText("Principal Engineering Manager")).toBeInTheDocument();
    expect(screen.queryByText("Director of Product")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: msg("applications-filter-reset") }));
    expect(screen.getByText("Director of Product")).toBeInTheDocument();
    expect(screen.getByRole("searchbox", { name: msg("applications-search-label") })).toHaveValue("");
  });

  it("keeps each view's filter to itself: the board's is not on Up next, and each tab finds its own again", async () => {
    render(atRouteRemounting("/pipeline/board"));
    await screen.findByText("Director of Product");
    const search = () => screen.getByRole("searchbox", { name: msg("applications-search-label") });

    await userEvent.type(search(), "stripe");
    expect(screen.queryByText("Director of Product")).toBeNull();

    // Up next holds Notion's overdue step, which the board's search hides.
    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }));
    expect(await screen.findByText("Send the case study")).toBeInTheDocument();
    expect(search()).toHaveValue("");
    expect(screen.queryByRole("button", { name: msg("applications-filter-reset") })).toBeNull();
    await userEvent.type(search(), "zzz");
    expect(screen.getByText(msg("applications-no-matches"))).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-board") }));
    expect(search()).toHaveValue("stripe");
    expect(await screen.findByText("Principal Engineering Manager")).toBeInTheDocument();
    expect(screen.queryByText("Director of Product")).toBeNull();

    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }));
    expect(search()).toHaveValue("zzz");
    expect(screen.getByText(msg("applications-no-matches"))).toBeInTheDocument();
  });

  it("finds This week's filter again after a visit to another view, as the other views do", async () => {
    render(atRouteRemounting("/pipeline/week"));
    const search = () => screen.getByRole("searchbox", { name: msg("applications-search-label") });
    await userEvent.type(search(), "stripe");

    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-board") }));
    await screen.findByText("Director of Product");
    expect(search()).toHaveValue("");

    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-week") }));
    await waitFor(() => expect(search()).toHaveValue("stripe"));
  });

  it("offers each view only the filters that can match there, and drops one the address carries that the view does not", async () => {
    function Address() {
      return <output data-testid="address">{useLocation().search}</output>;
    }
    vi.mocked(api.jobs).mockResolvedValue({ items: [], total: 0, limit: 500, offset: 0 } as never);
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/pipeline/list?only=quiet,high_priority"]}>
          <Routes><Route path="/pipeline/:tab" element={<><ApplicationsScreen /><Address /></>} /></Routes>
        </MemoryRouter>
      </ToastProvider>,
    );
    const offered = async () => {
      // The button counts the filters on, so its name starts with Filters.
      await userEvent.click(screen.getByRole("button", { name: new RegExp(`^${msg("shared-filters")}`) }));
      const menu = await screen.findByRole("dialog", { name: msg("applications-filter-menu") });
      const names = within(menu).getAllByRole("checkbox").map((box) => box.getAttribute("aria-label") ?? box.textContent ?? "");
      await userEvent.keyboard("{Escape}");
      return names;
    };
    const has = (names: string[], label: string) => names.some((name) => name.startsWith(label));
    const highPriority = msg("applications-quick-high-priority");
    const quiet = msg("applications-quick-quiet");
    const stalled = msg("applications-quick-stalled");
    const needsNext = msg("applications-quick-needs-next");
    const chip = (label: string) => screen.queryByRole("button", { name: msg("applications-filter-remove", { filter: label }) });

    // The List: roles in Considering never go quiet or stall and are owed no next step yet.
    await screen.findByRole("tab", { name: msg("shell-tab-pipeline-list"), selected: true });
    expect(chip(highPriority)).toBeInTheDocument();
    expect(chip(quiet)).toBeNull();
    const list = await offered();
    for (const label of [msg("applications-quick-overdue"), msg("applications-quick-due-week"), highPriority, msg("applications-card-posting-closed")]) {
      expect(has(list, label), label).toBe(true);
    }
    expect(has(list, quiet)).toBe(false);
    expect(has(list, stalled)).toBe(false);
    expect(has(list, needsNext)).toBe(false);
    expect(list).toHaveLength(4);

    // The next change writes only what the List holds.
    await userEvent.click(chip(highPriority)!);
    expect(screen.getByTestId("address").textContent).toBe("");

    // Up next: every row has a date, so none needs a next step.
    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") }));
    const upNext = await offered();
    expect(has(upNext, needsNext)).toBe(false);
    expect(has(upNext, quiet)).toBe(true);
    expect(has(upNext, stalled)).toBe(true);
    expect(upNext).toHaveLength(6);

    await userEvent.click(screen.getByRole("tab", { name: msg("shell-tab-pipeline-board") }));
    expect(await offered()).toHaveLength(7);
  });

  it("draws no count in the toolbar, filtering or not: the views show what they hold", async () => {
    render(atRoute("/pipeline/board?only=overdue"));
    await screen.findByText("Director of Product");
    const toolbar = document.querySelector<HTMLElement>(".app-pipeline-toolbar")!;
    expect(toolbar.textContent).not.toMatch(/\d+ of \d+|\bapplications?\b|things? due/);
    expect(within(toolbar).getByRole("button", { name: msg("applications-filter-reset") })).toBeInTheDocument();
  });
});

describe("the cards and the tabs", () => {
  it("marks a dead posting on its card at every stage, and a role nobody checks any more", async () => {
    stored = [
      applicationCardFixture({ ...considering, posting_status: "closed" }),
      applicationCardFixture({ ...applied, posting_status: "closed" }),
      applicationCardFixture({ ...rejected, posting_status: "open", company_unfollowed: true }),
    ];
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(considering.title);

    const closed = msg("applications-card-posting-closed");
    // Considering, whose card leads with nothing, and a stage that moves,
    // whose card leads with its next step: the mark stands on both.
    expect(within(tileOf(considering)).getByText(closed)).toBeInTheDocument();
    expect(within(tileOf(applied)).getByText(closed)).toBeInTheDocument();
    expect(tileOf(applied)).toHaveAttribute("data-posting-closed");
    expect(within(tileOf(rejected)).getByText(msg("jobs-unfollowed-badge"))).toBeInTheDocument();
    expect(within(tileOf(rejected)).queryByText(closed), "nothing says closed about a posting nobody read").toBeNull();
  });

  it("links each card's title to its posting, on the Workspace past Considering", async () => {
    render(withProviders(<ApplicationsScreen />));
    const title = await screen.findByText("Principal Engineering Manager");
    expect(title.closest("a")).toHaveAttribute("href", `${positionPath(applied.company, 2)}?tab=workspace`);
  });

  it("lists what is due by day under Up next, overdue first, each row opening its application", async () => {
    const now = Date.now();
    stored = [
      applicationCardFixture({ ...considering, steps: undefined, next_action: "Ask for an intro", next_action_due: new Date(now - 3 * 86_400_000).toISOString() }),
      { ...applied, next_interview: {
        id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: new Date(now + 7 * 86_400_000).toISOString(), all_day: false, format: "video", link: null,
      } },
      rejected,
    ];
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/pipeline/up-next"]}>
          <Routes><Route path="/pipeline/:tab" element={<ApplicationsScreen />} /></Routes>
        </MemoryRouter>
      </ToastProvider>,
    );
    expect(await screen.findByRole("tab", { name: msg("shell-tab-pipeline-up-next") })).toHaveAttribute("aria-selected", "true");
    const days = await screen.findAllByRole("region");
    expect(days[0]).toHaveAccessibleName(msg("applications-upnext-overdue"));
    // A row is its words, with what kind it is in its lead: a tick that
    // finishes a step, or the mark of an interview.
    expect(within(days[0]).getByText("Ask for an intro")).toBeInTheDocument();
    expect(within(days[0]).getByRole("button", { name: msg("applications-upnext-done-label", { step: "Ask for an intro" }) })).toBeInTheDocument();
    expect(within(days[1]).getByText("Hiring manager call")).toBeInTheDocument();
    expect(within(days[1]).getByRole("img", { name: msg("applications-month-legend-interview") })).toBeInTheDocument();
    expect(within(days[1]).queryByRole("button", { name: msg("applications-upnext-done-label", { step: "Hiring manager call" }) }), "a round is not ticked off").toBeNull();
    expect(within(days[1]).getByRole("link"), "Up next opens on the Workspace").toHaveAttribute("href", `${positionPath(applied.company, 2)}?tab=workspace`);
    expect(within(days[0]).getByRole("link"), "whatever the stage").toHaveAttribute("href", `${positionPath(considering.company, considering.job_id)}?tab=workspace`);
    expect(screen.queryByText("Head of Platform")).toBeNull();
  });

  it("ticks only the step whose tick was pressed in Up next, and Undo opens it again", async () => {
    const now = Date.now();
    const follow = stepFixture({ id: 11, text: "Follow up", due: new Date(now - 2 * 86_400_000).toISOString() });
    const intro = stepFixture({ id: 12, text: "Ask for an intro", due: new Date(now - 86_400_000).toISOString() });
    stored = [applicationCardFixture({ ...considering, steps: [follow, intro] })];
    vi.mocked(api.updateStep).mockImplementation(async (jobId, stepId, update) => {
      stored = stored.map((card) => card.job_id !== jobId ? card : {
        ...card, steps: update.done ? card.steps.filter((one) => one.id !== stepId) : [follow, intro],
      });
      return {
        step: { ...intro, done_at: update.done ? new Date().toISOString() : null },
        documents: { drafts: [], for_review: [], submissions: [] },
      };
    });
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/pipeline/up-next"]}>
          <Routes><Route path="/pipeline/:tab" element={<ApplicationsScreen />} /></Routes>
        </MemoryRouter>
      </ToastProvider>,
    );
    const tick = (step: string) => screen.queryByRole("button", { name: msg("applications-upnext-done-label", { step }) });
    await waitFor(() => expect(tick("Ask for an intro")).toBeInTheDocument());

    await userEvent.click(tick("Ask for an intro")!);
    await waitFor(() => expect(api.updateStep).toHaveBeenCalledWith(considering.job_id, 12, { done: true }));
    expect(tick("Ask for an intro"), "the ticked step leaves").toBeNull();
    expect(tick("Follow up"), "the other step of the same role stays").toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.updateStep).toHaveBeenLastCalledWith(considering.job_id, 12, { done: false }));
    expect(api.updateStep).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(tick("Ask for an intro")).toBeInTheDocument());
  });

  it("brings a day picked in the month into view in Up next and marks its rows; an arrow moves the mark without scrolling", async () => {
    const today = new Date();
    const late = new Date(today.getFullYear(), today.getMonth(), today.getDate(), 23, 58);
    stored = [
      applicationCardFixture({ ...considering, steps: undefined, next_action: "Ask for an intro", next_action_due: new Date(Date.now() - 3 * 86_400_000).toISOString() }),
      { ...applied, next_interview: { id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: late.toISOString(), all_day: false, format: "video", link: null } },
    ];
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = vi.fn(function (this: Element) { scrolled.push(this); });
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/pipeline/up-next"]}>
          <Routes><Route path="/pipeline/:tab" element={<ApplicationsScreen />} /></Routes>
        </MemoryRouter>
      </ToastProvider>,
    );
    const row = (text: string) => screen.getByText(text).closest("li")!;
    await screen.findByText("Hiring manager call");
    const interview = row("Hiring manager call");
    const overdue = row("Ask for an intro");
    // Up next starts on today: today's rows are marked from the first paint, no other day's.
    expect(interview).toHaveAttribute("data-picked");
    expect(overdue).not.toHaveAttribute("data-picked");

    const key = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    const cell = document.querySelector<HTMLElement>(`[data-day="${key}"]`)!;
    await userEvent.click(cell);

    expect(interview).toHaveAttribute("data-picked");
    expect(overdue).not.toHaveAttribute("data-picked");
    expect(scrolled).toEqual([interview.closest("section")]);

    // The arrow walks to tomorrow: today's row is no longer marked, and nothing scrolls.
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(interview).not.toHaveAttribute("data-picked"));
    expect(scrolled).toHaveLength(1);
  });
});

/* jsdom lays nothing out, so the board's geometry is drawn here: a column
 * every 264px from the left, 252px wide, and a split column's sections
 * stacked 200px apart from y 40. */
const COLUMN_ORDER = ["saved", "researching", "applied", "interviewing", "offer", "decided", "closed"];
const box = (x: number, y: number, width: number, height: number) =>
  ({ x, y, width, height, left: x, top: y, right: x + width, bottom: y + height, toJSON: () => ({}) }) as DOMRect;

function layOut() {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this.classList.contains("app-board-scroll")) return box(0, 0, 2400, 900);
    const columnElement = this.closest<HTMLElement>("[data-drop-column]");
    if (!columnElement) return box(0, 0, 0, 0);
    const left = COLUMN_ORDER.indexOf(columnElement.dataset.dropColumn!) * 264;
    if (this === columnElement) return box(left, 0, 252, 900);
    const sections = [...columnElement.querySelectorAll("[data-drop-stage]")];
    const index = sections.indexOf(this);
    return index >= 0 ? box(left, 40 + index * 200, 252, 180) : box(left, 40, 252, 100);
  });
}

/** The middle of a column, or of one of its sections. */
const over = (columnId: string, section = 0) => ({
  clientX: COLUMN_ORDER.indexOf(columnId) * 264 + 126,
  clientY: 40 + section * 200 + 90,
});
const nextFrame = () => act(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));

/** Press a card, carry it to `to`, and let a frame draw it there. */
async function carry(card: ApplicationCard, to: { clientX: number; clientY: number }) {
  const tile = tileOf(card);
  fireEvent.pointerDown(tile, { pointerId: 1, button: 0, clientX: 900, clientY: 100 });
  fireEvent.pointerMove(tile, { pointerId: 1, ...to });
  await nextFrame();
  return tile;
}

/** The board, and a stand-in for the posting a press opens. */
const renderRouted = () => render(
  <ToastProvider>
    <MemoryRouter initialEntries={["/pipeline/board"]}>
      <Routes>
        <Route path="/pipeline/:tab" element={<ApplicationsScreen />} />
        <Route path={POSITION_ROUTE} element={<p>Opened the application</p>} />
      </Routes>
    </MemoryRouter>
  </ToastProvider>,
);

describe("dragging a card", () => {
  const capture = vi.fn();
  beforeEach(() => {
    layOut();
    capture.mockClear();
    Element.prototype.setPointerCapture = capture;
  });
  afterEach(() => {
    vi.restoreAllMocks();
    delete (Element.prototype as Partial<Element>).setPointerCapture;
  });

  it("marks the column a drop would land in, and moves the card there at once, with Undo", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    const tile = await carry(applied, over("offer"));
    expect(tile).toHaveAttribute("data-dragging");
    expect(column("Offer")).toHaveAttribute("data-drop-target");
    expect(column("Applied")).not.toHaveAttribute("data-drop-target");

    fireEvent.pointerUp(tile, { pointerId: 1, ...over("offer") });
    expect(within(column("Offer")).getByText(applied.title)).toBeInTheDocument();
    expect(column("Offer")).not.toHaveAttribute("data-drop-target");
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(2, { stage: "offer" }));
    expect(await screen.findByRole("button", { name: msg("applications-move-undo") })).toBeInTheDocument();
  });

  it("does not open the application the drop ends on, while a press that barely moves still opens it", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    const tile = await carry(applied, over("offer"));
    expect(capture).toHaveBeenCalledTimes(1);
    fireEvent.pointerUp(tile, { pointerId: 1, ...over("offer") });
    fireEvent.click(within(column("Offer")).getByText(applied.title));
    expect(screen.queryByText("Opened the application")).toBeNull();

    capture.mockClear();
    const link = within(column("Offer")).getByRole("link", { name: applied.title });
    fireEvent.pointerDown(link, { pointerId: 2, button: 0, clientX: 1446, clientY: 100 });
    fireEvent.pointerMove(link, { pointerId: 2, clientX: 1448, clientY: 101 });
    fireEvent.pointerUp(link, { pointerId: 2, clientX: 1448, clientY: 101 });
    // Captured on the press, the click would go to the card and not its link.
    expect(capture).not.toHaveBeenCalled();
    fireEvent.click(link);
    expect(await screen.findByText("Opened the application")).toBeInTheDocument();
  });

  it("asks for the interview's date when dropped on Interviewing, and Cancel leaves the card where it was", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    const tile = await carry(applied, over("interviewing"));
    fireEvent.pointerUp(tile, { pointerId: 1, ...over("interviewing") });

    const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    expect(api.setPursuit).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-cancel") }));
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(within(column("Applied")).getByText(applied.title)).toBeInTheDocument();
  });

  it("lands in the section under the pointer in a split column", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    const tile = await carry(applied, over("decided", 2));
    const decided = column(msg("applications-column-decided"));
    expect(within(decided).getByRole("group", { name: "Withdrawn" })).toHaveAttribute("data-drop-target");
    expect(decided).not.toHaveAttribute("data-drop-target");

    fireEvent.pointerUp(tile, { pointerId: 1, ...over("decided", 2) });
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(2, { stage: "withdrawn" }));
  });

  it("changes nothing dropped back on its own column, or given up with Escape", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    let tile = await carry(applied, over("applied"));
    expect(column("Applied")).not.toHaveAttribute("data-drop-target");
    fireEvent.pointerUp(tile, { pointerId: 1, ...over("applied") });

    tile = await carry(applied, over("offer"));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(tile).not.toHaveAttribute("data-dragging");
    expect(column("Offer")).not.toHaveAttribute("data-drop-target");
    fireEvent.pointerUp(tile, { pointerId: 1, ...over("offer") });
    fireEvent.click(within(tile).getByRole("link"));

    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(within(column("Applied")).getByText(applied.title)).toBeInTheDocument();
    expect(screen.queryByText("Opened the application")).toBeNull();
  });

  it("leaves the card's menu button to its own press", async () => {
    renderRouted();
    await screen.findByText(applied.title);
    const button = screen.getByRole("button", { name: msg("applications-card-actions", { title: applied.title }) });
    fireEvent.pointerDown(button, { pointerId: 1, button: 0, clientX: 900, clientY: 100 });
    fireEvent.pointerMove(button, { pointerId: 1, ...over("offer") });
    await nextFrame();
    expect(tileOf(applied)).not.toHaveAttribute("data-dragging");
    expect(column("Offer")).not.toHaveAttribute("data-drop-target");
    fireEvent.pointerUp(button, { pointerId: 1, ...over("offer") });
    expect(within(column("Applied")).getByText(applied.title)).toBeInTheDocument();
    expect(api.setPursuit).not.toHaveBeenCalled();
  });
});

/* A control that acts and then leaves the page takes the keyboard's place
 * with it. Each of these would leave focus on the page's body without the
 * view naming where it goes. */
describe("keeping the keyboard's place", () => {
  const cardMenu = (card: ApplicationCard, within_: HTMLElement) =>
    within(within_).getByRole("button", { name: msg("applications-card-actions", { title: card.title }) });
  const columnMenu = (name: string) => screen.getByRole("button", { name: msg("applications-column-menu", { column: name }) });

  it("follows a card moved from its menu into its new column", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(considering.title);
    await userEvent.click(within(await openMenu(considering)).getByRole("button", { name: "Researching" }));
    await waitFor(() => expect(cardMenu(considering, column("Researching"))).toHaveFocus());
  });

  it("goes beside a card that moves where it is not drawn, and beside a hidden column", async () => {
    render(withProviders(<ApplicationsScreen />));
    await screen.findByText(considering.title);

    await userEvent.click(columnMenu("Researching"));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-column-hide") }));
    await waitFor(() => expect(columnMenu("Applied")).toHaveFocus());

    // Researching is hidden now, and Considering held only this card: its
    // column's menu takes the place.
    await userEvent.click(within(await openMenu(considering)).getByRole("button", { name: "Researching" }));
    await waitFor(() => expect(columnMenu("Considering")).toHaveFocus());
  });

  it("follows a card into Interviewing once its interview is saved", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 10, 0));
    try {
      render(withProviders(<ApplicationsScreen />));
      await screen.findByText(applied.title);
      await userEvent.click(within(await openMenu(applied)).getByRole("button", { name: "Interviewing" }));
      const dialog = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
      await userEvent.click(within(dialog).getByRole("button", { name: "Thu, Nov 12" }));
      await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-interview-submit", { stage: "Interviewing" }) }));
      await waitFor(() => expect(cardMenu(applied, column("Interviewing"))).toHaveFocus());
    } finally {
      vi.useRealTimers();
    }
  });

  it("hands a removed filter chip's place to the chip beside it, then to Filters", async () => {
    const due = applicationCardFixture({
      job_id: 4, pursuit_id: 40, stage: "applied", title: "Director of Product", company: "notion",
      next_action: "Send the case study", next_action_due: new Date(Date.now() - 2 * 86_400_000).toISOString(),
    });
    stored = [considering, applied, due];
    render(atRoute("/pipeline/board"));
    await screen.findByText(considering.title);
    const menu = await openFilterMenu();
    const overdue = msg("applications-quick-overdue");
    const needsNext = msg("applications-quick-needs-next");
    for (const label of [overdue, needsNext]) {
      await userEvent.click(within(menu).getByRole("checkbox", { name: new RegExp(`^${label}`) }));
    }
    await userEvent.keyboard("{Escape}");
    const chip = (label: string) => screen.getByRole("button", { name: msg("applications-filter-remove", { filter: label }) });

    await userEvent.click(chip(overdue));
    await waitFor(() => expect(chip(needsNext)).toHaveFocus());
    await userEvent.click(chip(needsNext));
    await waitFor(() => expect(screen.getByRole("button", { name: new RegExp(`^${msg("shared-filters")}`) })).toHaveFocus());
  });
});

/* An empty pipeline, and a filter that leaves nothing, each look one way in
 * every view: the Board, the List and Up next say the same thing. */
describe("the pipeline's empty states", () => {
  const search = () => screen.getByRole("searchbox", { name: msg("applications-search-label") });

  it("draws one empty state in every view while nothing is saved, with the way to Radar", async () => {
    stored = [];
    render(atRoute("/pipeline/board"));
    for (const tab of [null, msg("shell-tab-pipeline-up-next"), msg("shell-tab-pipeline-list")]) {
      if (tab) await userEvent.click(screen.getByRole("tab", { name: tab }));
      expect(await screen.findByText(msg("applications-empty"))).toBeInTheDocument();
      expect(screen.getByText(msg("applications-empty-hint"))).toBeInTheDocument();
      expect(screen.getByRole("link", { name: msg("applications-empty-radar") })).toHaveAttribute("href", "/");
      expect(screen.queryByRole("region", { name: "Considering" }), "no empty columns under it").toBeNull();
      expect(screen.queryByText(msg("applications-upnext-empty"))).toBeNull();
    }
  });

  it("says once that nothing matches when the filters empty the whole board, and otherwise leaves it to each column's count", async () => {
    stored = [considering, applied];
    render(atRoute("/pipeline/board"));
    await screen.findByText(considering.title);

    await userEvent.type(search(), "zzz");
    expect(screen.getAllByText(msg("applications-no-matches"))).toHaveLength(1);
    expect(screen.getByRole("button", { name: msg("applications-filter-reset") }), "the way back is in the toolbar").toBeInTheDocument();

    await userEvent.clear(search());
    await userEvent.type(search(), "stripe");
    expect(screen.queryByText(msg("applications-no-matches"))).toBeNull();
    expect(within(column("Considering")).getByText(msg("applications-column-count-of", { count: 0, total: 1 }))).toBeInTheDocument();
  });

  it("says nothing matches in the same words in the List and Up next", async () => {
    const due = applicationCardFixture({
      job_id: 4, pursuit_id: 40, stage: "saved", title: "Director of Product", company: "notion",
      next_action: "Send the case study", next_action_due: new Date(Date.now() + 86_400_000).toISOString(),
    });
    stored = [due];
    for (const path of ["/pipeline/list", "/pipeline/up-next"]) {
      const { unmount } = render(atRoute(path));
      await screen.findByText(/Director of Product/);
      await userEvent.type(search(), "zzz");
      expect(screen.getByText(msg("applications-no-matches"))).toBeInTheDocument();
      unmount();
    }
  });
});

describe("the board's writes", () => {
  const step = stepFixture({ id: 12, text: "Ask for an intro", due: "2026-11-03T10:00:00Z" });
  const round = { id: 5, position: 5, calendar_uid: "interview-5@roleband", label: "Hiring manager call", scheduled_at: "2026-11-02T10:00:00Z", all_day: false, format: "video" as const, link: null };
  // The board's writes chain on promises alone, with no timer: one turn of
  // the event loop runs every step they have queued.
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });

  async function renderBoard() {
    const hook = renderHook(() => useBoardController(), { wrapper: ({ children }) => <ToastProvider>{children}</ToastProvider> });
    await waitFor(() => expect(hook.result.current.cards).toHaveLength(stored.length));
    return hook;
  }

  it("announces a ticked step and a round's outcome to every surface, as the posting's writes are", async () => {
    stored = [applicationCardFixture({ ...applied, steps: [step], awaiting_outcome: round })];
    vi.mocked(api.updateStep).mockResolvedValue({ step } as Awaited<ReturnType<typeof api.updateStep>>);
    vi.mocked(api.updateInterview).mockResolvedValue({} as Awaited<ReturnType<typeof api.updateInterview>>);
    const { result } = await renderBoard();
    const card = result.current.cards[0];

    act(() => result.current.finishStep(card, step));
    await waitFor(() => expect(appState.savedChanged).toHaveBeenCalledWith({ jobId: card.job_id, saved: true }));
    act(() => result.current.setOutcome(card, round, "passed"));
    await waitFor(() => expect(appState.savedChanged).toHaveBeenCalledTimes(2));
  });

  it("names the CV its card said waits with a tick of Review your CV, and none with any other", async () => {
    const review = { ...step, id: 62, kind: "review_cv" as const };
    stored = [applicationCardFixture({ ...applied, steps: [step, review], cv_to_review: 6 })];
    vi.mocked(api.updateStep).mockResolvedValue({ step } as Awaited<ReturnType<typeof api.updateStep>>);
    const { result } = await renderBoard();
    const card = result.current.cards[0];
    act(() => result.current.finishStep(card, step));
    await waitFor(() => expect(api.updateStep).toHaveBeenLastCalledWith(card.job_id, step.id, { done: true }));
    act(() => result.current.finishStep(card, review));
    await waitFor(() => expect(api.updateStep).toHaveBeenLastCalledWith(card.job_id, 62, { done: true, choose_draft: 6 }));
  });

  it("says that the CV changed, and not to try again, when another draft took the place of the one its card named", async () => {
    const review = { ...step, id: 62, kind: "review_cv" as const };
    stored = [applicationCardFixture({ ...applied, steps: [review], cv_to_review: 6 })];
    const { result } = await renderBoard();
    const card = result.current.cards[0];
    const changed = msg("applications-cv-changed", { title: card.title });
    const failed = msg("applications-change-failed", { title: card.title });

    vi.mocked(api.updateStep).mockRejectedValueOnce(new ApiError("the CV the tick names no longer waits", 404, "document-not-found"));
    stored = [{ ...stored[0], cv_to_review: 7 }];
    act(() => result.current.finishStep(card, review));
    expect(await screen.findByText(changed)).toBeInTheDocument();
    expect(screen.queryByText(failed)).toBeNull();
    await waitFor(() => expect(result.current.cards[0]).toMatchObject({ cv_to_review: 7, steps: [review] }));

    // Any other failure is one to try again.
    vi.mocked(api.updateStep).mockRejectedValueOnce(new ApiError("offline", 503));
    act(() => result.current.finishStep(result.current.cards[0], review));
    expect(await screen.findByText(failed)).toBeInTheDocument();
  });

  it("holds a tick behind a move of the same role, in the order they were asked for", async () => {
    stored = [applicationCardFixture({ ...applied, steps: [step] })];
    let landed: () => void = () => undefined;
    vi.mocked(api.setPursuit).mockImplementationOnce(() => new Promise((resolve) => {
      landed = () => resolve({ pursuit: {} } as Awaited<ReturnType<typeof api.setPursuit>>);
    }));
    vi.mocked(api.updateStep).mockResolvedValue({ step } as Awaited<ReturnType<typeof api.updateStep>>);
    const { result } = await renderBoard();
    const card = result.current.cards[0];

    act(() => { void result.current.move(card, "interviewing", undefined); });
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(card.job_id, { stage: "interviewing" }));
    act(() => result.current.finishStep(card, step));
    await settle();
    expect(api.updateStep, "the tick waits for the move").not.toHaveBeenCalled();

    await act(async () => landed());
    await settle();
    expect(api.updateStep, "one turn is enough for the tick to follow the move").toHaveBeenCalledWith(card.job_id, step.id, { done: true });
  });

  it("puts back no outcome when Undo is pressed on a round's outcome, and reads once more only if that fails", async () => {
    stored = [applicationCardFixture({ ...applied, awaiting_outcome: round })];
    vi.mocked(api.updateInterview).mockResolvedValue({} as Awaited<ReturnType<typeof api.updateInterview>>);
    const { result } = await renderBoard();
    act(() => result.current.setOutcome(result.current.cards[0], round, "passed"));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.updateInterview).toHaveBeenLastCalledWith(applied.job_id, round.id, { outcome: null }));
    expect(api.updateInterview).toHaveBeenNthCalledWith(1, applied.job_id, round.id, { outcome: "passed" });
  });

  it("says a failed Hide did not save, in the words every other change uses, and restores the posting", async () => {
    vi.mocked(api.dismissJob).mockResolvedValue({} as Awaited<ReturnType<typeof api.dismissJob>>);
    vi.mocked(api.undismissJob).mockResolvedValue({} as Awaited<ReturnType<typeof api.undismissJob>>);
    vi.mocked(api.setFavorite).mockRejectedValue(new ApiError("down", 500));
    const { result } = await renderBoard();
    act(() => result.current.dismiss(result.current.cards.find((card) => card.job_id === considering.job_id)!));
    expect(await screen.findByText(msg("applications-change-failed", { title: considering.title }))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-remove-failed", { title: considering.title }))).toBeNull();
    expect(api.undismissJob, "what was done is taken back").toHaveBeenCalledWith(considering.job_id);
  });

  it("puts the card back in its place after a failed Hide, though the board cannot be read either", async () => {
    vi.mocked(api.dismissJob).mockRejectedValue(new Error("offline"));
    const { result } = await renderBoard();
    const before = result.current.cards.map((card) => card.job_id);
    vi.mocked(api.applications).mockRejectedValue(new Error("offline"));
    act(() => result.current.dismiss(result.current.cards.find((card) => card.job_id === applied.job_id)!));
    expect(await screen.findByText(msg("applications-change-failed", { title: applied.title }))).toBeInTheDocument();
    expect(result.current.cards.map((card) => card.job_id)).toEqual(before);
  });

  it("dismisses the posting again when Undo cannot star the role back, so it is not left unstarred and undismissed", async () => {
    vi.mocked(api.dismissJob).mockResolvedValue({} as Awaited<ReturnType<typeof api.dismissJob>>);
    vi.mocked(api.undismissJob).mockResolvedValue({} as Awaited<ReturnType<typeof api.undismissJob>>);
    vi.mocked(api.setFavorite).mockResolvedValueOnce({ job_id: 1, is_favorite: false });
    vi.mocked(api.setFavorite).mockRejectedValueOnce(new ApiError("down", 500));
    const { result } = await renderBoard();
    act(() => result.current.dismiss(result.current.cards.find((card) => card.job_id === considering.job_id)!));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    expect(await screen.findByText(msg("applications-undo-failed", { title: considering.title }))).toBeInTheDocument();
    expect(api.dismissJob, "dismissed once, and again after the failed Undo").toHaveBeenCalledTimes(2);
    expect(api.undismissJob).toHaveBeenCalledTimes(1);

    // The card is off the board, so the message holds the only way back.
    vi.mocked(api.setFavorite).mockResolvedValueOnce({ job_id: 1, is_favorite: true });
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    // The third write: the refused Undo sent the same words as its second.
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledTimes(3));
    expect(api.setFavorite).toHaveBeenLastCalledWith(considering.job_id, true, { restore: true });
    expect(api.undismissJob).toHaveBeenCalledTimes(2);
  });
});

/* One row leads the place: its views, then the tools of the view on screen.
 * The row is the place's and stays while views change; the tools are each
 * view's own. */
describe("the Pipeline's one row", () => {
  const tabs = () => screen.getByRole("tablist", { name: msg("applications-tabs-label") });
  const search = () => screen.getByRole("searchbox", { name: msg("applications-search-label") });

  it("holds the views and the view's tools together, under a title that is the page's heading and is not drawn", async () => {
    render(atRoute("/pipeline/board"));
    await screen.findByText(considering.title);
    const row = tabs().closest(".app-pipeline-toolbar");
    expect(row, "the views stand in the row").not.toBeNull();
    expect(row).toContainElement(search());
    expect(row).toContainElement(screen.getByRole("button", { name: msg("applications-columns") }));
    expect(document.querySelectorAll(".app-pipeline-toolbar"), "one row, not one a view").toHaveLength(1);

    const title = screen.getByRole("heading", { level: 1, name: msg("shell-nav-pipeline") });
    expect(title).toHaveClass("sr-only");
    expect(document.querySelector(".page-hero"), "no title block above the row").toBeNull();
  });

  it("keeps the row, and the keyboard on its tabs, while the view under it changes", async () => {
    render(atRoute("/pipeline/board"));
    await screen.findByText(considering.title);
    const row = tabs().closest(".app-pipeline-toolbar");
    const bar = tabs();
    screen.getByRole("tab", { name: msg("shell-tab-pipeline-board") }).focus();

    await userEvent.keyboard("{ArrowRight}");
    const upNext = screen.getByRole("tab", { name: msg("shell-tab-pipeline-up-next") });
    expect(upNext).toHaveAttribute("aria-selected", "true");
    expect(upNext, "the tab the arrow moved to holds the focus").toHaveFocus();
    expect(tabs(), "the same bar, not a new one").toBe(bar);
    // The view that left took its tools with it; the one that came drew its own.
    expect(screen.queryByRole("button", { name: msg("applications-columns") }), "Up next has no columns").toBeNull();
    expect(row).toContainElement(search());
  });
});

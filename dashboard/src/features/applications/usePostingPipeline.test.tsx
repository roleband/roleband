import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useCallback, useEffect, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ApplicationDetail, type Job, type JobDetail, type PursuitStage } from "../../api";
import { ApiError } from "../../api/transport";
import { ToastProvider } from "../../ui/Toast";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture, stepFixture } from "../../test/fixtures";
import { historyDays } from "../../test/historyDays";
import { msg } from "../../test/msg";
import { interviewWhen } from "./interviewWords";
import { recordDay } from "./recordDays";
import { time } from "../../copy/format";
import type { RoleTab } from "./roleLink";
import { forgetViewChoices } from "../../hooks/viewChoices";
import { ErrorBoundary } from "../../ui/ErrorBoundary";
import { loadPostingWorkspace, postingWorkspaceNow } from "./postingWorkspaceChunk";
import { usePostingPipeline } from "./usePostingPipeline";

/* The pipeline's part of a posting. Off the board it is the star and nothing
 * else, and the posting has no tabs; on it, the star's place holds the
 * pipeline's own stage button, menu and moves, the side column gains a
 * Pipeline section (the stage, the priority, its days with the application's
 * history, and what waits), the posting reads in two tabs, the posting and the
 * Workspace, and it knows whether the person has applied. The API is a small
 * store, so a re-read after a write shows the write. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    application: vi.fn(),
    setPursuit: vi.fn(),
    undoMove: vi.fn(),
    setFavorite: vi.fn(),
    addInterview: vi.fn(),
    deleteInterview: vi.fn(),
    activity: vi.fn(),
    updateStep: vi.fn(),
    keepDocument: vi.fn(),
    documentFile: vi.fn(),
    sendDrafts: vi.fn(),
    takeBack: vi.fn(),
    discardDraft: vi.fn(),
    chooseDraft: vi.fn(),
    unchooseDraft: vi.fn(),
    viewChoices: vi.fn(),
  },
}));

/* The Workspace's own chunk, its load and what is here of it open to a spec
 * that needs it late or lost. */
vi.mock("./postingWorkspaceChunk", async (importOriginal) => {
  const real = await importOriginal<typeof import("./postingWorkspaceChunk")>();
  return { postingWorkspaceNow: vi.fn(real.postingWorkspaceNow), loadPostingWorkspace: vi.fn(real.loadPostingWorkspace) };
});

/* A write that landed bumps the version every reader of the role re-reads on,
 * and the screen draws again, as the provider does. */
let redraw: () => void = () => undefined;
const appState = {
  refreshStats: vi.fn(),
  savedChanged: vi.fn(() => {
    appState.favVersion += 1;
    redraw();
  }),
  favVersion: 0,
};
vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: () => appState, useJobActions: () => appState }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => appState }));

/* The notes page's editor stands in here: it keeps every save it is handed, so
 * a spec can call the one a role's page held after another role opened, as
 * the page's last save does when it closes on a role switch. */
const notesSaves: ((notes: string, was: string) => Promise<unknown>)[] = [];
vi.mock("./NotesEditor", () => ({
  default: ({ onSave }: { onSave: (notes: string, was: string) => Promise<unknown> }) => {
    notesSaves.push(onSave);
    return <p>Notes page</p>;
  },
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => { resolve = res; });
  return { promise, resolve };
}

const TITLE = "Staff Product Manager, API";
const DAY = 86_400_000;
/** The page's clock: the harness renders with it, and the fixtures' dates and what a test expects to read are worked out from it. */
const NOW = new Date();
const daysAgo = (days: number) => new Date(NOW.getTime() - days * DAY).toISOString();
/** Tomorrow at noon, the reader's time: "tomorrow" whatever the hour now. */
const tomorrowNoon = () => {
  const d = NOW;
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, 12).toISOString();
};

let detail: ApplicationDetail | null;
/** The posting as the server holds it, where another window changed it. */
let serverPosting: JobDetail | null = null;

function posting(overrides: Partial<JobDetail> = {}): JobDetail {
  return jobDetailFixture({ id: 101, company: "openai", title: TITLE, is_favorite: false, pursuit: null, ...overrides });
}

function pursuit(stage: PursuitStage) {
  return {
    id: 10, job_id: 101, stage, priority: 3, notes: null, next_action: null, next_action_due: null,
    created_at: daysAgo(20), updated_at: daysAgo(9),
  };
}

/** The posting's bar, its side column and whether it reads as applied, as the
 *  posting screen draws them, around the posting's own state. */
function Posting({ initial, other, asked = null }: { initial: Job; other?: Job; asked?: RoleTab | null }) {
  const [job, setJob] = useState<Job | null>(initial);
  const [tab, setTab] = useState<RoleTab | null>(asked);
  const [, setDrawn] = useState(0);
  useEffect(() => {
    redraw = () => setDrawn((n) => n + 1);
    return () => { redraw = () => undefined; };
  }, []);
  const [column, setColumn] = useState<HTMLElement | null>(null);
  const [offered, setOffered] = useState(false);
  const showSaved = useCallback((on: boolean) => setJob((prev) => prev && { ...prev, is_favorite: on }), []);
  const paintPosting = useCallback(
    (stage: PursuitStage) =>
      setJob((prev) => (prev?.pursuit ? { ...prev, pursuit: { ...prev.pursuit, stage } } : prev)),
    [],
  );
  const onSave = () => {
    void api.setFavorite(initial.id, true);
    showSaved(true);
  };
  // The server's copy of the posting is the one the screen opened on, unless a
  // spec says otherwise: these specs' failed writes change nothing there.
  const rereadPosting = useCallback(() => setJob(serverPosting ?? initial), [initial]);
  const paintNotes = useCallback(
    (id: number, notes: string | null) => setJob((prev) => (prev?.pursuit && prev.id === id ? { ...prev, pursuit: { ...prev.pursuit, notes } } : prev)),
    [],
  );
  const startPursuit = useCallback(
    (made: NonNullable<Job["pursuit"]>) => setJob((prev) => (prev && !prev.pursuit ? { ...prev, pursuit: made } : prev)),
    [],
  );
  const pipeline = usePostingPipeline(job, {
    showSaved, paintPosting, paintNotes, startPursuit, rereadPosting, onSave, now: NOW, column, tab, onTab: setTab,
  });
  return (
    <>
      <nav aria-label="Posting bar">{pipeline.control}</nav>
      <nav aria-label="Roles and tabs">
        {other && <button type="button" onClick={() => setJob(other)}>Open the other role</button>}
        {other && <button type="button" onClick={() => setJob(initial)}>Back to the first role</button>}
        <button type="button" onClick={() => setTab("posting")}>Tab: posting</button>
        <button type="button" onClick={() => setTab("workspace")}>Tab: workspace</button>
        <button type="button" onClick={pipeline.startCv}>Start the CV</button>
        <button type="button" onClick={pipeline.openCv}>Open the CV</button>
        <button type="button" onClick={() => pipeline.readCv(() => setOffered(true))}>Press the CV step</button>
      </nav>
      <p data-testid="tab">{pipeline.tab ?? "no tabs"}</p>
      <p data-testid="cv-tab">{pipeline.cvTab ? "shown" : "none"}</p>
      <p data-testid="notes">{job?.pursuit?.notes ?? ""}</p>
      <p data-testid="starred">{job?.is_favorite ? "starred" : "not starred"}</p>
      <main aria-label="Main column">{pipeline.tab === "workspace" || pipeline.tab === "cv" ? pipeline.workspace : "The posting"}</main>
      <aside aria-label="Side column" ref={setColumn}>{pipeline.section}</aside>
      <p>{pipeline.applied ? "View posting" : "View & apply"}</p>
      <p data-testid="offered">{offered ? "a new CV is offered" : "nothing is offered"}</p>
      <p data-testid="cv">{pipeline.cv.state}{pipeline.cvMoves ? ", starting moves the role" : ""}</p>
    </>
  );
}

function renderPosting(job: JobDetail, asked: RoleTab | null = null, other?: JobDetail) {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/company/openai/job/101"]}>
        <Posting initial={job} other={other} asked={asked} />
      </MemoryRouter>
    </ToastProvider>,
  );
}

const bar = () => screen.getByRole("navigation", { name: "Posting bar" });
const column = () => screen.getByRole("complementary", { name: "Side column" });
const main = () => screen.getByRole("main", { name: "Main column" });
/** The saved star in the bar: it carries the stage in its label alone. */
const stageNamed = (stage: string) => msg("applications-stage-star", { stage });
const menuOf = () => screen.findByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) });

/** The Pipeline section's value for `term`, or undefined when the row is not shown. */
function row(term: string): HTMLElement | undefined {
  const dt = within(column()).queryAllByRole("term").find((t) => t.textContent === term);
  return (dt?.nextElementSibling as HTMLElement | null) ?? undefined;
}
/** The person goes to another window over this one, and comes back. */
async function comeBack() {
  const shown = vi.spyOn(document, "visibilityState", "get");
  for (const state of ["hidden", "visible"] as const) {
    shown.mockReturnValue(state);
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
  }
  shown.mockRestore();
}
async function findRow(term: string): Promise<HTMLElement> {
  await waitFor(() => expect(row(term), `the ${term} row`).toBeDefined());
  return row(term)!;
}

beforeEach(() => {
  vi.clearAllMocks();
  appState.favVersion = 0;
  detail = null;
  serverPosting = null;
  vi.mocked(api.application).mockImplementation(async () => {
    if (!detail) throw new ApiError("not on the board", 404);
    return structuredClone(detail);
  });
  vi.mocked(api.setPursuit).mockImplementation(async (_jobId, update) => {
    if (detail) detail = { ...detail, application: { ...detail.application, ...update } as ApplicationDetail["application"] };
    return { pursuit: { ...pursuit("saved"), ...update }, move_id: update.stage ? 7 : null } as Awaited<ReturnType<typeof api.setPursuit>>;
  });
  vi.mocked(api.activity).mockResolvedValue({ items: [] } as Awaited<ReturnType<typeof api.activity>>);
  vi.mocked(api.setFavorite).mockImplementation(async (_jobId, on) => {
    if (detail) detail = on ? { ...detail, application: { ...detail.application, starred: true } } : null;
    return { job_id: 101, is_favorite: on };
  });
});

describe("a posting off the board", () => {
  it("shows the star alone: no stage, no Pipeline section, and applying is still the action", async () => {
    renderPosting(posting());
    expect(within(bar()).getByRole("button", { name: msg("jobs-save"), pressed: false })).toBeInTheDocument();
    expect(within(column()).queryByText(msg("applications-posting-row"))).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("View & apply")).toBeInTheDocument();
    expect(screen.getByTestId("tab"), "a role outside the pipeline reads as one posting").toHaveTextContent("no tabs");
    expect(api.application, "a role off the board asks the pipeline nothing").not.toHaveBeenCalled();
  });

  it("treats a role pursued in Considering without its star as off the board, as the board does", async () => {
    renderPosting(posting({ pursuit: pursuit("saved") }), "workspace");
    expect(screen.getByTestId("tab"), "an address naming the Workspace gives a role off the board no tabs").toHaveTextContent("no tabs");
    expect(within(bar()).getByRole("button", { name: msg("jobs-save"), pressed: false })).toBeInTheDocument();
    expect(within(column()).queryByText(msg("applications-posting-row"))).toBeNull();
    expect(api.application).not.toHaveBeenCalled();
  });

  it("turns the star into Considering in the same place once saved, and adds the section", async () => {
    renderPosting(posting());
    detail = applicationDetailFixture({
      application: applicationCardFixture({ stage: "saved", starred: true, stage_since: daysAgo(0) }),
      stages_reached: [{ stage: "saved", at: daysAgo(0) }],
    });
    await userEvent.click(within(bar()).getByRole("button", { name: msg("jobs-save") }));
    expect(api.setFavorite).toHaveBeenCalledWith(101, true);
    expect(await within(bar()).findByRole("button", { name: stageNamed("Considering") })).toBeInTheDocument();
    expect(within(bar()).queryByRole("button", { name: msg("jobs-save") }), "no second star beside the stage").toBeNull();
    expect((await findRow(msg("applications-posting-stage"))).textContent).toBe(msg("taxonomy-stage-saved"));
    expect(await findRow(msg("applications-fact-days")), "saved just now: no count of zero days")
      .toHaveTextContent(new RegExp(`^${msg("applications-posting-since-today")}`));
    expect(row(msg("applications-posting-next-step")), "no step set, no Next step row").toBeUndefined();
    expect(row(msg("applications-posting-interview")), "no interview booked, no Interview row").toBeUndefined();
    expect(screen.getByText("View & apply")).toBeInTheDocument();
  });
});

describe("a posting on the board", () => {
  it("names the stage in the star's label alone, and its days in the section", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(12) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const days = await findRow(msg("applications-fact-days"));
    expect(days).toHaveTextContent(/^12 days/);
    expect(within(bar()).getByRole("button", { name: stageNamed("Applied") }), "the bar holds controls, not the stage's word")
      .toHaveTextContent("");
    expect(within(bar()).queryByText("Applied")).toBeNull();
    expect(within(bar()).queryByText(/\d+d\b|days/)).toBeNull();
    expect(screen.getByText("View posting")).toBeInTheDocument();
  });

  it("says what waits in rows of their own, in plain words with nothing to press but the history", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        pursuit_id: 10, stage: "applied", stage_since: daysAgo(3),
        next_action: "Email the recruiter", next_action_due: tomorrowNoon(),
      }),
    });
    const { unmount } = renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const tomorrow = msg("applications-posting-due-day", { offset: 1, date: "" });
    const step = await findRow(msg("applications-posting-next-step"));
    expect(step.textContent, "the step alone: its date has a row of its own").toBe("Email the recruiter");
    const due = row(msg("applications-posting-due"))!;
    expect(due.textContent).toBe(tomorrow);
    expect(due, "a date still to come is plain").not.toHaveClass("jd-pipeline-late");
    expect(column().querySelector(".ui-badge"), "no pill in the section").toBeNull();
    // The rows hold three controls, the stage, the priority and the history,
    // and lead nowhere else: the Workspace is a tab of this same screen.
    expect(row(msg("applications-posting-stage"))!.textContent).toBe(msg("taxonomy-stage-applied"));
    expect(within(column()).queryAllByRole("link"), "no way out to another page").toEqual([]);
    expect(within(column()).getAllByRole("button").map((button) => button.getAttribute("aria-label") ?? button.textContent))
      .toEqual([
        msg("applications-posting-stage-pick", { stage: msg("taxonomy-stage-applied") }),
        msg("applications-card-priority", { level: msg("applications-priority-none") }),
        msg("applications-posting-history-title"),
      ]);
    expect(row(msg("applications-posting-interview")), "no interview booked, no Interview row").toBeUndefined();
    expect(within(bar()).queryByText(tomorrow), "due tomorrow: the section says it, the bar does not").toBeNull();
    unmount();

    // A step with no date has no Due row.
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        pursuit_id: 10, stage: "applied", stage_since: daysAgo(3), next_action: "Email the recruiter", next_action_due: null,
      }),
    });
    const undated = renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    expect((await findRow(msg("applications-posting-next-step"))).textContent).toBe("Email the recruiter");
    expect(row(msg("applications-posting-due")), "no date set, no Due row").toBeUndefined();
    undated.unmount();

    // Overdue, the one state the board paints red.
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        pursuit_id: 10, stage: "applied", stage_since: daysAgo(3),
        next_action: "Email the recruiter", next_action_due: daysAgo(2),
      }),
    });
    const second = renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const late = msg("applications-card-overdue", { days: 2 });
    await findRow(msg("applications-posting-next-step"));
    expect(row(msg("applications-posting-due"))!.textContent).toBe(late);
    expect(row(msg("applications-posting-due")), "the one row that takes a colour").toHaveClass("jd-pipeline-late");
    expect(within(bar()).queryByText(late)).toBeNull();
    second.unmount();

    // A booked interview gets its own row beside the step: when it is, and
    // nothing else. The round is the application page's to say.
    const interview = { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Hiring manager", scheduled_at: tomorrowNoon(), all_day: false, format: "video" as const, link: null };
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        pursuit_id: 10, stage: "interviewing", stage_since: daysAgo(3),
        next_action: "Email the recruiter", next_action_due: daysAgo(-5), next_interview: interview,
      }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("interviewing") }));
    const booked = await findRow(msg("applications-posting-interview"));
    expect(booked.textContent, "when, as the application page says it, and only that").toBe(interviewWhen(interview, NOW));
    expect(within(column()).queryByText(/Hiring manager/), "the round stays on the application page").toBeNull();
    expect(row(msg("applications-posting-next-step"))).toHaveTextContent("Email the recruiter");
  });

  it("opens the application's history from its days: each stage and each interview held, the newest first, in runs of one day, each at its time", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(12) }),
      stages_reached: [{ stage: "saved", at: daysAgo(15) }, { stage: "applied", at: daysAgo(12) }],
      interviews: [
        { id: 3, position: 3, calendar_uid: "interview-3@roleband", label: "Hiring manager", scheduled_at: tomorrowNoon(), all_day: false, format: null, link: null, outcome: null, notes: null, prepared: [], created_at: daysAgo(1), updated_at: daysAgo(1) },
        { id: 2, position: 2, calendar_uid: "interview-2@roleband", label: "Team lunch", scheduled_at: daysAgo(6), all_day: false, format: null, link: null, outcome: "cancelled", notes: null, prepared: [], created_at: daysAgo(8), updated_at: daysAgo(6) },
        { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Recruiter screen", scheduled_at: daysAgo(5), all_day: false, format: "phone", link: null, outcome: "passed", notes: null, prepared: [], created_at: daysAgo(10), updated_at: daysAgo(5) },
        { id: 4, position: 4, calendar_uid: "interview-4@roleband", label: "Take-home", scheduled_at: daysAgo(3), all_day: true, format: null, link: null, outcome: null, notes: null, prepared: [], created_at: daysAgo(4), updated_at: daysAgo(3) },
      ],
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const days = await findRow(msg("applications-fact-days"));
    // The clock carries no word: its name says which history it opens.
    const clock = within(days).getByRole("button", { name: msg("applications-posting-history-title") });
    expect(clock).toHaveTextContent("");
    expect(clock).toHaveAttribute("title", msg("applications-posting-history-title"));
    await userEvent.click(clock);
    const history = await screen.findByRole("dialog", { name: msg("applications-posting-history-title") });
    // Each held record under its day, the newest first: an all-day one says so in place of a time.
    const run = (at: string, record: string) => ({ day: recordDay(at, NOW), records: [`${time(at)}${record}`] });
    expect(historyDays(history)).toEqual([
      { day: recordDay(daysAgo(3), NOW), records: [`${msg("applications-upnext-all-day")}Take-home interview`] },
      run(daysAgo(5), "Recruiter screen interview"),
      run(daysAgo(12), "Applied"),
      run(daysAgo(15), "Considering"),
    ]);
    // Each time is a machine-readable time, the record's own instant.
    expect(within(history).getByRole("list", { name: recordDay(daysAgo(5), NOW) }).querySelector("time")).toHaveAttribute("datetime", daysAgo(5));
    expect(within(history).queryByText(/Hiring manager|Team lunch/), "an interview still to come is the Interview row's, and a cancelled one never happened")
      .toBeNull();
    // How long it has stood in its stage is the row beside the clock, not a line of the history.
    expect(within(history).queryByText(msg("applications-fact-days-value", { days: 12 }), { exact: false })).toBeNull();
  });

  it("asks for the interview before a move into Interviewing, and moves nothing on Cancel", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(2) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Applied") }));
    const menu = await menuOf();
    await userEvent.click(within(menu).getByRole("button", { name: /Interviewing/ }));
    const form = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    expect(api.setPursuit, "no move without the interview's date").not.toHaveBeenCalled();
    await userEvent.click(within(form).getByRole("button", { name: msg("applications-interview-cancel") }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-interview-title") })).toBeNull());
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(within(bar()).getByRole("button", { name: stageNamed("Applied") })).toBeInTheDocument();
  });

  it("names a move into or out of an ending at once, before the server answers", async () => {
    // The write never lands, so only the move's own paint is on screen.
    vi.mocked(api.setPursuit).mockImplementation(() => new Promise(() => {}));
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "rejected", ended_at_stage: "applied", stage_since: daysAgo(4) }),
    });
    const ended = renderPosting(posting({ is_favorite: true, pursuit: pursuit("rejected") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Rejected at Applied") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Applied/ }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") }), "moving again, not \"Applied at Applied\"")
      .toBeInTheDocument();
    expect(row(msg("applications-posting-stage"))!.textContent).toBe(msg("taxonomy-stage-applied"));
    ended.unmount();

    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(4) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Applied") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Rejected/ }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Rejected at Applied") }), "the stage it ended from")
      .toBeInTheDocument();
  });

  it("keeps an unstarred role on the posting when its move back to Considering fails", async () => {
    // Off the star, a role is on the board only past Considering, so a stage
    // painted and never saved would drop it off the posting.
    vi.mocked(api.setPursuit).mockRejectedValue(new ApiError("down", 500));
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", starred: false, stage_since: daysAgo(4) }),
    });
    renderPosting(posting({ is_favorite: false, pursuit: pursuit("applied") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Applied") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Considering/ }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(101, { stage: "saved" }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") }), "the stage the server kept").toBeInTheDocument();
    expect(within(bar()).queryByRole("button", { name: msg("jobs-save") })).toBeNull();
    expect((await findRow(msg("applications-posting-stage"))).textContent).toBe(msg("taxonomy-stage-applied"));
  });

  it("moves to another stage from the menu, the pipeline's own way, and announces the save", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "saved", stage_since: daysAgo(4) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Considering") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Applied/ }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(101, { stage: "applied" }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") })).toBeInTheDocument();
    await waitFor(() => expect(row(msg("applications-posting-stage"))?.textContent, "the section follows the move").toBe(msg("taxonomy-stage-applied")));
    expect(screen.getByText("View posting")).toBeInTheDocument();
    expect(appState.savedChanged, "the board and an application page under the posting re-read")
      .toHaveBeenCalledWith({ jobId: 101, saved: true });
  });

  it("offers Remove in Considering, and Undo puts the role back", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: null, stage: "saved", stage_since: daysAgo(1) }),
    });
    renderPosting(posting({ is_favorite: true }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Considering") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledWith(101, false));
    expect(await within(bar()).findByRole("button", { name: msg("jobs-save"), pressed: false })).toBeInTheDocument();
    expect(within(column()).queryByText(msg("applications-posting-row")), "the section leaves with the role").toBeNull();

    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenLastCalledWith(101, true, { restore: true }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Considering") })).toBeInTheDocument();
  });

  it("hands focus to the bar's star when Remove takes the Stage row away with the role", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: null, stage: "saved", stage_since: daysAgo(1) }),
    });
    renderPosting(posting({ is_favorite: true }));
    await userEvent.click(within(await findRow(msg("applications-posting-stage"))).getByRole("button"));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));
    const star = await within(bar()).findByRole("button", { name: msg("jobs-save"), pressed: false });
    await waitFor(() => expect(star, "the keyboard carries on from the star, not from a row that left").toHaveFocus());
  });

  it("keeps focus on the star after Remove from the star's own menu", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: null, stage: "saved", stage_since: daysAgo(1) }),
    });
    renderPosting(posting({ is_favorite: true }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Considering") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));
    const star = await within(bar()).findByRole("button", { name: msg("jobs-save"), pressed: false });
    await waitFor(() => expect(star).toHaveFocus());
  });

  it("offers Remove past Considering too, beside Withdrawn, and Undo puts the role back at its stage", async () => {
    const card = applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(5) });
    detail = applicationDetailFixture({ application: card });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Applied") }));
    const menu = await menuOf();
    expect(within(menu).getByRole("button", { name: /Withdrawn/ })).toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("button", { name: msg("applications-menu-remove") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledWith(101, false));
    expect(await within(bar()).findByRole("button", { name: msg("jobs-save"), pressed: false })).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-remove-failed", { title: card.title }))).toBeNull();

    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenLastCalledWith(101, true, { restore: true }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") })).toBeInTheDocument();
  });

  it("puts back the star a role past Considering had when Remove fails, and none it did not", async () => {
    vi.mocked(api.setFavorite).mockRejectedValue(new Error("engine away"));
    const card = applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(5), starred: false });
    detail = applicationDetailFixture({ application: card });
    renderPosting(posting({ is_favorite: false, pursuit: pursuit("applied") }));
    await userEvent.click(await within(bar()).findByRole("button", { name: stageNamed("Applied") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));

    expect(await screen.findByText(msg("applications-remove-failed", { title: card.title }))).toBeInTheDocument();
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") }), "back at its stage").toBeInTheDocument();
    expect(screen.getByTestId("starred")).toHaveTextContent("not starred");
  });

  it("says how and when an ended application ended, with nothing waiting", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        pursuit_id: 10, stage: "rejected", ended_at_stage: "applied", stage_since: "2026-11-03T12:00:00Z",
        next_action: "Email the recruiter",
      }),
      stages_reached: [{ stage: "applied", at: "2026-10-20T09:00:00Z" }, { stage: "rejected", at: "2026-11-03T12:00:00Z" }],
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("rejected") }));
    const ended = msg("applications-card-ended", { ending: "Rejected", stage: "Applied" });
    expect(await within(bar()).findByRole("button", { name: stageNamed(ended) })).toBeInTheDocument();
    expect(await findRow(msg("applications-posting-stage"))).toHaveTextContent(ended);
    const when = await findRow(msg("applications-posting-ended"));
    expect(when).toHaveTextContent(/Nov 3/);
    expect(row(msg("applications-fact-days"))).toBeUndefined();
    expect(row(msg("applications-posting-next-step")), "an ended application has nothing waiting").toBeUndefined();

    await userEvent.click(within(when).getByRole("button", { name: msg("applications-posting-history-title") }));
    const history = await screen.findByRole("dialog", { name: msg("applications-posting-history-title") });
    // The ending leads, the newest record, each under its own day; no today line.
    expect(historyDays(history)).toEqual([
      { day: recordDay("2026-11-03T12:00:00Z", NOW), records: [`${time("2026-11-03T12:00:00Z")}Rejected`] },
      { day: recordDay("2026-10-20T09:00:00Z", NOW), records: [`${time("2026-10-20T09:00:00Z")}Applied`] },
    ]);
    expect(screen.getByText("View posting")).toBeInTheDocument();
  });

  it("moves the stage from its row: the value opens the bar's stage menu under it, and a choice moves the role", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "saved", stage_since: daysAgo(4) }),
      stages_reached: [{ stage: "saved", at: daysAgo(4) }],
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    const value = within(await findRow(msg("applications-posting-stage")))
      .getByRole("button", { name: msg("applications-posting-stage-pick", { stage: msg("taxonomy-stage-saved") }) });
    expect(value, "the row's words are the control's").toHaveTextContent(msg("taxonomy-stage-saved"));
    expect(value).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(value);
    const menu = await menuOf();
    expect(value, "open from the row").toHaveAttribute("aria-expanded", "true");
    expect(within(bar()).getByRole("button", { name: stageNamed("Considering") }), "not from the star").toHaveAttribute("aria-expanded", "false");
    expect(within(menu).getByRole("button", { name: msg("applications-menu-remove") }), "the star's menu, whole").toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: msg("taxonomy-stage-saved") }).textContent,
      "a stage reached says no date: its name and its key alone").toBe(`${msg("taxonomy-stage-saved")}1`);

    await userEvent.click(within(menu).getByRole("button", { name: msg("taxonomy-stage-researching") }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(101, { stage: "researching" }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Researching") }), "the bar follows the move").toBeInTheDocument();
    await waitFor(() => expect(row(msg("applications-posting-stage"))?.textContent).toBe(msg("taxonomy-stage-researching")));
    expect(screen.queryByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) }), "the menu shuts on the move").toBeNull();
  });

  it("asks for the interview before a move into Interviewing from the Stage row, as from the star", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(2) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await userEvent.click(within(await findRow(msg("applications-posting-stage"))).getByRole("button"));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("taxonomy-stage-interviewing") }));
    const form = await screen.findByRole("dialog", { name: msg("applications-interview-title") });
    expect(api.setPursuit, "no move without the interview's date").not.toHaveBeenCalled();
    await userEvent.click(within(form).getByRole("button", { name: msg("applications-interview-cancel") }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-interview-title") })).toBeNull());
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(row(msg("applications-posting-stage"))!.textContent).toBe(msg("taxonomy-stage-applied"));
  });

  it("moves an ended role on from its Stage row, which names how it ended", async () => {
    vi.mocked(api.setPursuit).mockImplementation(() => new Promise(() => {}));
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "rejected", ended_at_stage: "applied", stage_since: daysAgo(4) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("rejected") }));
    const ended = msg("applications-card-ended", { ending: "Rejected", stage: "Applied" });
    const value = within(await findRow(msg("applications-posting-stage")))
      .getByRole("button", { name: msg("applications-posting-stage-pick", { stage: ended }) });
    await userEvent.click(value);
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("taxonomy-stage-applied") }));
    expect(api.setPursuit).toHaveBeenCalledWith(101, { stage: "applied" });
    await waitFor(() => expect(row(msg("applications-posting-stage"))!.textContent).toBe(msg("taxonomy-stage-applied")));
  });

  it("keeps one stage menu open: M moves it from the Stage row to the star", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(2) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const value = within(await findRow(msg("applications-posting-stage"))).getByRole("button");
    await userEvent.click(value);
    await menuOf();
    await userEvent.keyboard("m");
    await waitFor(() => expect(within(bar()).getByRole("button", { name: stageNamed("Applied") })).toHaveAttribute("aria-expanded", "true"));
    expect(value).toHaveAttribute("aria-expanded", "false");
    expect(screen.getAllByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) })).toHaveLength(1);
  });

  it("sets the priority from its row, painting it before the server answers", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(2), priority: 3, priority_set: false }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    const priority = await findRow(msg("applications-fact-priority"));
    // Named with its row, as a card's mark is: "High" alone says nothing.
    await userEvent.click(within(priority).getByRole("button", {
      name: msg("applications-card-priority", { level: msg("applications-priority-none") }),
    }));
    const menu = await screen.findByRole("dialog", { name: msg("applications-priority-menu", { title: TITLE }) });
    vi.mocked(api.setPursuit).mockImplementationOnce(() => new Promise(() => {}));
    await userEvent.click(within(menu).getByRole("button", { name: new RegExp(msg("applications-priority-high")) }));
    expect(api.setPursuit).toHaveBeenCalledWith(101, { priority: 4 });
    expect(within(row(msg("applications-fact-priority"))!).getByRole("button"), "painted at once")
      .toHaveTextContent(msg("applications-priority-high"));
  });

  it("has no priority once the application has ended: nothing waits to be ranked", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "rejected", ended_at_stage: "applied", stage_since: daysAgo(2) }),
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("rejected") }));
    await findRow(msg("applications-posting-stage"));
    expect(row(msg("applications-fact-priority"))).toBeUndefined();
  });
});

describe("a role's two tabs", () => {
  const applied = () => applicationDetailFixture({
    application: applicationCardFixture({
      pursuit_id: 10, stage: "applied", stage_since: daysAgo(3),
      next_action: "Email the recruiter", next_action_due: tomorrowNoon(),
    }),
  });

  it("opens on the posting unless the address names the Workspace, and reads the feed only there", async () => {
    detail = applied();
    const first = renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await findRow(msg("applications-posting-next-step"));
    expect(screen.getByTestId("tab")).toHaveTextContent("posting");
    expect(main()).toHaveTextContent("The posting");
    expect(api.activity, "the feed is the Workspace's").not.toHaveBeenCalled();
    first.unmount();

    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    expect(screen.getByTestId("tab")).toHaveTextContent("workspace");
    expect(await within(main()).findByText(msg("applications-ws-next"))).toBeInTheDocument();
    await waitFor(() => expect(api.activity).toHaveBeenCalledWith(101, expect.anything()));
  });

  it("leaves the next step and its day to the Workspace while it is on screen, and keeps the rest", async () => {
    detail = applied();
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    await within(main()).findByText(msg("applications-ws-next"));
    expect(row(msg("applications-posting-stage"))).toBeDefined();
    expect(row(msg("applications-fact-priority"))).toBeDefined();
    expect(row(msg("applications-fact-days"))).toBeDefined();
    expect(row(msg("applications-posting-next-step")), "said once, in the main column").toBeUndefined();
    expect(row(msg("applications-posting-due"))).toBeUndefined();
    expect(within(main()).getByText("Email the recruiter")).toBeInTheDocument();
  });

  it("keeps a second ticked step gone while the role's read that followed the first is answered before it lands", async () => {
    const steps = [
      { id: 21, text: "Email the recruiter" },
      { id: 22, text: "Send the portfolio" },
      { id: 23, text: "Book the reference call" },
    ].map((one) => ({ ...one, kind: null, due: null, created_at: daysAgo(2), done_at: null }));
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(3), steps }),
    });
    // The server ticks a step when its write is answered, and a read is
    // answered with what the server holds at that moment.
    const tick = (stepId: number) => {
      const current = detail!;
      const step = current.application.steps.find((one) => one.id === stepId)!;
      detail = {
        ...current,
        application: { ...current.application, steps: current.application.steps.filter((one) => one.id !== stepId) },
        done_steps: [{ ...step, done_at: daysAgo(0) }, ...current.done_steps],
      };
    };
    const secondWrite = deferred<void>();
    vi.mocked(api.updateStep).mockImplementation(async (_jobId, stepId) => {
      if (stepId === 22) await secondWrite.promise;
      tick(stepId);
      return { step: steps.find((one) => one.id === stepId)! } as Awaited<ReturnType<typeof api.updateStep>>;
    });
    const read = deferred<void>();
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    const openRows = () => Array.from(
      document.querySelectorAll(".app-ws-step-list:not(.app-ws-done *) > li:not([data-ghost]) .app-ws-step-words"),
      (words) => words.textContent,
    );
    await waitFor(() => expect(openRows()).toEqual(["Email the recruiter", "Send the portfolio", "Book the reference call"]));
    const reads = vi.mocked(api.application).mock.calls.length;
    vi.mocked(api.application).mockImplementationOnce(async () => {
      await read.promise;
      return structuredClone(detail!);
    });

    const tickOf = (step: string) => within(main()).getByRole("button", { name: msg("applications-upnext-done-label", { step }) });
    await userEvent.click(tickOf("Email the recruiter"));
    // The first write landed and was announced: the role is read again, and
    // that read is still in the air when the second step is ticked.
    await waitFor(() => expect(api.application).toHaveBeenCalledTimes(reads + 1));
    await userEvent.click(tickOf("Send the portfolio"));
    expect(openRows()).toEqual(["Book the reference call"]);
    await waitFor(() => expect(api.updateStep).toHaveBeenCalledTimes(2));

    // Answered before the second write lands, the read still lists that step.
    await act(async () => read.resolve());
    expect(openRows(), "a read answered under a newer write never brings its step back").toEqual(["Book the reference call"]);

    await act(async () => secondWrite.resolve());
    await waitFor(() => expect(api.application).toHaveBeenCalledTimes(reads + 2));
    await waitFor(() => expect(within(main()).getByText(msg("applications-ws-next-done-fold", { count: 2 }))).toBeInTheDocument());
    expect(openRows()).toEqual(["Book the reference call"]);
  });

  it("opens the stage menu on M and the interview form on I, but not while typing", async () => {
    detail = applied();
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }));
    await findRow(msg("applications-posting-stage"));
    await userEvent.keyboard("m");
    expect(await menuOf()).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) })).toBeNull());
    await userEvent.keyboard("i");
    const form = await screen.findByRole("dialog", { name: msg("applications-interview-add-title") });
    await userEvent.type(within(form).getAllByRole("textbox")[0], "mi");
    expect(screen.queryByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) }), "a key typed into a field is the field's")
      .toBeNull();
  });

  it("answers no key for a role outside the pipeline", async () => {
    renderPosting(posting());
    await userEvent.keyboard("mi");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("starting the CV", () => {
  const at = (stage: PursuitStage) => applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage, stage_since: daysAgo(3) }),
  });
  const start = () => userEvent.click(screen.getByRole("button", { name: "Start the CV" }));
  const cv = () => screen.getByTestId("cv").textContent;
  const undo = () => screen.findByRole("button", { name: msg("applications-move-undo") });

  beforeEach(() => {
    vi.mocked(api.setPursuit).mockImplementation(async (_, update) => {
      detail = at(update.stage!);
      return { pursuit: pursuit(update.stage!), move_id: update.stage ? 7 : null };
    });
  });

  it("moves a role in Considering to Researching, and Undo moves it back", async () => {
    detail = at("saved");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    await waitFor(() => expect(cv()).toBe("none, starting moves the role"));
    await start();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledExactlyOnceWith(101, { stage: "researching" }));
    vi.mocked(api.undoMove).mockImplementation(async () => {
      detail = at("saved");
      return { pursuit: pursuit("saved"), is_favorite: true };
    });
    await userEvent.click(await undo());
    await waitFor(() => expect(cv()).toBe("none, starting moves the role"));
    expect(api.undoMove).toHaveBeenCalledExactlyOnceWith(101, 7);
    expect(api.setPursuit).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("starred"), "it was saved before").toHaveTextContent(/^starred/);
  });

  it("saves a role outside the pipeline with its move, and Undo takes it out again", async () => {
    detail = null;
    renderPosting(posting({ is_favorite: false, pursuit: null }));
    expect(cv()).toBe("none, starting moves the role");
    await start();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledExactlyOnceWith(101, { stage: "researching" }));
    await waitFor(() => expect(screen.getByTestId("starred")).toHaveTextContent("starred"));
    await waitFor(() => expect(cv()).toBe("none"));

    vi.mocked(api.undoMove).mockImplementation(async () => {
      detail = null;
      return { pursuit: null, is_favorite: false };
    });
    await userEvent.click(await undo());
    await waitFor(() => expect(screen.getByTestId("starred")).toHaveTextContent("not starred"));
    await waitFor(() => expect(cv()).toBe("none, starting moves the role"));
    expect(api.undoMove).toHaveBeenCalledExactlyOnceWith(101, 7);
    expect(appState.savedChanged, "every reader is told it is not saved").toHaveBeenLastCalledWith({ jobId: 101, saved: false });
  });

  it("keeps a role saved that the person worked on before they undid its start", async () => {
    detail = null;
    renderPosting(posting({ is_favorite: false, pursuit: null }));
    await start();
    await waitFor(() => expect(cv()).toBe("none"));
    vi.mocked(api.undoMove).mockImplementation(async () => {
      detail = at("saved");
      return { pursuit: pursuit("saved"), is_favorite: true };
    });
    await userEvent.click(await undo());
    await waitFor(() => expect(cv(), "in Considering").toBe("none, starting moves the role"));
    expect(screen.getByTestId("starred")).toHaveTextContent(/^starred/);
    expect(within(bar()).getByRole("button", { name: stageNamed("Considering") })).toBeInTheDocument();
    expect(appState.savedChanged).toHaveBeenLastCalledWith({ jobId: 101, saved: true });
  });

  it("keeps the Undo that takes the role out when the sentence is taken twice before the role is read again", async () => {
    detail = null;
    let settle = () => undefined as void;
    vi.mocked(api.application).mockImplementation(() => new Promise((_, refuse) => { settle = () => refuse(new ApiError("none", 404)); }));
    renderPosting(posting({ is_favorite: false, pursuit: null }));
    // The start's own read answers; the page's reads of the role stay out.
    const startReads = () => vi.mocked(api.application).mockRejectedValueOnce(new ApiError("none", 404));
    startReads();
    await start();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledTimes(1));
    await undo();
    await start();
    expect(api.setPursuit, "started once").toHaveBeenCalledTimes(1);

    vi.mocked(api.undoMove).mockResolvedValue({ pursuit: null, is_favorite: false });
    await userEvent.click(await undo());
    await waitFor(() => expect(api.undoMove).toHaveBeenCalledExactlyOnceWith(101, 7));
    // Taken back, the CV can be started again.
    settle();
    startReads();
    await start();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledTimes(2));
  });

  it("can be started again after a move that failed", async () => {
    detail = null;
    vi.mocked(api.setPursuit).mockRejectedValueOnce(new Error("offline"));
    renderPosting(posting({ is_favorite: false, pursuit: null }));
    await start();
    expect(await screen.findByText(msg("applications-move-failed", { title: TITLE }))).toBeInTheDocument();
    await start();
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledTimes(2));
  });

  it("leaves a role that another window moved on where it is, and shows its stage", async () => {
    detail = at("saved");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    await waitFor(() => expect(api.application).toHaveBeenCalled());
    expect(cv()).toBe("none, starting moves the role");
    detail = at("applied");
    await start();
    await waitFor(() => expect(cv()).toBe("none"));
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: msg("applications-move-undo") })).toBeNull();
  });

  it("leaves a role the person moves on while it is being read where they put it", async () => {
    detail = at("saved");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    await waitFor(() => expect(cv()).toBe("none, starting moves the role"));
    const read = deferred<void>();
    const before = structuredClone(detail);
    vi.mocked(api.application).mockImplementationOnce(async () => {
      await read.promise;
      return before;
    });
    await start();
    await userEvent.keyboard("m");
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Applied/ }));
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledExactlyOnceWith(101, { stage: "applied" }));
    await act(async () => read.resolve());
    await waitFor(() => expect(cv()).toBe("none"));
    expect(api.setPursuit, "the older read moves nothing").toHaveBeenCalledTimes(1);
  });

  it("does not bring back a role the person takes out while it is being read", async () => {
    detail = at("saved");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }));
    await waitFor(() => expect(cv()).toBe("none, starting moves the role"));
    const read = deferred<void>();
    const before = structuredClone(detail);
    vi.mocked(api.application).mockImplementationOnce(async () => {
      await read.promise;
      return before;
    });
    vi.mocked(api.setFavorite).mockImplementation(async (_, on) => ({ job_id: 101, is_favorite: on }));
    await start();
    await userEvent.keyboard("m");
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledExactlyOnceWith(101, false));
    await act(async () => read.resolve());
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(screen.getByTestId("starred")).toHaveTextContent("not starred");
  });

  it.each(["researching", "networking"] as const)("leaves a role in %s where it is", async (stage) => {
    detail = at(stage);
    renderPosting(posting({ is_favorite: true, pursuit: pursuit(stage) }));
    await waitFor(() => expect(cv()).toBe("none"));
    await start();
    expect(api.setPursuit).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: msg("applications-move-undo") })).toBeNull();
  });
});

describe("the CV the posting speaks of", () => {
  const doc = (id: number) => ({ id, kind: "cv" as const, filename: `cv ${id}.pdf`, media_type: "application/pdf", size_bytes: 5, attached_at: daysAgo(0) });
  const withDocuments = (documents: NonNullable<typeof detail>["documents"]) => {
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) }),
    }), documents };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }));
  };
  const cv = () => screen.getByTestId("cv").textContent;

  it("is the draft that waits, before the one already chosen", async () => {
    withDocuments({ drafts: [doc(5)], for_review: [doc(6)], submissions: [] });
    await waitFor(() => expect(cv()).toBe("review"));
    await userEvent.click(screen.getByRole("button", { name: "Open the CV" }));
    expect(await screen.findByRole("dialog", { name: "cv 6.pdf" })).toBeInTheDocument();
  });

  it("is ready once one is chosen, and none when the role only has copies that went", async () => {
    withDocuments({ drafts: [doc(5)], for_review: [], submissions: [] });
    await waitFor(() => expect(cv()).toBe("ready"));
    cleanup();
    withDocuments({ drafts: [], for_review: [], submissions: [{ id: 9, sent_at: daysAgo(1), posting: "kept", documents: [doc(5)] }] });
    await waitFor(() => expect(api.application).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(cv()).toBe("none"));
  });

  it("is not known while the role cannot be read: a press reads it again, and offers a new CV only where there is none", async () => {
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }));
    await waitFor(() => expect(api.application).toHaveBeenCalled());
    expect(cv()).toBe("unread");
    const press = () => userEvent.click(screen.getByRole("button", { name: "Press the CV step" }));
    await press();
    expect(await screen.findByText(msg("applications-cv-read-failed"))).toBeInTheDocument();
    expect(screen.getByTestId("offered")).toHaveTextContent("nothing is offered");

    const read = (documents: NonNullable<typeof detail>["documents"]) => ({ ...applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) }),
    }), documents });
    vi.mocked(api.application).mockResolvedValue(read({ drafts: [], for_review: [doc(6)], submissions: [] }));
    await press();
    expect(await screen.findByRole("dialog", { name: "cv 6.pdf" })).toBeInTheDocument();
    expect(cv()).toBe("review");
    expect(screen.getByTestId("offered")).toHaveTextContent("nothing is offered");
    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Tab: workspace" }));
    expect(await within(screen.getByRole("main", { name: "Main column" })).findByText(msg("applications-ws-next"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-ws-load-failed")), "the read that came clears the one that failed").toBeNull();

    cleanup();
    vi.mocked(api.application).mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(read({ drafts: [], for_review: [], submissions: [] }));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }));
    await waitFor(() => expect(cv()).toBe("unread"));
    await press();
    await waitFor(() => expect(screen.getByTestId("offered")).toHaveTextContent("a new CV is offered"));
  });

  it("does not put a role back where a slower read of its CV saw it, once the person has moved it", async () => {
    const at = (stage: PursuitStage) => applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage, stage_since: daysAgo(3) }),
    });
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    vi.mocked(api.setPursuit).mockImplementation(async (_, { stage }) => {
      vi.mocked(api.application).mockResolvedValue(at(stage!));
      return { pursuit: pursuit(stage!), move_id: 7 };
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }));
    await waitFor(() => expect(cv()).toBe("unread"));
    const slow = deferred<ApplicationDetail>();
    vi.mocked(api.application).mockImplementationOnce(() => slow.promise);
    await userEvent.click(screen.getByRole("button", { name: "Press the CV step" }));
    await userEvent.keyboard("m");
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Applied/ }));
    await waitFor(() => expect(screen.getByText("View posting")).toBeInTheDocument());
    await act(async () => slow.resolve(at("researching")));
    expect(screen.getByText("View posting"), "still applied to").toBeInTheDocument();
  });

  it("is the draft that landed while the person was with their assistant, once they come back", async () => {
    withDocuments({ drafts: [], for_review: [], submissions: [] });
    await waitFor(() => expect(cv()).toBe("none"));
    const see = (state: DocumentVisibilityState) => {
      Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
      act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    };
    try {
      see("hidden");
      detail = { ...detail!, documents: { drafts: [], for_review: [doc(6)], submissions: [] } };
      see("visible");
      await waitFor(() => expect(cv()).toBe("review"));
    } finally {
      Reflect.deleteProperty(document, "visibilityState");
    }
  });

  it("opens over the posting, with the posting still under it, and its choice is the role's", async () => {
    withDocuments({ drafts: [], for_review: [doc(6)], submissions: [] });
    vi.mocked(api.chooseDraft).mockImplementation(async () => {
      const documents = { drafts: [doc(6)], for_review: [], submissions: [] };
      if (detail) detail = { ...detail, documents };
      return { documents, step: null };
    });
    await waitFor(() => expect(cv()).toBe("review"));
    await userEvent.click(screen.getByRole("button", { name: "Open the CV" }));
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-use") }));
    expect(api.chooseDraft).toHaveBeenCalledExactlyOnceWith(101, 6, { replaces: null });
    await waitFor(() => expect(cv()).toBe("ready"));
    expect(reader.getByText(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(screen.getByTestId("tab")).toHaveTextContent("posting");
  });

  it("leaves the first read to finish as the person comes back: a second in its place could fail with nothing said", async () => {
    let fail!: (error: unknown) => void;
    vi.mocked(api.application).mockImplementationOnce(() => new Promise((_, reject) => {
      fail = reject;
    })).mockRejectedValue(new Error("offline"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await comeBack();
    expect(api.application).toHaveBeenCalledOnce();
    await act(async () => fail(new Error("offline")));
    expect(await screen.findByText(msg("applications-ws-load-failed"))).toBeInTheDocument();
  });

  it("reads the posting again when the role has left the pipeline elsewhere, so no empty Workspace stays", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) }),
    });
    serverPosting = posting({ is_favorite: false, pursuit: null });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await waitFor(() => expect(within(column()).getAllByRole("term").length).toBeGreaterThan(0));
    detail = null;
    await comeBack();
    await waitFor(() => expect(screen.getByTestId("tab")).toHaveTextContent("no tabs"));
    expect(screen.getByTestId("starred")).toHaveTextContent("not starred");
  });

  it("keeps a role this page took out and put back in the pipeline, however late that write lands", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) }),
    });
    const kept = detail;
    const here = posting({ is_favorite: true, pursuit: pursuit("researching") });
    renderPosting(here, "workspace");
    await waitFor(() => expect(within(column()).getAllByRole("term").length).toBeGreaterThan(0));
    await userEvent.keyboard("m");
    await userEvent.click(within(await menuOf()).getByRole("button", { name: msg("applications-menu-remove") }));
    const undo = await screen.findByRole("button", { name: msg("applications-move-undo") });
    expect(screen.getByTestId("starred")).toHaveTextContent("not starred");

    // Every read until the write lands answers a role outside the pipeline.
    serverPosting = { ...here, is_favorite: false, pursuit: pursuit("saved") };
    const landed = deferred<void>();
    vi.mocked(api.setFavorite).mockImplementationOnce(async () => {
      await landed.promise;
      detail = kept;
      serverPosting = here;
      return { job_id: 101, is_favorite: true };
    });
    await userEvent.click(undo);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    await act(async () => landed.resolve());
    await waitFor(() => expect(row(msg("applications-posting-stage"))).toHaveTextContent(msg("taxonomy-stage-researching")));
    expect(screen.getByTestId("starred")).toHaveTextContent(/^starred$/);
    expect(screen.getByTestId("tab")).not.toHaveTextContent("no tabs");
  });

  it("says a choice that was refused after its reader closed", async () => {
    withDocuments({ drafts: [], for_review: [doc(6)], submissions: [] });
    let refuse!: (error: unknown) => void;
    vi.mocked(api.chooseDraft).mockImplementation(() => new Promise((_, reject) => {
      refuse = reject;
    }));
    await waitFor(() => expect(cv()).toBe("review"));
    await userEvent.click(screen.getByRole("button", { name: "Open the CV" }));
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-use") }));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "cv 6.pdf" })).toBeNull());
    await act(async () => refuse(new ApiError("another CV is held", 409, "document-held")));
    expect(await screen.findByText(msg("applications-cv-use-failed"))).toBeInTheDocument();
    expect(cv()).toBe("review");
  });
});

describe("the CV tab of a role", () => {
  const doc = (id: number) => ({ id, kind: "cv" as const, filename: `cv ${id}.pdf`, media_type: "text/plain", size_bytes: 5, attached_at: daysAgo(0) });
  const open = (documents: NonNullable<typeof detail>["documents"], asked: RoleTab | null = "cv") => {
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) }),
    }), documents };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), asked);
  };
  const tab = () => screen.getByTestId("tab");

  it("shows the CV in the side column in place of the Pipeline section", async () => {
    open({ drafts: [], for_review: [doc(6)], submissions: [] });
    expect(await within(column()).findByRole("button", { name: msg("applications-cv-use") })).toBeInTheDocument();
    expect(tab()).toHaveTextContent("cv");
    expect(row(msg("applications-posting-row"))).toBeUndefined();
  });

  it("is on the bar while the role is read and when it could not be, so there is a way off it", async () => {
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "cv");
    expect(tab()).toHaveTextContent("cv");
    expect(screen.getByTestId("cv-tab")).toHaveTextContent("shown");
    expect(await within(main()).findByText(msg("applications-ws-load-failed"))).toBeInTheDocument();
    expect(screen.getByTestId("cv-tab")).toHaveTextContent("shown");
  });

  it("is the Workspace where an address asks for a CV the role does not have", async () => {
    open({ drafts: [], for_review: [], submissions: [] });
    await waitFor(() => expect(tab()).toHaveTextContent("workspace"));
    expect(screen.getByTestId("cv-tab")).toHaveTextContent("none");
  });

  it("opens the reader where another window chose a CV since the role was read", async () => {
    vi.mocked(api.chooseDraft).mockRejectedValue(new ApiError("held", 409, "document-held"));
    open({ drafts: [], for_review: [doc(6)], submissions: [] });
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-use") }));
    expect(await screen.findByRole("dialog", { name: "cv 6.pdf" })).toBeInTheDocument();
  });

  it("chooses the draft in place, and stays once it is chosen", async () => {
    vi.mocked(api.chooseDraft).mockImplementation(async () => {
      const documents = { drafts: [doc(6)], for_review: [], submissions: [] };
      if (detail) detail = { ...detail, documents };
      return { documents, step: null };
    });
    open({ drafts: [], for_review: [doc(6)], submissions: [] });
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-use") }));
    expect(api.chooseDraft).toHaveBeenCalledExactlyOnceWith(101, 6, { replaces: null });
    expect(await within(column()).findByRole("button", { name: msg("applications-cv-mark-sent-undo") })).toBeInTheDocument();
    expect(tab()).toHaveTextContent("cv");
  });

  it("reads the copy that went, once there is no CV to send", async () => {
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "applied", stage_since: daysAgo(1) }),
      documents: { drafts: [], for_review: [], submissions: [{ id: 9, sent_at: daysAgo(1), posting: "kept", documents: [doc(5)] }] },
    }) };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "cv");
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-read") }));
    const reader = within(await screen.findByRole("dialog", { name: "cv 5.pdf" }));
    expect(reader.queryByRole("button", { name: msg("applications-cv-use") })).toBeNull();
  });

  it("opens the reader, which asks, where the choice would delete a CV the person chose", async () => {
    open({ drafts: [doc(5)], for_review: [doc(6)], submissions: [] });
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-use") }));
    expect(await screen.findByRole("dialog", { name: "cv 6.pdf" })).toBeInTheDocument();
    expect(api.chooseDraft).not.toHaveBeenCalled();
  });

  const opened = (documents: ApplicationDetail["documents"], tab: RoleTab, cv_notes: ApplicationDetail["cv_notes"] = null) => {
    const application = applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "researching", stage_since: daysAgo(3) });
    detail = { ...applicationDetailFixture({ application }), documents, cv_notes };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), tab);
  };

  it.each(["text/plain", "application/pdf"])("keeps the keyboard on the CV after one is chosen in the reader, whose opener is gone: %s", async (media_type) => {
    const doc = (id: number) => ({ id, kind: "cv" as const, filename: `cv ${id}.pdf`, media_type, size_bytes: 5, attached_at: daysAgo(0) });
    vi.mocked(api.documentFile).mockResolvedValue(new Blob(["x"], { type: media_type }));
    vi.mocked(api.chooseDraft).mockImplementation(async () => {
      const documents = { drafts: [doc(6)], for_review: [], submissions: [] };
      if (detail) detail = { ...detail, documents };
      return { documents, step: null };
    });
    opened({ drafts: [doc(5)], for_review: [doc(6)], submissions: [] }, "cv");
    (await within(column()).findByRole("button", { name: msg("applications-cv-use") })).focus();
    await userEvent.keyboard("{Enter}");
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    reader.getByRole("button", { name: msg("applications-cv-use") }).focus();
    await userEvent.keyboard("{Enter}");
    // Asked again: the CV they chose before is deleted.
    reader.getAllByRole("button", { name: msg("applications-cv-use") }).slice(-1)[0].focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(api.chooseDraft).toHaveBeenCalledWith(101, 6, { replaces: 5 }));
    await waitFor(() => expect(within(column()).queryByRole("button", { name: msg("applications-cv-use") })).toBeNull());
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(column()).toContainElement(document.activeElement as HTMLElement));
  });

  it("keeps the point the person is on when the notes are saved again in another order", async () => {
    const point = (asks: string) => ({ asks, standing: "strong" as const, lines: [], note: "" });
    const notes = {
      revision: 1, saved_at: daysAgo(0), document_id: 6, of_earlier_draft: false, quotes: "checked" as const, open: [],
      points: [point("Ledgers"), point("Hiring")], score: 60, usual_score: 45,
    };
    opened({ drafts: [], for_review: [doc(6)], submissions: [] }, "cv", notes);
    await userEvent.click(await within(main()).findByRole("button", { name: "Ledgers" }));
    detail = { ...detail!, cv_notes: { ...notes, revision: 2, points: [point("Hiring"), point("Ledgers")] } };
    await comeBack();
    await waitFor(() => expect(within(main()).getAllByRole("button", { name: /Ledgers|Hiring/ })[0]).toHaveTextContent("Hiring"));
    expect(within(main()).getByRole("button", { pressed: true })).toHaveTextContent("Ledgers");
  });

  it("reads the Activity again every 15 seconds, as it does the role, for what the assistant did meanwhile", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      opened({ drafts: [], for_review: [], submissions: [] }, "workspace");
      await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("none"));
      await waitFor(() => expect(api.activity).toHaveBeenCalled());
      const before = vi.mocked(api.activity).mock.calls.length;
      detail = { ...detail!, documents: { drafts: [], for_review: [doc(6)], submissions: [] } };
      await act(async () => { await vi.advanceTimersByTimeAsync(15_000); });
      await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
      expect(vi.mocked(api.activity).mock.calls.length).toBe(before + 1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("leaves what a failed Activity says, and its Try again, alone while the role is read again", async () => {
    vi.mocked(api.activity).mockRejectedValue(new ApiError("the engine is busy", 503));
    opened({ drafts: [], for_review: [], submissions: [] }, "posting");
    await userEvent.click(screen.getByRole("button", { name: "Tab: workspace" }));
    const failed = within(await within(main()).findByRole("alert"));
    failed.getByRole("button").focus();
    const before = vi.mocked(api.activity).mock.calls.length;
    detail = { ...detail!, documents: { drafts: [], for_review: [doc(6)], submissions: [] } };
    await comeBack();
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    expect(failed.getByRole("button")).toHaveFocus();
    expect(vi.mocked(api.activity).mock.calls.length).toBe(before);
  });

  it("says why when the tick on Review your CV cannot be undone", async () => {
    const step = stepFixture({ id: 31, kind: "review_cv", text: "Review your CV" });
    const application = applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3), steps: [step], next_action: step.text });
    detail = { ...applicationDetailFixture({ application }), documents: { drafts: [], for_review: [doc(6)], submissions: [] } };
    vi.mocked(api.chooseDraft).mockResolvedValue({ documents: { drafts: [doc(6)], for_review: [], submissions: [] }, step: { ...step, done_at: daysAgo(0) } });
    vi.mocked(api.unchooseDraft).mockRejectedValue(new ApiError("another cv waits", 409, "draft-held"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    const tick = msg("applications-upnext-done-label", { step: msg("applications-step-review-cv") });
    await userEvent.click(await within(main()).findByRole("button", { name: tick }));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-draft-held"));
  });

  it("gives the keyboard back to what opened the reader after the file in it was replaced", async () => {
    vi.mocked(api.documentFile).mockResolvedValue(new Blob(["x"], { type: "text/plain" }));
    vi.mocked(api.keepDocument).mockImplementation(async () => {
      const documents = { drafts: [doc(9)], for_review: [], submissions: [] };
      if (detail) detail = { ...detail, documents };
      return { documents } as Awaited<ReturnType<typeof api.keepDocument>>;
    });
    opened({ drafts: [doc(5)], for_review: [], submissions: [] }, "posting");
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("ready"));
    const opener = screen.getByRole("button", { name: "Open the CV" });
    await userEvent.click(opener);
    await screen.findByRole("dialog", { name: "cv 5.pdf" });
    await userEvent.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, new File(["y"], "cv 9.txt", { type: "text/plain" }));
    await screen.findByRole("dialog", { name: "cv 9.pdf" });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(opener).toHaveFocus());
  });
});

describe("the CV step beside the role's CVs, when the role is not read again", () => {
  const doc = (id: number) => ({ id, kind: "cv" as const, filename: `cv ${id}.pdf`, media_type: "application/pdf", size_bytes: 5, attached_at: daysAgo(0) });
  const step = stepFixture({ id: 31, kind: "review_cv", text: "Review your CV" });
  const finished = { ...step, done_at: daysAgo(0) };
  const REVIEW = msg("applications-step-review-cv");
  const steps = () => within(screen.getByRole("main", { name: "Main column" }));
  const held = (documents: Partial<ApplicationDetail["documents"]>) => ({ drafts: [], for_review: [], submissions: [], ...documents });
  const open = async (documents = held({ for_review: [doc(6)] })) => {
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3), steps: [step], next_action: step.text }),
    }), documents };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    const review = await steps().findByRole("button", { name: REVIEW });
    // Every read from here on fails: the page has only what the write told it.
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    return review;
  };

  it("opens the review step again as a choice is taken back", async () => {
    vi.mocked(api.chooseDraft).mockResolvedValue({ documents: { drafts: [doc(6)], for_review: [], submissions: [] }, step: finished });
    vi.mocked(api.unchooseDraft).mockResolvedValue({ documents: { drafts: [], for_review: [doc(6)], submissions: [] } });
    await userEvent.click(await open());
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-use") }));
    await waitFor(() => expect(screen.queryByText(REVIEW)).toBeNull());
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-mark-sent-undo") }));
    expect(await screen.findByText(REVIEW)).toBeInTheDocument();
    expect(screen.getByTestId("cv")).toHaveTextContent("review");
  });

  it("leaves a review step done for an earlier CV as it is when a later choice is taken back", async () => {
    vi.mocked(api.chooseDraft).mockResolvedValue({ documents: { drafts: [doc(6)], for_review: [], submissions: [] }, step: null });
    vi.mocked(api.unchooseDraft).mockResolvedValue({ documents: { drafts: [], for_review: [doc(6)], submissions: [] } });
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3), steps: [] }),
    }), documents: { drafts: [], for_review: [doc(6)], submissions: [] }, done_steps: [{ ...step, done_at: daysAgo(2) }] };
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    await userEvent.click(screen.getByRole("button", { name: "Open the CV" }));
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-use") }));
    await userEvent.click(await reader.findByRole("button", { name: msg("applications-cv-mark-sent-undo") }));
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    expect(steps().queryByRole("button", { name: REVIEW }), "no open step to review").toBeNull();
  });

  it("is the step to make a CV once the draft is discarded", async () => {
    vi.mocked(api.discardDraft).mockResolvedValue({ documents: { drafts: [], for_review: [], submissions: [] } });
    await userEvent.click(await open());
    const reader = within(await screen.findByRole("dialog", { name: "cv 6.pdf" }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-discard-label") }));
    await userEvent.click(reader.getByRole("button", { name: msg("applications-cv-discard") }));
    expect(await steps().findByText(msg("applications-step-tailor-cv"))).toBeInTheDocument();
    expect(steps().queryByText(REVIEW)).toBeNull();
  });

  const tick = () => userEvent.click(steps().getByRole("button", { name: msg("applications-upnext-done-label", { step: REVIEW }) }));

  it("chooses the CV on the page, by its id, as the person ticks the step", async () => {
    vi.mocked(api.chooseDraft).mockResolvedValue({ documents: { drafts: [doc(6)], for_review: [], submissions: [] }, step: finished });
    vi.mocked(api.unchooseDraft).mockResolvedValue({ documents: { drafts: [], for_review: [doc(6)], submissions: [] } });
    await open();
    await tick();
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("ready"));
    expect(steps().queryByRole("button", { name: REVIEW })).toBeNull();
    expect(api.chooseDraft).toHaveBeenCalledExactlyOnceWith(101, 6, { replaces: null });
    expect(api.updateStep, "a tick alone would choose whichever draft waits").not.toHaveBeenCalled();
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.unchooseDraft).toHaveBeenCalledExactlyOnceWith(101, 6));
    expect(await steps().findByRole("button", { name: REVIEW })).toBeInTheDocument();
    expect(screen.getByTestId("cv")).toHaveTextContent("review");
  });

  it("shows the CV waiting again as its finished review step is opened again", async () => {
    detail = { ...applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "researching", stage_since: daysAgo(3), steps: [] }),
    }), documents: { drafts: [doc(6)], for_review: [], submissions: [] }, done_steps: [{ ...step, done_at: daysAgo(0) }] };
    vi.mocked(api.updateStep).mockResolvedValue({
      step: { ...step, done_at: null }, documents: { drafts: [], for_review: [doc(6)], submissions: [] },
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("ready"));
    vi.mocked(api.application).mockRejectedValue(new Error("offline"));
    await userEvent.click(steps().getByRole("button", { name: new RegExp(msg("applications-ws-next-done-fold", { count: 1 })) }));
    await userEvent.click(await steps().findByRole("button", { name: msg("applications-upnext-done-label", { step: REVIEW }), pressed: true }));
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    expect(steps().getByRole("button", { name: REVIEW })).toBeInTheDocument();
  });

  it("opens the step again with Undo where its tick chose nothing, beside a CV already chosen", async () => {
    const both = held({ drafts: [doc(5)], for_review: [doc(6)] });
    vi.mocked(api.updateStep).mockResolvedValueOnce({ step: finished, documents: both })
      .mockResolvedValueOnce({ step: { ...step, done_at: null }, documents: both });
    await open(both);
    await tick();
    await waitFor(() => expect(steps().queryByRole("button", { name: REVIEW })).toBeNull());
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));
    expect(await steps().findByRole("button", { name: REVIEW })).toBeInTheDocument();
    expect(api.chooseDraft).not.toHaveBeenCalled();
  });

  it("leaves the step open when the CV was chosen before, and the step is about one that came since", async () => {
    const now = { drafts: [doc(6)], for_review: [doc(7)], submissions: [] };
    vi.mocked(api.chooseDraft).mockResolvedValue({ documents: now, step: null });
    await open();
    await tick();
    await waitFor(() => expect(api.chooseDraft).toHaveBeenCalledExactlyOnceWith(101, 6, { replaces: null }));
    await screen.findByRole("button", { name: msg("applications-move-undo") });
    await userEvent.click(steps().getByRole("button", { name: REVIEW }));
    expect(await screen.findByRole("dialog", { name: "cv 7.pdf" })).toBeInTheDocument();
  });

  it("chooses nothing when another draft took the place of the one on the page", async () => {
    vi.mocked(api.chooseDraft).mockRejectedValue(new ApiError("document not found", 404, "document-not-found"));
    await open();
    detail = { ...detail!, documents: { drafts: [], for_review: [doc(7)], submissions: [] } };
    vi.mocked(api.application).mockImplementation(async () => detail!);
    await tick();
    expect(await screen.findByText(msg("applications-cv-changed", { title: TITLE })), "a second try would choose the new one unread").toBeInTheDocument();
    expect(screen.queryByText(msg("applications-change-failed", { title: TITLE }))).toBeNull();
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    expect(steps().getByRole("button", { name: REVIEW })).toBeInTheDocument();
    expect(api.updateStep).not.toHaveBeenCalled();
  });
});

describe("the role's CV and cover letter", () => {
  const at = (stage: PursuitStage) => applicationDetailFixture({
    application: applicationCardFixture({ pursuit_id: 10, stage, stage_since: daysAgo(3) }),
  });
  const kept = { id: 5, kind: "cv" as const, filename: "cv.pdf", media_type: "application/pdf", size_bytes: 5, attached_at: daysAgo(0) };
  const drafted = { drafts: [kept], for_review: [], submissions: [] };
  const sent = { drafts: [], for_review: [], submissions: [{ id: 9, sent_at: daysAgo(0), posting: "kept" as const, documents: [kept] }] };
  const none = { drafts: [], for_review: [], submissions: [] };
  const emptyPage = () => within(column()).queryByRole("button", { name: msg("applications-cv-empty") });
  const choose = async (file: File) => userEvent.upload(column().querySelector<HTMLInputElement>('input[type="file"]')!, file);
  // A sent copy's page says so on its mark, and the row under the pages says when it went.
  const sentLine = () => within(column()).queryByTitle(msg("applications-documents-sent"))
    && within(column()).queryByText(recordDay(sent.submissions[0].sent_at, NOW));

  beforeEach(() => {
    vi.mocked(api.keepDocument).mockImplementation(async () => {
      if (detail) detail = { ...detail, documents: drafted };
      return { documents: drafted };
    });
  });

  it("offers the empty pages in the Workspace's side column while the role is in Researching, and keeps the file chosen", async () => {
    detail = at("researching");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await waitFor(() => expect(emptyPage()).not.toBeNull());
    expect(within(column()).getByRole("button", { name: msg("applications-letter-empty") })).toBeInTheDocument();
    await choose(new File(["my CV"], "cv.pdf", { type: "application/pdf" }));
    // The API takes JSON: the bytes go as base64, under the file's own name.
    await waitFor(() => expect(api.keepDocument).toHaveBeenCalledWith(101, {
      kind: "cv", filename: "cv.pdf", content_base64: btoa("my CV"), replaces: null,
    }));
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(emptyPage()).toBeNull();
  });

  it("keeps the documents to the Workspace: the posting's own tab shows no page", async () => {
    detail = at("researching");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }));
    await findRow(msg("applications-posting-stage"));
    expect(emptyPage()).toBeNull();
    expect(within(column()).queryByText(msg("applications-documents-title"))).toBeNull();
  });

  /** The engine's side of a move that applies: it sends the drafts with
   *  submission 9, which taking back makes drafts again. */
  const sendsOnApplying = () => {
    vi.mocked(api.setPursuit).mockImplementation(async (_jobId, update) => {
      const applies = update.stage === "applied" && detail!.documents.drafts.length > 0;
      detail = {
        ...detail!, documents: applies ? sent : detail!.documents,
        application: { ...detail!.application, ...update } as ApplicationDetail["application"],
      };
      return { pursuit: { ...pursuit("saved"), ...update }, move_id: 7 } as Awaited<ReturnType<typeof api.setPursuit>>;
    });
  };
  /** The engine's side of its Undo: the role and its documents as they were. */
  const undone = async () => {
    detail = { ...at("researching"), documents: drafted };
    return { pursuit: pursuit("researching"), is_favorite: true };
  };
  const applyFromBar = async () => {
    detail = { ...at("researching"), documents: drafted };
    sendsOnApplying();
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await within(column()).findByTitle(msg("applications-cv-ready"));
    await userEvent.click(within(bar()).getByRole("button", { name: stageNamed("Researching") }));
    await userEvent.click(within(await menuOf()).getByRole("button", { name: /Applied/ }));
    await waitFor(() => expect(sentLine()).toBeInTheDocument());
  };
  const pressUndo = async () => userEvent.click(await screen.findByRole("button", { name: msg("applications-move-undo") }));

  it("Undo of the move that sent the CV makes it ready to send again, in one write", async () => {
    await applyFromBar();
    vi.mocked(api.undoMove).mockImplementation(undone);
    await pressUndo();

    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(within(column()).queryByTitle(msg("applications-documents-sent"))).toBeNull();
    expect(within(bar()).getByRole("button", { name: stageNamed("Researching") })).toBeInTheDocument();
    expect(api.undoMove).toHaveBeenCalledExactlyOnceWith(101, 7);
    for (const other of [api.takeBack, api.updateStep, api.sendDrafts]) expect(other).not.toHaveBeenCalled();
    expect(api.setPursuit).toHaveBeenCalledTimes(1);
  });

  it("says why an Undo was refused, shows the role as it stands, and undoes it once the way is clear", async () => {
    await applyFromBar();
    // Another window kept a newer CV: the sent one has no room to come back.
    vi.mocked(api.undoMove).mockRejectedValueOnce(new ApiError("held", 409, "draft-held"));
    await pressUndo();

    const said = await screen.findByRole("alert");
    expect(said).toHaveTextContent(msg("error-draft-held"));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Applied") }), "the role is still applied to").toBeInTheDocument();
    expect(sentLine()).toBeInTheDocument();

    vi.mocked(api.undoMove).mockImplementation(undone);
    await userEvent.click(within(said).getByRole("button", { name: msg("applications-move-undo") }));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Researching") })).toBeInTheDocument();
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
  });

  it("shows the role as it was when the Undo landed and only its answer was lost", async () => {
    await applyFromBar();
    vi.mocked(api.undoMove).mockImplementationOnce(async () => {
      await undone();
      throw new ApiError("lost", 0, "offline");
    });
    await pressUndo();
    expect(await screen.findByRole("alert")).toHaveTextContent(msg("error-offline"));
    expect(await within(bar()).findByRole("button", { name: stageNamed("Researching") })).toBeInTheDocument();
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
  });

  it("still offers the empty pages once the role has been applied to", async () => {
    detail = at("applied");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    await waitFor(() => expect(emptyPage()).not.toBeNull());
  });

  it("offers no empty page while the role is only saved", async () => {
    detail = at("saved");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("saved") }), "workspace");
    await within(main()).findByText(msg("applications-ws-next"));
    expect(emptyPage()).toBeNull();
  });

  it("sends a CV kept after applying only when the person says so in the reader, and Undo takes it back", async () => {
    detail = { ...at("applied"), documents: drafted };
    vi.mocked(api.documentFile).mockReturnValue(new Promise(() => undefined));
    vi.mocked(api.sendDrafts).mockImplementation(async () => {
      if (detail) detail = { ...detail, documents: sent };
      return { documents: sent };
    });
    vi.mocked(api.takeBack).mockImplementation(async () => {
      if (detail) detail = { ...detail, documents: drafted };
      return { documents: drafted };
    });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();

    await userEvent.click(within(column()).getByRole("button", { name: msg("applications-cv-open") }));
    const reader = await screen.findByRole("dialog", { name: kept.filename });
    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }));
    expect(api.sendDrafts).toHaveBeenCalledWith(101);
    await waitFor(() => expect(sentLine()).not.toBeNull());
    expect(within(column()).queryByTitle(msg("applications-cv-ready"))).toBeNull();

    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-cv-mark-sent-undo") }));
    expect(api.takeBack).toHaveBeenLastCalledWith(101, 9);
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
  });

  it("says a mark that failed, and the CV still reads ready to send", async () => {
    detail = { ...at("interviewing"), documents: drafted };
    vi.mocked(api.documentFile).mockReturnValue(new Promise(() => undefined));
    vi.mocked(api.sendDrafts).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("interviewing") }), "workspace");
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-open") }));
    const reader = await screen.findByRole("dialog", { name: kept.filename });
    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }));
    expect(await screen.findByText(msg("applications-documents-sent-failed"))).toBeInTheDocument();
    expect(within(column()).getByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(within(reader).getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) })).toBeInTheDocument();
  });

  it("says why Undo cannot take a send back while a newer draft of its kind is held", async () => {
    detail = { ...at("applied"), documents: drafted };
    vi.mocked(api.documentFile).mockReturnValue(new Promise(() => undefined));
    vi.mocked(api.sendDrafts).mockImplementation(async () => {
      if (detail) detail = { ...detail, documents: sent };
      return { documents: sent };
    });
    vi.mocked(api.takeBack).mockRejectedValueOnce(new ApiError("a newer draft is held", 409, "draft-held"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    await userEvent.click(await within(column()).findByRole("button", { name: msg("applications-cv-open") }));
    const reader = await screen.findByRole("dialog", { name: kept.filename });
    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }));
    await userEvent.click(await within(reader).findByRole("button", { name: msg("applications-cv-mark-sent-undo") }));
    expect(api.takeBack).toHaveBeenCalledWith(101, 9);
    expect(await screen.findByText(msg("error-draft-held"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-cv-unsent-failed"))).toBeNull();
  });

  it("shows the documents each write leaves the role with, even when the read after it fails", async () => {
    detail = at("applied");
    vi.mocked(api.documentFile).mockReturnValue(new Promise(() => undefined));
    vi.mocked(api.sendDrafts).mockResolvedValue({ documents: sent });
    vi.mocked(api.takeBack).mockResolvedValue({ documents: drafted });
    vi.mocked(api.discardDraft).mockResolvedValue({ documents: none });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), "workspace");
    await waitFor(() => expect(emptyPage()).not.toBeNull());
    // From here on every read of the role fails: what the page shows is what
    // the writes answered.
    vi.mocked(api.application).mockRejectedValue(new ApiError("down", 500));
    const reads = vi.mocked(api.application).mock.calls.length;

    await choose(new File(["my CV"], "cv.pdf", { type: "application/pdf" }));
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(emptyPage()).toBeNull();

    await userEvent.click(within(column()).getByRole("button", { name: msg("applications-cv-open") }));
    const reader = await screen.findByRole("dialog", { name: kept.filename });
    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-documents-mark-sent", { held: "cv" }) }));
    await waitFor(() => expect(sentLine()).not.toBeNull());
    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-cv-mark-sent-undo") }));
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();

    await userEvent.click(within(reader).getByRole("button", { name: msg("applications-cv-discard-label") }));
    await userEvent.click(screen.getByRole("button", { name: msg("applications-cv-discard") }));
    await waitFor(() => expect(emptyPage()).not.toBeNull());
    expect(vi.mocked(api.application).mock.calls.length, "each write asked for a read, and each failed").toBeGreaterThan(reads);
  });

  it("refuses a file over 10 MB before sending it, in the person's words", async () => {
    detail = at("networking");
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("networking") }), "workspace");
    await waitFor(() => expect(emptyPage()).not.toBeNull());
    await choose(new File([new Uint8Array(10 * 1024 * 1024 + 1)], "big.pdf", { type: "application/pdf" }));
    expect(await screen.findByText(msg("error-document-refused", { reason: "too_large" }))).toBeInTheDocument();
    expect(api.keepDocument).not.toHaveBeenCalled();
    expect(emptyPage()).not.toBeNull();
  });

  it("says why the engine refused a CV, and reads the role again to show the one it holds", async () => {
    detail = at("researching");
    vi.mocked(api.keepDocument).mockRejectedValueOnce(new ApiError("held", 409, "document-held"));
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace");
    await waitFor(() => expect(emptyPage()).not.toBeNull());
    // Another window kept a CV meanwhile: the page's copy of the role is behind.
    detail = { ...detail, documents: drafted };
    await choose(new File(["my CV"], "cv.pdf", { type: "application/pdf" }));
    expect(await screen.findByText(msg("error-document-held"))).toBeInTheDocument();
    expect(await within(column()).findByTitle(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(emptyPage()).toBeNull();
  });
});

describe("one write, one read", () => {
  const step = (id: number, text: string, due: string | null) => ({
    id, text, kind: null, due, created_at: daysAgo(2), done_at: null,
  });
  const comment = {
    kind: "comment" as const, id: 1, created_at: daysAgo(1), actor: "user" as const, source: "app" as const,
    body: "Call went well", edited_at: null,
  };
  const appliedWith = (jobId: number, steps = [step(jobId * 10 + 1, "Email the recruiter", tomorrowNoon())]) =>
    applicationDetailFixture({
      application: applicationCardFixture({ job_id: jobId, pursuit_id: 10, stage: "applied", stage_since: daysAgo(3), steps }),
    });
  const pursuedPosting = (id: number, title: string) =>
    posting({ id, title, is_favorite: true, pursuit: { ...pursuit("applied"), job_id: id } });
  // The reads and writes here chain on promises alone, with no timer: one
  // turn of the event loop runs every step they have queued.
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });

  it("says the workspace could not load, and Try again reads it again", async () => {
    detail = appliedWith(101);
    vi.mocked(api.application).mockRejectedValueOnce(new ApiError("down", 500));
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    const failed = await within(main()).findByRole("alert");
    expect(failed).toHaveTextContent(msg("applications-ws-load-failed"));

    await userEvent.click(within(failed).getByRole("button", { name: msg("common-try-again") }));
    expect(await within(main()).findByText(msg("applications-ws-next"))).toBeInTheDocument();
    expect(within(main()).queryByRole("alert")).toBeNull();
  });

  it("draws the Pipeline section and the documents with the blocks that lead them, never before", async () => {
    detail = appliedWith(101);
    const choices = deferred<{ choices: Record<string, unknown> }>();
    vi.mocked(api.viewChoices).mockReturnValueOnce(choices.promise as ReturnType<typeof api.viewChoices>);
    forgetViewChoices();
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    await loadPostingWorkspace();
    await settle();
    expect(api.application, "the role is read").toHaveBeenCalled();
    expect(within(main()).queryByText(msg("applications-ws-next"))).toBeNull();
    expect(row(msg("applications-posting-stage")), "the section would be pushed down").toBeUndefined();
    expect(within(column()).queryByText(msg("applications-documents-title"))).toBeNull();

    await act(async () => choices.resolve({ choices: {} }));
    expect(within(main()).getByText(msg("applications-ws-next"))).toBeInTheDocument();
    expect(row(msg("applications-posting-stage"))).toBeDefined();
    expect(within(column()).getByText(msg("applications-documents-title"))).toBeInTheDocument();
  });

  it("keeps the Pipeline section where the workspace could not load: no blocks come to push it", async () => {
    detail = appliedWith(101);
    vi.mocked(api.application).mockRejectedValue(new ApiError("down", 500));
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    await within(main()).findByRole("alert");
    expect(row(msg("applications-posting-stage"))).toBeDefined();
  });

  it("asks for its code again when it opens after an early ask failed, and reports a failure once it is open", async () => {
    const lost = vi.spyOn(console, "error").mockImplementation(() => undefined);
    detail = appliedWith(101);
    vi.mocked(postingWorkspaceNow).mockReturnValue(null);
    vi.mocked(loadPostingWorkspace).mockRejectedValueOnce(new Error("offline"));
    const { unmount } = renderPosting(pursuedPosting(101, TITLE));
    await settle();
    expect(row(msg("applications-posting-stage")), "the posting is read all the same").toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Tab: workspace" }));
    expect(await within(main()).findByText(msg("applications-ws-next"))).toBeInTheDocument();
    unmount();

    vi.mocked(loadPostingWorkspace).mockRejectedValueOnce(new Error("offline"));
    render(
      <ErrorBoundary fallback={(error) => <p role="alert">{error.message}</p>}>
        <ToastProvider>
          <MemoryRouter><Posting initial={pursuedPosting(101, TITLE)} asked="workspace" /></MemoryRouter>
        </ToastProvider>
      </ErrorBoundary>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("offline");
    lost.mockRestore();
  });

  it("says the activity could not load, never that there is none, and Try again reads it again", async () => {
    detail = appliedWith(101);
    vi.mocked(api.activity)
      .mockRejectedValueOnce(new ApiError("down", 500))
      .mockResolvedValue({ items: [comment] } as Awaited<ReturnType<typeof api.activity>>);
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    const failed = await within(main()).findByRole("alert");
    expect(failed).toHaveTextContent(msg("applications-feed-load-failed"));
    expect(within(main()).queryByText(msg("applications-feed-empty"))).toBeNull();

    await userEvent.click(within(failed).getByRole("button", { name: msg("common-try-again") }));
    expect(await within(main()).findByText("Call went well")).toBeInTheDocument();
    expect(within(main()).queryByRole("alert")).toBeNull();
  });

  it("paints notes saved from the role left behind on that role alone", async () => {
    vi.mocked(api.application).mockImplementation(async (jobId) => structuredClone(appliedWith(jobId)));
    renderPosting(pursuedPosting(101, TITLE), "workspace", pursuedPosting(102, "Other role"));
    await within(main()).findByText("Notes page");
    const firstRolesSave = notesSaves[notesSaves.length - 1];

    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(api.application).toHaveBeenCalledWith(102, expect.anything()));
    await act(async () => { await firstRolesSave("Call Sam on Friday", ""); });
    expect(api.setPursuit).toHaveBeenLastCalledWith(101, expect.objectContaining({ notes: "Call Sam on Friday" }));
    expect(screen.getByTestId("notes").textContent, "the open role keeps its own notes").toBe("");
  });

  it("reads the application once and the feed once for a pursuit write that landed", async () => {
    detail = appliedWith(101);
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    await within(main()).findByText(msg("applications-ws-next"));
    await settle();
    expect(api.application).toHaveBeenCalledTimes(1);
    expect(api.activity).toHaveBeenCalledTimes(1);

    const priority = await findRow(msg("applications-fact-priority"));
    await userEvent.click(within(priority).getByRole("button"));
    const menu = await screen.findByRole("dialog", { name: msg("applications-priority-menu", { title: TITLE }) });
    await userEvent.click(within(menu).getByRole("button", { name: new RegExp(msg("applications-priority-high")) }));
    await waitFor(() => expect(appState.savedChanged).toHaveBeenCalledWith({ jobId: 101, saved: true }));
    await waitFor(() => expect(api.application).toHaveBeenCalledTimes(2));
    await settle();

    expect(api.application, "the announcement's read, and no second one by hand").toHaveBeenCalledTimes(2);
    expect(api.activity, "the feed follows the same announcement once").toHaveBeenCalledTimes(2);
  });

  it("announces an interview deleted on the posting, so the board under it reads the role again", async () => {
    const round = {
      id: 3, position: 3, calendar_uid: "interview-3@roleband", label: "Hiring manager", scheduled_at: tomorrowNoon(), all_day: false, format: null, link: null,
      outcome: null, notes: null, prepared: [], created_at: daysAgo(1), updated_at: daysAgo(1),
    };
    detail = applicationDetailFixture({
      application: applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "interviewing", stage_since: daysAgo(3) }),
      interviews: [round],
    });
    vi.mocked(api.deleteInterview).mockImplementation(async () => {
      if (detail) detail = { ...detail, interviews: [] };
      return undefined as never;
    });
    renderPosting(posting({ id: 101, title: TITLE, is_favorite: true, pursuit: { ...pursuit("interviewing"), job_id: 101 } }), "workspace");
    await userEvent.click(await within(main()).findByRole("button", {
      name: msg("applications-interview-edit-label", { label: "Hiring manager" }),
    }));
    const form = await screen.findByRole("dialog", { name: msg("applications-interview-edit-title") });
    await userEvent.click(within(form).getByRole("button", { name: msg("applications-interview-delete") }));
    await userEvent.click(within(form).getByRole("button", { name: msg("applications-comment-delete") }));

    await waitFor(() => expect(appState.savedChanged).toHaveBeenCalledWith({ jobId: 101, saved: true }));
    await settle();
    expect(api.deleteInterview).toHaveBeenCalledExactlyOnceWith(101, 3);
    expect(api.application, "the first read and the announcement's, none by hand").toHaveBeenCalledTimes(2);
  });

  it("keeps the feed on screen while it reads again after a tab toggle, instead of clearing it", async () => {
    detail = appliedWith(101);
    vi.mocked(api.activity).mockResolvedValue({ items: [comment] } as Awaited<ReturnType<typeof api.activity>>);
    renderPosting(pursuedPosting(101, TITLE), "workspace");
    expect(await within(main()).findByText("Call went well")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Tab: posting" }));
    // The next read never answers: what is on screen is the answer it had.
    vi.mocked(api.activity).mockImplementation(() => new Promise(() => undefined));
    await userEvent.click(screen.getByRole("button", { name: "Tab: workspace" }));
    await waitFor(() => expect(api.activity).toHaveBeenCalledTimes(2));
    expect(within(main()).getByText("Call went well"), "the feed is not cleared to read again").toBeInTheDocument();
  });

  it("leaves the role it did not write to alone when an Undo fails after another role was opened", async () => {
    detail = appliedWith(101, [step(1011, "Email the recruiter", tomorrowNoon()), step(1012, "Ask Sam", null)]);
    vi.mocked(api.application).mockImplementation(async (jobId) => structuredClone(jobId === 101 ? detail! : appliedWith(102)));
    vi.mocked(api.updateStep).mockResolvedValueOnce({} as Awaited<ReturnType<typeof api.updateStep>>);
    vi.mocked(api.updateStep).mockRejectedValueOnce(new ApiError("down", 500));
    renderPosting(pursuedPosting(101, TITLE), "workspace", pursuedPosting(102, "Other role"));
    await userEvent.click(await screen.findByRole("button", { name: msg("applications-upnext-done-label", { step: "Email the recruiter" }) }));
    const undo = await screen.findByRole("button", { name: msg("applications-move-undo") });
    expect(api.updateStep).toHaveBeenCalledWith(101, 1011, { done: true });

    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(api.application).toHaveBeenCalledWith(102, expect.anything()));
    await settle();
    const before = vi.mocked(api.application).mock.calls.length;

    await userEvent.click(undo);
    expect(await screen.findByText(msg("applications-upnext-undo-failed", { title: TITLE }))).toBeInTheDocument();
    await settle();
    expect(api.application, "the open role is not read for a change made on another").toHaveBeenCalledTimes(before);
    expect(api.updateStep).toHaveBeenLastCalledWith(101, 1011, { done: false });
  });
});

describe("a role switch", () => {
  it("paints what a write answered on the role it was made on alone", async () => {
    const waits = (id: number) => ({ drafts: [], for_review: [{ id, kind: "cv" as const, filename: `cv ${id}.pdf`, media_type: "application/pdf", size_bytes: 5, attached_at: daysAgo(0) }], submissions: [] });
    const step = stepFixture({ id: 31, kind: "review_cv", text: "Review your CV" });
    const held = (id: number, cv: number) => ({
      ...applicationDetailFixture({ application: applicationCardFixture({ job_id: id, pursuit_id: 10, stage: "researching", stage_since: daysAgo(3), steps: [step], next_action: step.text }) }),
      documents: waits(cv),
    });
    let reads = 0;
    vi.mocked(api.application).mockImplementation(async (id) => {
      // The other role is read once: a later read would paint over the fault.
      if (id === 102 && reads++ > 0) return new Promise<ApplicationDetail>(() => {});
      return held(id, id === 102 ? 8 : 6);
    });
    const answer = deferred<Awaited<ReturnType<typeof api.chooseDraft>>>();
    vi.mocked(api.chooseDraft).mockReturnValue(answer.promise);
    const other = posting({ id: 102, title: "Other role", is_favorite: true, pursuit: { ...pursuit("researching"), job_id: 102 } });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("researching") }), "workspace", other);
    const tick = msg("applications-upnext-done-label", { step: msg("applications-step-review-cv") });
    await userEvent.click(await within(main()).findByRole("button", { name: tick }));
    await waitFor(() => expect(api.chooseDraft).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(reads).toBeGreaterThan(0));
    await waitFor(() => expect(screen.getByTestId("cv")).toHaveTextContent("review"));
    await act(async () => {
      answer.resolve({ documents: { drafts: waits(6).for_review, for_review: [], submissions: [] }, step: { ...step, done_at: daysAgo(0) } });
      await answer.promise;
    });
    expect(screen.getByTestId("cv")).toHaveTextContent("review");
  });

  it("closes the interview form and the stage menu opened on the role left behind", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(3) }),
    });
    vi.mocked(api.application).mockImplementation(async () => structuredClone(detail!));
    const other = posting({ id: 102, title: "Other role", is_favorite: true, pursuit: { ...pursuit("applied"), job_id: 102 } });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), null, other);
    await findRow(msg("applications-posting-stage"));

    await userEvent.keyboard("i");
    await screen.findByRole("dialog", { name: msg("applications-interview-add-title") });
    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-interview-add-title") }),
      "an interview form for the old role must not write against the new one").toBeNull());

    await userEvent.keyboard("m");
    await screen.findByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Other role" }) });
  });

  it("closes a stage menu opened on the role left behind", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(3) }),
    });
    vi.mocked(api.application).mockImplementation(async () => structuredClone(detail!));
    const other = posting({ id: 102, title: "Other role", is_favorite: true, pursuit: { ...pursuit("applied"), job_id: 102 } });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), null, other);
    await findRow(msg("applications-posting-stage"));

    await userEvent.keyboard("m");
    await menuOf();
    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /stage/i })).toBeNull());
    expect(screen.queryByRole("dialog", { name: msg("applications-stage-menu-label", { title: "Other role" }) })).toBeNull();
  });

  it("leaves the interview form open on the new role when a save sent from the old one lands late", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(3) }),
    });
    vi.mocked(api.application).mockImplementation(async () => structuredClone(detail!));
    let land!: () => void;
    vi.mocked(api.addInterview).mockImplementationOnce(() => new Promise((resolve) => { land = () => resolve(undefined as never); }));
    const other = posting({ id: 102, title: "Other role", is_favorite: true, pursuit: { ...pursuit("applied"), job_id: 102 } });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), null, other);
    await findRow(msg("applications-posting-stage"));
    const form = () => screen.queryByRole("dialog", { name: msg("applications-interview-add-title") });

    await userEvent.keyboard("i");
    const first = await screen.findByRole("dialog", { name: msg("applications-interview-add-title") });
    const today = within(first).getAllByRole("button").find((day) => day.getAttribute("aria-current") === "date")!;
    await userEvent.click(today);
    await userEvent.click(within(first).getByRole("button", { name: msg("applications-interview-add") }));
    await waitFor(() => expect(api.addInterview).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.addInterview).mock.calls[0][0], "the save is the first role's").toBe(101);

    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(form()).toBeNull());
    await userEvent.keyboard("i");
    await screen.findByRole("dialog", { name: msg("applications-interview-add-title") });

    await act(async () => land());
    // The save chains on promises alone: one turn of the event loop ends it.
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(form(), "the first role's save closes only its own form").not.toBeNull();
  });

  it("opens no form left open on a role when the person comes back to it", async () => {
    detail = applicationDetailFixture({
      application: applicationCardFixture({ pursuit_id: 10, stage: "applied", stage_since: daysAgo(3) }),
    });
    vi.mocked(api.application).mockImplementation(async () => structuredClone(detail!));
    const other = posting({ id: 102, title: "Other role", is_favorite: true, pursuit: { ...pursuit("applied"), job_id: 102 } });
    renderPosting(posting({ is_favorite: true, pursuit: pursuit("applied") }), null, other);
    await findRow(msg("applications-posting-stage"));

    await userEvent.keyboard("i");
    await screen.findByRole("dialog", { name: msg("applications-interview-add-title") });
    await userEvent.click(screen.getByRole("button", { name: "Open the other role" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: msg("applications-interview-add-title") })).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "Back to the first role" }));
    await findRow(msg("applications-posting-stage"));
    expect(screen.queryByRole("dialog", { name: msg("applications-interview-add-title") }), "a form left behind stays closed").toBeNull();
  });
});

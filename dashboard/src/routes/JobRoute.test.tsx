import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ApplicationDetail, type JobDetail } from "../api";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture, stepFixture } from "../test/fixtures";
import { msg } from "../test/msg";
import { ToastProvider } from "../ui/Toast";
import { POSITION_ROUTE } from "../routing/paths";
import { JobRoute } from "./JobRoute";

/* A role's page whole: the posting, the pipeline composed into it and the
 * notes editor, over an API that is a small store, so what a tab shows on
 * coming back is what the page itself carried. */

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  api: {
    job: vi.fn(),
    similar: vi.fn(async () => ({ items: [] })),
    jobHistory: vi.fn(async () => ({ items: [] })),
    application: vi.fn(),
    activity: vi.fn(async () => ({ items: [] })),
    setPursuit: vi.fn(),
    addStep: vi.fn(),
    viewChoices: vi.fn(async () => ({ choices: {} })),
    referenceSources: vi.fn(async () => ({ sources: [] })),
  },
}));

let redraw: () => void = () => undefined;
const appState = {
  refreshStats: vi.fn(), openJob: vi.fn(), openCompare: vi.fn(), markJobViewed: vi.fn(), setCompare: vi.fn(), toggleCompare: vi.fn(),
  compareIds: new Set<number>(), viewedIds: new Set<number>(), compareFull: false, compareCap: 3, favVersion: 0,
  savedChanged: vi.fn(() => {
    appState.favVersion += 1;
    redraw();
  }),
};
vi.mock("../context/JobWorkspace", () => ({ useJobWorkspace: () => appState, useJobActions: () => appState }));
vi.mock("../context/MissionState", () => ({ useMissionActions: () => appState }));
vi.mock("../context/SyncState", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../context/SyncState")>()),
  useSyncEpoch: () => ({ referenceVersion: 0 }),
}));

const TITLE = "Staff Product Manager, Savings";
let job: JobDetail;
let detail: ApplicationDetail;

function Page() {
  const [, setDrawn] = useState(0);
  useEffect(() => {
    redraw = () => setDrawn((n) => n + 1);
    return () => { redraw = () => undefined; };
  }, []);
  return (
    <>
      <Link to="/company/openai/job/102?tab=workspace">Another role</Link>
      <Routes><Route path={POSITION_ROUTE} element={<JobRoute />} /></Routes>
    </>
  );
}
const openWorkspace = () => render(
  <ToastProvider>
    <MemoryRouter initialEntries={["/company/openai/job/101?tab=workspace"]}><Page /></MemoryRouter>
  </ToastProvider>,
);
const tab = (name: "posting" | "workspace") => screen.getByRole("tab", {
  name: name === "posting" ? msg("role-job-detail-tab-posting") : msg("role-job-detail-tab-workspace"),
});
const notesPage = () => screen.findByRole("textbox", { name: msg("applications-notes-label") });

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  // Typing scrolls the caret into view, which reads layout the test page does not have.
  Range.prototype.getClientRects = () => ({ length: 0, item: () => null, [Symbol.iterator]: [][Symbol.iterator] }) as unknown as DOMRectList;
  Range.prototype.getBoundingClientRect = () => new DOMRect();
  // jsdom does not say what is editable, which is how the page tells a typed "m" from its shortcut.
  Object.defineProperty(HTMLElement.prototype, "isContentEditable", {
    configurable: true, get(this: HTMLElement) { return this.closest("[contenteditable=true]") !== null; },
  });
  // Starred and nothing more: in Considering, with no pursuit yet.
  job = jobDetailFixture({ id: 101, company: "openai", title: TITLE, is_favorite: true, pursuit: null });
  detail = applicationDetailFixture({
    application: applicationCardFixture({ job_id: 101, pursuit_id: null, stage: "saved", starred: true, title: TITLE }),
  });
  vi.mocked(api.job).mockImplementation(async () => structuredClone(job));
  vi.mocked(api.application).mockImplementation(async () => structuredClone(detail));
  vi.mocked(api.setPursuit).mockImplementation(async (jobId, { notes_was: _was, ...update }) => {
    const at = new Date().toISOString();
    const pursuit = {
      ...(job.pursuit ?? {
        id: 10, job_id: jobId, stage: "saved" as const, priority: 3, notes: null, next_action: null, next_action_due: null, created_at: at,
      }),
      ...update, updated_at: at,
    } as NonNullable<JobDetail["pursuit"]>;
    job = { ...job, pursuit };
    detail = { ...detail, application: { ...detail.application, pursuit_id: 10, stage: pursuit.stage } };
    return { pursuit, submission_id: null, ticked_step_id: null };
  });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLElement.prototype, "isContentEditable");
});

describe("a saved role with no pursuit yet", () => {
  const writeNotes = async (text: string) => {
    const page = await notesPage();
    act(() => page.focus());
    await userEvent.keyboard(text);
    await waitFor(() => expect(job.pursuit?.notes).toBe(text), { timeout: 3000 });
    // The save's answer reached the page.
    await waitFor(() => expect(appState.savedChanged).toHaveBeenCalled());
  };
  const leaveAndReturn = async () => {
    await userEvent.click(tab("posting"));
    expect(screen.queryByRole("textbox", { name: msg("applications-notes-label") })).toBeNull();
    await userEvent.click(tab("workspace"));
  };

  it("keeps its first notes on the page across the Posting tab", async () => {
    openWorkspace();
    await writeNotes("Ask Maya for an intro.");
    await leaveAndReturn();
    expect(await notesPage()).toHaveTextContent("Ask Maya for an intro.");
    expect(api.job, "from the page, not from a second read of the posting").toHaveBeenCalledTimes(1);
  });

  it("keeps notes written after its first write was a stage move", async () => {
    openWorkspace();
    await notesPage();
    await userEvent.keyboard("m");
    const menu = await screen.findByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) });
    await userEvent.click(within(menu).getByRole("button", { name: /Researching/ }));
    await waitFor(() => expect(job.pursuit?.stage).toBe("researching"));
    await writeNotes("Two seniors on the team.");
    await leaveAndReturn();
    expect(await notesPage()).toHaveTextContent("Two seniors on the team.");
    expect(screen.getByRole("button", { name: msg("applications-stage-star", { stage: "Researching" }) })).toBeInTheDocument();
  });

  it("keeps notes and the step after its first write was a step", async () => {
    vi.mocked(api.addStep).mockImplementation(async (_jobId, write) => {
      const step = stepFixture({ id: 7, text: write.text, due: write.due ?? null });
      detail = { ...detail, application: { ...detail.application, pursuit_id: 10, steps: [step] } };
      return { step };
    });
    openWorkspace();
    await notesPage();
    await userEvent.click(screen.getByRole("textbox", { name: msg("applications-ws-next-add") }));
    await userEvent.keyboard("Call Dana{Enter}");
    expect(await screen.findByText("Call Dana")).toBeInTheDocument();
    await writeNotes("She knows the hiring manager.");
    await leaveAndReturn();
    expect(await notesPage()).toHaveTextContent("She knows the hiring manager.");
    expect(screen.getByText("Call Dana")).toBeInTheDocument();
  });
});

describe("one role giving place to another", () => {
  afterEach(() => { Reflect.deleteProperty(document, "startViewTransition"); });

  it("keeps notes that finish saving during the turn off the role that arrives", async () => {
    // The browser begins the turn a frame after the next posting is in hand.
    let begin: (() => Promise<void>) | undefined;
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: (draw: () => Promise<void>) => {
        begin = draw;
        return { ready: Promise.resolve(), finished: new Promise(() => undefined), skipTransition: () => undefined };
      },
    });
    const pursuit = (id: number, notes: string) => ({
      id, job_id: id, stage: "researching" as const, priority: 3, notes, next_action: null, next_action_due: null,
      created_at: "2026-11-04T12:00:00Z", updated_at: "2026-11-04T12:00:00Z",
    });
    job = { ...job, pursuit: pursuit(101, "") };
    const next = jobDetailFixture({ id: 102, company: "openai", title: "Head of Payments", is_favorite: true, pursuit: pursuit(102, "Referred by Lee.") });
    vi.mocked(api.job).mockImplementation(async (id) => structuredClone(id === 102 ? next : job));
    vi.mocked(api.application).mockImplementation(async (id) => applicationDetailFixture({
      application: applicationCardFixture({ job_id: id, pursuit_id: id, stage: "researching", starred: true, title: id === 102 ? next.title : TITLE }),
    }));
    let land!: () => void;
    vi.mocked(api.setPursuit).mockImplementationOnce((_jobId, { notes }) => new Promise((resolve) => {
      land = () => resolve({ pursuit: pursuit(101, notes ?? ""), submission_id: null, ticked_step_id: null });
    }));

    openWorkspace();
    const page = await notesPage();
    act(() => page.focus());
    await userEvent.keyboard("Ask Maya for an intro.");
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalled(), { timeout: 3000 });
    await userEvent.click(screen.getByRole("link", { name: "Another role" }));
    await waitFor(() => expect(begin, "the next posting is in hand, the last one still drawn").toBeDefined());
    await act(async () => land());
    await act(() => begin!());

    await waitFor(async () => expect(await notesPage()).toHaveTextContent("Referred by Lee."));
    expect(await notesPage()).not.toHaveTextContent("Ask Maya");
  });
});

describe("a role's Workspace left open past midnight", () => {
  it("turns a step due today overdue by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 4, 23, 58));
    const due = new Date(2026, 10, 4, 12).toISOString();
    detail = applicationDetailFixture({
      application: applicationCardFixture({
        job_id: 101, pursuit_id: 10, stage: "applied", title: TITLE, next_action: "Send the references", next_action_due: due,
        steps: [stepFixture({ id: 1, text: "Send the references", due })],
      }),
    });
    openWorkspace();
    await screen.findByText("Send the references");
    const late = msg("applications-card-overdue", { days: 1 });
    expect(screen.queryAllByText(late)).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
    expect(screen.queryAllByText(late).length).toBeGreaterThan(0);
  });
});

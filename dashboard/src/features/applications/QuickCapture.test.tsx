import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act, type ReactNode, useState } from "react";
import { MemoryRouter, type NavigateFunction, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, onTestFinished, type Mock, vi } from "vitest";
import { api, type JobDetail } from "../../api";
import { useJobActions } from "../../context/JobWorkspace";
import { useMissionActions } from "../../context/MissionState";
import { applicationCardFixture, jobFixture, jobListFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { dayKey, dueFromDay, shiftDay } from "./monthGrid";
import { type CaptureKind, QuickCapture } from "./QuickCapture";

/* Quick capture is a window in two steps: which role, then the words. From
 * anywhere but a posting the person chooses the role from every role in the
 * pipeline, the one touched last on top, with the arrows and Enter; over a
 * posting the window opens on the words for that role. A role to save is
 * found on the Radar and saved as it is chosen. Every write goes through the
 * role's save command; a write that lands is announced and closes the window,
 * one that fails keeps the window and what was typed. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    job: vi.fn(),
    jobs: vi.fn(),
    applications: vi.fn(),
    addStep: vi.fn(),
    addComment: vi.fn(),
    setFavorite: vi.fn(),
  },
}));
vi.mock("../../context/JobWorkspace", () => ({ useJobActions: vi.fn() }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: vi.fn() }));

let savedChanged: ReturnType<typeof vi.fn>;
let onClose: Mock<() => void>;

const openai = applicationCardFixture({
  job_id: 101, pursuit_id: 10, stage: "applied", starred: true, title: "Staff PM, API", last_activity_at: null,
});
const anthropic = applicationCardFixture({
  job_id: 202, pursuit_id: null, stage: "saved", starred: true, company: "anthropic", title: "Principal PM, Payments",
  last_activity_at: "2026-12-18T09:00:00Z",
});
/** Twelve roles, each touched a day before the one above it: a list longer
 *  than the window shows at once. */
const many = Array.from({ length: 12 }, (_, i) => applicationCardFixture({
  job_id: 500 + i, pursuit_id: 50 + i, stage: "researching", starred: true, company: "google",
  title: `Role ${i + 1}`, last_activity_at: new Date(Date.UTC(2026, 11, 18 - i)).toISOString(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  savedChanged = vi.fn();
  onClose = vi.fn<() => void>();
  vi.mocked(useJobActions).mockReturnValue({ savedChanged } as never);
  vi.mocked(useMissionActions).mockReturnValue({ refreshStats: vi.fn() } as never);
  vi.mocked(api.applications).mockResolvedValue({ applications: [openai, anthropic] });
  vi.mocked(api.job).mockResolvedValue({
    ...jobFixture, title: "Staff PM, API", is_favorite: true, pipeline_stage: "applied",
  } as unknown as JobDetail);
  vi.mocked(api.addStep).mockResolvedValue({ step: {} } as never);
  vi.mocked(api.addComment).mockResolvedValue({ comment: {} } as never);
  vi.mocked(api.setFavorite).mockResolvedValue({ job_id: 0, is_favorite: true } as never);
});

const show = (kind: CaptureKind, at: string) =>
  render(
    <MemoryRouter initialEntries={[at]}>
      <QuickCapture kind={kind} onClose={onClose} />
    </MemoryRouter>,
  );

const dialog = () => within(screen.getByRole("dialog"));
const find = () => screen.findByRole("combobox", { name: msg("applications-capture-find") });
const list = () => screen.findByRole("listbox", { name: msg("applications-capture-matches") });
const rows = async () => within(await list()).getAllByRole("option").map((row) => row.textContent);
const highlighted = () => screen.getByRole("option", { selected: true });
const meta = (company: string, stage: string) => msg("applications-capture-role-meta", { company, stage });

/** The role the words are for, in the head of the second step. */
const roleShown = () => document.querySelector(".capture-role")?.textContent ?? null;

describe("QuickCapture: which role", () => {
  it("lists every role in the pipeline, the one touched last on top, with its company and stage", async () => {
    vi.mocked(api.applications).mockResolvedValue({ applications: [openai, anthropic, ...many] });
    show("comment", "/statistics/overview");

    const found = await rows();
    expect(found).toHaveLength(14);
    expect(found[0]).toBe(`Principal PM, Payments${meta("Anthropic", msg("taxonomy-stage-saved"))}`);
    expect(found[1]).toBe(`Role 1${meta("Google", msg("taxonomy-stage-researching"))}`);
    // Never touched: last.
    expect(found[found.length - 1]).toBe(`Staff PM, API${meta("OpenAI", msg("taxonomy-stage-applied"))}`);
  });

  it("reaches a ninth role with the arrows alone, and Enter chooses the highlighted one", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockResolvedValue({ applications: many });
    show("comment", "/statistics/overview");

    const field = await find();
    expect(field).toHaveFocus();
    await list();
    expect(highlighted()).toHaveTextContent("Role 1");
    await user.keyboard("{ArrowDown>8/}");
    expect(highlighted()).toHaveTextContent("Role 9");
    expect(field).toHaveAttribute("aria-activedescendant", highlighted().id);
    await user.keyboard("{Enter}");

    expect(roleShown()).toContain("Role 9");
    expect(screen.getByLabelText(msg("applications-capture-comment"))).toHaveFocus();
  });

  it("closed with Escape from the list, gives the keyboard back to what opened it", async () => {
    const user = userEvent.setup();
    function Page() {
      const [capturing, setCapturing] = useState(false);
      return (
        <>
          <button onClick={() => setCapturing(true)}>Capture</button>
          {capturing && <QuickCapture kind="comment" onClose={() => setCapturing(false)} />}
        </>
      );
    }
    render(<MemoryRouter initialEntries={["/statistics/overview"]}><Page /></MemoryRouter>);
    const opener = screen.getByRole("button", { name: "Capture" });
    opener.focus();
    await user.keyboard("{Enter}");
    expect(await find()).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("stops the highlight at either end of the list", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");
    await list();

    await user.keyboard("{ArrowUp}");
    expect(highlighted()).toHaveTextContent("Principal PM, Payments");
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
    expect(highlighted()).toHaveTextContent("Staff PM, API");
  });

  it("narrows the list as the search is typed, and a click chooses too", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");

    await user.type(await find(), "openai");
    expect(await rows()).toEqual([`Staff PM, API${meta("OpenAI", msg("taxonomy-stage-applied"))}`]);
    await user.click(screen.getByRole("option", { name: /Staff PM, API/ }));

    expect(roleShown()).toContain("Staff PM, API");
  });

  it("the search field alone never submits: Enter with no role found does nothing", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");

    await user.type(await find(), "nothing like this{Enter}");

    expect(await screen.findByText(msg("applications-capture-no-matches"))).toBeInTheDocument();
    expect(roleShown()).toBeNull();
    expect(screen.getByRole("combobox")).toHaveValue("nothing like this");
    expect(api.addComment).not.toHaveBeenCalled();
    // The first step has no primary: choosing a role is the step.
    expect(dialog().queryByRole("button", { name: msg("applications-capture-comment-add") })).not.toBeInTheDocument();
  });

  it("keeps one window: the second step is drawn in the same frame, at the medium width", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");
    await list();
    const frame = screen.getByRole("dialog");
    expect(frame).toHaveClass("ui-dialog-standard", "ui-dialog-medium");

    await user.keyboard("{Enter}");

    expect(screen.getByRole("dialog")).toBe(frame);
    expect(frame).toHaveClass("ui-dialog-medium");
  });

  it("offers Try again when the pipeline cannot be read, and lists it once it can", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockRejectedValueOnce(new Error("offline"));
    show("comment", "/statistics/overview");

    expect(await screen.findByText(msg("applications-capture-find-failed"))).toBeInTheDocument();
    await user.click(dialog().getByRole("button", { name: msg("common-try-again") }));

    expect(await rows()).toHaveLength(2);
    expect(api.applications).toHaveBeenCalledTimes(2);
  });

  it("with nothing in the pipeline, says so rather than that nothing matched", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockResolvedValue({ applications: [] });
    show("step", "/statistics/overview");

    expect(await screen.findByText(msg("applications-capture-board-empty"))).toBeInTheDocument();
    await user.type(await find(), "staff");
    expect(screen.getByText(msg("applications-capture-board-empty"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-capture-no-matches"))).not.toBeInTheDocument();
  });
});

describe("QuickCapture: the words", () => {
  it("over a role's posting, opens on the words for that role and adds the step with its day", async () => {
    const user = userEvent.setup();
    show("step", "/company/openai/job/101?tab=posting");

    const words = await screen.findByLabelText(msg("applications-capture-step"));
    expect(roleShown()).toBe(`Staff PM, API${meta("OpenAI", msg("taxonomy-stage-applied"))}${msg("applications-capture-change")}`);
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(api.applications).not.toHaveBeenCalled();
    await user.type(words, "Email the recruiter");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-due-tomorrow") }));
    expect(dialog().getByRole("button", { name: msg("applications-capture-due-tomorrow") })).toHaveAttribute("aria-pressed", "true");
    await user.click(dialog().getByRole("button", { name: new RegExp(msg("applications-capture-step-add")) }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    const tomorrow = dueFromDay(dayKey(shiftDay(new Date(), 1)));
    expect(api.addStep).toHaveBeenCalledExactlyOnceWith(101, { text: "Email the recruiter", due: tomorrow });
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 101, saved: true });
  });

  it("keeps the role it opened on when the page behind it moves to another role", async () => {
    const user = userEvent.setup();
    let go: NavigateFunction = () => undefined;
    function Behind(): ReactNode {
      go = useNavigate();
      return null;
    }
    render(
      <MemoryRouter initialEntries={["/company/openai/job/101?tab=posting"]}>
        <QuickCapture kind="step" onClose={onClose} />
        <Behind />
      </MemoryRouter>,
    );
    const words = await screen.findByLabelText(msg("applications-capture-step"));
    await user.type(words, "Email the recruiter");

    act(() => {
      void go("/company/anthropic/job/202?tab=posting");
    });
    expect(api.job).toHaveBeenCalledTimes(1);
    await user.click(dialog().getByRole("button", { name: new RegExp(msg("applications-capture-step-add")) }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.addStep).toHaveBeenCalledExactlyOnceWith(101, { text: "Email the recruiter", due: null });
  });

  it("a day picked from the month goes with the step, and a second press on its chip takes it away", async () => {
    // A day ten days on stays inside the month grid shown, whatever day the
    // suite runs on.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 10, 0));
    onTestFinished(() => {
      vi.useRealTimers();
    });
    const user = userEvent.setup();
    show("step", "/company/openai/job/101");

    await user.type(await screen.findByLabelText(msg("applications-capture-step")), "Send the deck");
    const today = dialog().getByRole("button", { name: msg("applications-capture-due-today") });
    await user.click(today);
    await user.click(today);
    expect(today).toHaveAttribute("aria-pressed", "false");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-due-pick") }));
    const later = shiftDay(new Date(), 10);
    await user.click(document.querySelector<HTMLElement>(`[data-day="${dayKey(later)}"]`)!);
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() => expect(api.addStep).toHaveBeenCalledExactlyOnceWith(101, { text: "Send the deck", due: dueFromDay(dayKey(later)) }));
  });

  it("wakes the primary with the first word, and Cmd or Ctrl and Enter saves the comment", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");
    await list();
    await user.keyboard("{ArrowDown}{Enter}");

    const add = dialog().getByRole("button", { name: new RegExp(msg("applications-capture-comment-add")) });
    expect(add).toBeDisabled();
    const words = screen.getByLabelText(msg("applications-capture-comment"));
    await user.type(words, "Met Dana at the meetup");
    expect(add).toBeEnabled();
    // A comment holds lines: Enter starts one and saves nothing.
    await user.keyboard("{Enter}She runs the platform team");
    expect(api.addComment).not.toHaveBeenCalled();
    await user.keyboard("{Control>}{Enter}{/Control}");

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.addComment).toHaveBeenCalledExactlyOnceWith(101, "Met Dana at the meetup\nShe runs the platform team");
    expect(api.job).not.toHaveBeenCalled();
  });

  it("Change goes back to the list and keeps the words and the search", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");

    await user.type(await find(), "pm");
    await user.keyboard("{Enter}");
    await user.type(screen.getByLabelText(msg("applications-capture-comment")), "Asked about the team");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-change") }));

    expect(await find()).toHaveValue("pm");
    expect(await find()).toHaveFocus();
    await user.keyboard("{ArrowDown}{Enter}");
    const words = screen.getByLabelText(msg("applications-capture-comment"));
    expect(words).toHaveValue("Asked about the team");
    expect(roleShown()).toContain("Staff PM, API");
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() => expect(api.addComment).toHaveBeenCalledExactlyOnceWith(101, "Asked about the team"));
  });

  it("Change opens the list on the role it left, so Enter takes it back", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockResolvedValue({ applications: many });
    show("comment", "/statistics/overview");

    await list();
    await user.keyboard("{ArrowDown>4/}{Enter}");
    expect(roleShown()).toContain("Role 5");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-change") }));

    await list();
    expect(highlighted()).toHaveTextContent("Role 5");
    await user.keyboard("{Enter}");
    expect(roleShown()).toContain("Role 5");
  });

  it("Change over a posting opens the list on that posting's role, once the list arrives", async () => {
    const user = userEvent.setup();
    show("comment", "/company/openai/job/101");

    await screen.findByLabelText(msg("applications-capture-comment"));
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-change") }));

    expect(await rows()).toHaveLength(2);
    expect(highlighted()).toHaveTextContent("Staff PM, API");
    // Typing hands the highlight back to the first match.
    await user.type(await find(), "p");
    expect(highlighted()).toHaveTextContent("Principal PM, Payments");
  });

  it("keeps the window and the words when the write fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.addStep).mockRejectedValue(new Error("offline"));
    show("step", "/company/openai/job/101");

    const words = await screen.findByLabelText(msg("applications-capture-step"));
    await user.type(words, "Send the portfolio");
    await user.click(dialog().getByRole("button", { name: new RegExp(msg("applications-capture-step-add")) }));

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("applications-capture-failed"));
    expect(onClose).not.toHaveBeenCalled();
    expect(words).toHaveValue("Send the portfolio");
    expect(words).toBeEnabled();
    expect(savedChanged).not.toHaveBeenCalled();

    // Mending the words takes the earlier failure away.
    await user.type(words, " deck");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps the window and the words on a press outside it, and closes on one with no words", async () => {
    const user = userEvent.setup();
    show("comment", "/company/openai/job/101");
    const outside = () => document.querySelector<HTMLElement>(".ui-overlay-scrim");

    const words = await screen.findByLabelText(msg("applications-capture-comment"));
    await user.type(words, "The loop is four rounds, the last with the founder");
    await user.click(outside() as HTMLElement);
    expect(onClose).not.toHaveBeenCalled();
    expect(words).toHaveValue("The loop is four rounds, the last with the founder");

    await user.clear(words);
    await user.click(outside() as HTMLElement);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps the window and a step's chosen due date on a press outside, before any words", async () => {
    const user = userEvent.setup();
    show("step", "/company/openai/job/101");
    await screen.findByLabelText(msg("applications-capture-step"));

    await user.click(dialog().getByRole("button", { name: msg("applications-capture-due-week") }));
    expect(document.querySelector(".ui-overlay-scrim")).not.toBeNull();
    await user.click(document.querySelector<HTMLElement>(".ui-overlay-scrim") as HTMLElement);
    expect(onClose).not.toHaveBeenCalled();
  });

  it("holds the words still while the write is on its way", async () => {
    const user = userEvent.setup();
    let land: (value: never) => void = () => undefined;
    vi.mocked(api.addStep).mockReturnValue(new Promise((resolve) => { land = resolve; }));
    show("step", "/company/openai/job/101");

    const words = await screen.findByLabelText(msg("applications-capture-step"));
    await user.type(words, "Send the portfolio");
    await user.click(dialog().getByRole("button", { name: new RegExp(msg("applications-capture-step-add")) }));

    await waitFor(() => expect(words).toBeDisabled());
    expect(dialog().getByRole("button", { name: msg("applications-capture-due-today") })).toBeDisabled();
    expect(dialog().getByRole("button", { name: msg("applications-capture-change") })).toBeDisabled();
    // Nor can the window go while the write is the draft's only copy.
    expect(dialog().getByRole("button", { name: msg("applications-capture-cancel") })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    land({ step: {} } as never);
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it("says when the role under the window cannot be read, and reads it again on Try again", async () => {
    const user = userEvent.setup();
    vi.mocked(api.job).mockRejectedValueOnce(new Error("offline"));
    show("step", "/company/openai/job/101");

    expect(await screen.findByText(msg("applications-capture-role-failed"))).toBeInTheDocument();
    // No search stands in for the role that could not be read.
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await user.click(dialog().getByRole("button", { name: msg("common-try-again") }));

    expect(await screen.findByLabelText(msg("applications-capture-step"))).toBeInTheDocument();
    expect(roleShown()).toContain("Staff PM, API");
    expect(api.job).toHaveBeenCalledTimes(2);
  });

  it("over a role that cannot be read, another can still be chosen", async () => {
    const user = userEvent.setup();
    vi.mocked(api.job).mockRejectedValue(new Error("offline"));
    show("comment", "/company/openai/job/101");

    await user.click(await screen.findByRole("button", { name: msg("applications-capture-change") }));

    expect(await list()).toBeInTheDocument();
  });
});

describe("QuickCapture: saving a role", () => {
  it("finds the role on the Radar and saves it as it is chosen, never offering one already saved", async () => {
    const user = userEvent.setup();
    vi.mocked(api.jobs).mockResolvedValue({
      ...jobListFixture,
      items: [
        { ...jobFixture, id: 301, title: "Group PM, Search", is_favorite: false },
        { ...jobFixture, id: 302, title: "Group PM, Ads", is_favorite: true },
        { ...jobFixture, id: 303, title: "Group PM, Maps", is_favorite: false },
      ],
    });
    show("save", "/");

    expect(await screen.findByText(msg("applications-capture-find-hint"))).toBeInTheDocument();
    expect(api.jobs).not.toHaveBeenCalled();
    await user.type(await find(), "group pm");
    expect((await rows()).map((row) => row?.split("OpenAI")[0])).toEqual(["Group PM, Search", "Group PM, Maps"]);
    expect(vi.mocked(api.jobs).mock.lastCall?.[0]).toMatchObject({ q: "group pm" });
    await user.keyboard("{ArrowDown}{Enter}");

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.setFavorite).toHaveBeenCalledExactlyOnceWith(303, true);
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 303, saved: true });
  });

  it("chooses nothing from the last search's results while the new text has none yet", async () => {
    const user = userEvent.setup();
    vi.mocked(api.jobs).mockImplementation(async (filters) => ({
      ...jobListFixture,
      items: filters.q === "group pm"
        ? [{ ...jobFixture, id: 301, title: "Group PM, Search", is_favorite: false }]
        : [{ ...jobFixture, id: 401, title: "Staff PM, Maps", is_favorite: false }],
    }));
    show("save", "/");

    await user.type(await find(), "group pm");
    expect(await rows()).toEqual([expect.stringContaining("Group PM, Search")]);
    // Enter at once, inside the search's pause: the rows still answer "group pm".
    await user.clear(await find());
    await user.type(await find(), "staff pm{Enter}");
    expect(api.setFavorite).not.toHaveBeenCalled();

    await waitFor(async () => expect(await rows()).toEqual([expect.stringContaining("Staff PM, Maps")]));
    await user.keyboard("{Enter}");
    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledExactlyOnceWith(401, true));
  });

  it("reads past a page of saved roles to find unsaved ones to save", async () => {
    const user = userEvent.setup();
    const saved = Array.from({ length: 50 }, (_, i) => ({ ...jobFixture, id: 400 + i, title: `Saved PM ${i}`, is_favorite: true }));
    vi.mocked(api.jobs)
      .mockResolvedValueOnce({ ...jobListFixture, total: 51, limit: 50, offset: 0, items: saved })
      .mockResolvedValueOnce({ ...jobListFixture, total: 51, limit: 50, offset: 50, items: [{ ...jobFixture, id: 501, title: "Group PM, Maps", is_favorite: false }] });
    show("save", "/");

    await user.type(await find(), "pm");

    expect(await rows()).toEqual(["Group PM, MapsOpenAI"]);
    expect(vi.mocked(api.jobs).mock.calls.map(([filters]) => filters.offset)).toEqual([0, 50]);
  });

  it("keeps the list and says so when the save fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.jobs).mockResolvedValue({ ...jobListFixture, items: [{ ...jobFixture, id: 301, title: "Group PM, Search", is_favorite: false }] });
    vi.mocked(api.setFavorite).mockRejectedValue(new Error("offline"));
    show("save", "/");

    await user.type(await find(), "group");
    await list();
    await user.keyboard("{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("applications-capture-failed"));
    expect(onClose).not.toHaveBeenCalled();
    expect(await find()).toHaveValue("group");
  });

  it("over a role already saved, says so and writes nothing", async () => {
    show("save", "/company/openai/job/101");

    expect(await screen.findByText(msg("applications-capture-saved-already"))).toBeInTheDocument();
    expect(dialog().getByRole("button", { name: msg("applications-capture-save") })).toBeDisabled();
    expect(api.setFavorite).not.toHaveBeenCalled();
  });
});

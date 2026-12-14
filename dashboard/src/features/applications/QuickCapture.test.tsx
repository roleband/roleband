import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, type Mock, vi } from "vitest";
import { api, type JobDetail } from "../../api";
import { useJobActions } from "../../context/JobWorkspace";
import { useMissionActions } from "../../context/MissionState";
import { applicationCardFixture, jobFixture, jobListFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { dueFromDay } from "./monthGrid";
import { type CaptureKind, QuickCapture } from "./QuickCapture";

/* Quick capture writes through the role's save command from wherever the
 * palette was opened: over a role's posting it is for that role; elsewhere the
 * person finds one, on the board for a step or a comment and on the Radar for
 * a role to save. A write that lands is announced and closes the dialog; one
 * that fails keeps the dialog and what was typed. */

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

const openai = applicationCardFixture({ job_id: 101, pursuit_id: 10, stage: "applied", starred: true, title: "Staff PM, API" });
const anthropic = applicationCardFixture({ job_id: 202, pursuit_id: null, stage: "saved", starred: true, company: "anthropic", title: "Principal PM, Payments" });

beforeEach(() => {
  vi.clearAllMocks();
  savedChanged = vi.fn();
  onClose = vi.fn<() => void>();
  vi.mocked(useJobActions).mockReturnValue({ savedChanged } as never);
  vi.mocked(useMissionActions).mockReturnValue({ refreshStats: vi.fn() } as never);
  vi.mocked(api.applications).mockResolvedValue({ applications: [openai, anthropic] });
  vi.mocked(api.job).mockResolvedValue({ ...jobFixture, title: "Staff PM, API", is_favorite: true } as unknown as JobDetail);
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

/** The line naming the role, whole: its title and company are each their own
 *  content element inside it. */
const roleLine = (title: string, company: string) =>
  screen.findByText((_, el) =>
    el?.matches(".capture-role > span") === true &&
    el.textContent === msg("applications-capture-for", { title, company }));

describe("QuickCapture", () => {
  it("over a role's posting, adds the next step to that role with its day, and says so to every reader", async () => {
    const user = userEvent.setup();
    show("step", "/company/openai/job/101?tab=posting");

    expect(await roleLine("Staff PM, API", "OpenAI")).toBeInTheDocument();
    expect(api.applications).not.toHaveBeenCalled();
    await user.type(dialog().getByLabelText(msg("applications-capture-step")), "Email the recruiter");
    await user.type(dialog().getByLabelText(msg("applications-capture-due")), "2026-12-18");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-step-add") }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.addStep).toHaveBeenCalledExactlyOnceWith(101, { text: "Email the recruiter", due: dueFromDay("2026-12-18") });
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 101, saved: true });
  });

  it("from another screen, finds the role on the board and adds the comment to the one picked", async () => {
    const user = userEvent.setup();
    show("comment", "/statistics/overview");

    const field = await screen.findByRole("searchbox", { name: msg("applications-capture-find") });
    const matches = await screen.findByRole("list", { name: msg("applications-capture-matches") });
    expect(within(matches).getAllByRole("button")).toHaveLength(2);
    await user.type(field, "anthropic");
    expect(within(matches).getAllByRole("button").map((b) => b.textContent)).toEqual(["Principal PM, PaymentsAnthropic"]);
    await user.click(within(matches).getByRole("button", { name: /Principal PM, Payments/ }));

    expect(await roleLine("Principal PM, Payments", "Anthropic")).toBeInTheDocument();
    // Nothing is written until there are words to write.
    const add = dialog().getByRole("button", { name: msg("applications-capture-comment-add") });
    expect(add).toBeDisabled();
    await user.type(dialog().getByLabelText(msg("applications-capture-comment")), "Met Dana at the meetup");
    await user.click(add);

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.addComment).toHaveBeenCalledExactlyOnceWith(202, "Met Dana at the meetup");
    expect(api.job).not.toHaveBeenCalled();
  });

  it("saves a role found on the Radar, and does not offer one already saved", async () => {
    const user = userEvent.setup();
    vi.mocked(api.jobs).mockResolvedValue({
      ...jobListFixture,
      items: [
        { ...jobFixture, id: 301, title: "Group PM, Search", is_favorite: false },
        { ...jobFixture, id: 302, title: "Group PM, Ads", is_favorite: true },
      ],
    });
    show("save", "/");

    expect(await screen.findByText(msg("applications-capture-find-hint"))).toBeInTheDocument();
    expect(api.jobs).not.toHaveBeenCalled();
    await user.type(screen.getByRole("searchbox", { name: msg("applications-capture-find") }), "group pm");
    const matches = await screen.findByRole("list", { name: msg("applications-capture-matches") });
    expect(vi.mocked(api.jobs).mock.lastCall?.[0]).toMatchObject({ q: "group pm" });
    expect(within(matches).getAllByRole("button")).toHaveLength(1);
    await user.click(within(matches).getByRole("button", { name: /Group PM, Search/ }));
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-save") }));

    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.setFavorite).toHaveBeenCalledExactlyOnceWith(301, true);
    expect(savedChanged).toHaveBeenCalledExactlyOnceWith({ jobId: 301, saved: true });
  });

  it("reads past a page of saved roles to find unsaved ones to save", async () => {
    const user = userEvent.setup();
    const saved = Array.from({ length: 50 }, (_, i) => ({ ...jobFixture, id: 400 + i, title: `Saved PM ${i}`, is_favorite: true }));
    vi.mocked(api.jobs)
      .mockResolvedValueOnce({ ...jobListFixture, total: 51, limit: 50, offset: 0, items: saved })
      .mockResolvedValueOnce({ ...jobListFixture, total: 51, limit: 50, offset: 50, items: [{ ...jobFixture, id: 501, title: "Group PM, Maps", is_favorite: false }] });
    show("save", "/");

    await user.type(screen.getByRole("searchbox", { name: msg("applications-capture-find") }), "pm");
    const matches = await screen.findByRole("list", { name: msg("applications-capture-matches") });

    expect(within(matches).getAllByRole("button").map((b) => b.textContent)).toEqual(["Group PM, MapsOpenAI"]);
    expect(vi.mocked(api.jobs).mock.calls.map(([filters]) => filters.offset)).toEqual([0, 50]);
  });

  it("offers Try again when the board cannot be read, and finds the role once it can", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockRejectedValueOnce(new Error("offline"));
    show("comment", "/statistics/overview");

    expect(await screen.findByText(msg("applications-capture-find-failed"))).toBeInTheDocument();
    await user.click(dialog().getByRole("button", { name: msg("common-try-again") }));

    const matches = await screen.findByRole("list", { name: msg("applications-capture-matches") });
    expect(within(matches).getAllByRole("button")).toHaveLength(2);
    expect(api.applications).toHaveBeenCalledTimes(2);
  });

  it("says when the role under the dialog cannot be read, and reads it again on Try again", async () => {
    const user = userEvent.setup();
    vi.mocked(api.job).mockRejectedValueOnce(new Error("offline"));
    show("step", "/company/openai/job/101");

    expect(await screen.findByText(msg("applications-capture-role-failed"))).toBeInTheDocument();
    // No search stands in for the role that could not be read.
    expect(screen.queryByRole("searchbox", { name: msg("applications-capture-find") })).not.toBeInTheDocument();
    await user.click(dialog().getByRole("button", { name: msg("common-try-again") }));

    expect(await roleLine("Staff PM, API", "OpenAI")).toBeInTheDocument();
    expect(api.job).toHaveBeenCalledTimes(2);
  });

  it("over a role that cannot be read, another can still be chosen", async () => {
    const user = userEvent.setup();
    vi.mocked(api.job).mockRejectedValue(new Error("offline"));
    show("comment", "/company/openai/job/101");

    await user.click(await screen.findByRole("button", { name: msg("applications-capture-change") }));

    expect(await screen.findByRole("list", { name: msg("applications-capture-matches") })).toBeInTheDocument();
  });

  it("with nothing in the pipeline, says so rather than that nothing matched", async () => {
    const user = userEvent.setup();
    vi.mocked(api.applications).mockResolvedValue({ applications: [] });
    show("step", "/statistics/overview");

    expect(await screen.findByText(msg("applications-capture-board-empty"))).toBeInTheDocument();
    await user.type(screen.getByRole("searchbox", { name: msg("applications-capture-find") }), "staff");
    expect(screen.getByText(msg("applications-capture-board-empty"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-capture-no-matches"))).not.toBeInTheDocument();
  });

  it("over a role already saved, says so and writes nothing", async () => {
    show("save", "/company/openai/job/101");

    expect(await screen.findByText(msg("applications-capture-saved-already"))).toBeInTheDocument();
    expect(dialog().getByRole("button", { name: msg("applications-capture-save") })).toBeDisabled();
    expect(api.setFavorite).not.toHaveBeenCalled();
  });

  it("keeps the dialog and the words when the write fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.addStep).mockRejectedValue(new Error("offline"));
    show("step", "/company/openai/job/101");

    const words = await screen.findByLabelText(msg("applications-capture-step"));
    await user.type(words, "Send the portfolio");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-step-add") }));

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("applications-capture-failed"));
    expect(onClose).not.toHaveBeenCalled();
    expect(words).toHaveValue("Send the portfolio");
    expect(words).toBeEnabled();
    expect(savedChanged).not.toHaveBeenCalled();

    // Mending the words takes the earlier failure away.
    await user.type(words, " deck");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("holds the words still while the write is on its way", async () => {
    const user = userEvent.setup();
    let land: (value: never) => void = () => undefined;
    vi.mocked(api.addStep).mockReturnValue(new Promise((resolve) => { land = resolve; }));
    show("step", "/company/openai/job/101");

    const words = await screen.findByLabelText(msg("applications-capture-step"));
    await user.type(words, "Send the portfolio");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-step-add") }));

    await waitFor(() => expect(words).toBeDisabled());
    expect(dialog().getByLabelText(msg("applications-capture-due"))).toBeDisabled();
    expect(dialog().getByRole("button", { name: msg("applications-capture-change") })).toBeDisabled();
    // Nor can the dialog go while the write is the draft's only copy.
    expect(dialog().getByRole("button", { name: msg("applications-capture-cancel") })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    land({ step: {} } as never);
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it("over a posting, another role can be chosen instead", async () => {
    const user = userEvent.setup();
    show("step", "/company/openai/job/101");

    await user.click(await screen.findByRole("button", { name: msg("applications-capture-change") }));
    const matches = await screen.findByRole("list", { name: msg("applications-capture-matches") });
    await user.click(within(matches).getByRole("button", { name: /Principal PM, Payments/ }));
    await user.type(dialog().getByLabelText(msg("applications-capture-step")), "Ask about the team");
    await user.click(dialog().getByRole("button", { name: msg("applications-capture-step-add") }));

    await waitFor(() => expect(api.addStep).toHaveBeenCalledExactlyOnceWith(202, { text: "Ask about the team", due: null }));
  });
});

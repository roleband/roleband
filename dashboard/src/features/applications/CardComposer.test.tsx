import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api";
import { useJobActions } from "../../context/JobWorkspace";
import { useMissionActions } from "../../context/MissionState";
import { applicationCardFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui/Toast";
import { ApplicationTile } from "./ApplicationTile";
import { dayKey, dueFromDay, shiftDay } from "./monthGrid";

/* A card's menu writes on the role in sight: Add a next step and Add a
 * comment lead it, and while it is open `n` and `c` choose them. Each opens a
 * composer attached to the card, whose write lands on that card's role. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { addStep: vi.fn(), addComment: vi.fn() },
}));
vi.mock("../../context/JobWorkspace", () => ({ useJobActions: vi.fn() }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: vi.fn() }));

const stripe = applicationCardFixture({ job_id: 311, pursuit_id: 31, stage: "applied", company: "stripe", title: "Staff PM, Payments" });
const figma = applicationCardFixture({ job_id: 422, pursuit_id: 42, stage: "applied", company: "figma", title: "Product Lead" });
const now = new Date();

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useJobActions).mockReturnValue({ savedChanged: vi.fn() } as never);
  vi.mocked(useMissionActions).mockReturnValue({ refreshStats: vi.fn() } as never);
  vi.mocked(api.addStep).mockResolvedValue({ step: {} } as never);
  vi.mocked(api.addComment).mockResolvedValue({ comment: {} } as never);
});

function board() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <input aria-label="Search the board" />
        {[stripe, figma].map((card) => (
          <ApplicationTile key={card.job_id} card={card} now={now} onMove={vi.fn()} onRemove={vi.fn()} />
        ))}
      </ToastProvider>
    </MemoryRouter>,
  );
}

const menuOf = (title: string) => screen.getByRole("button", { name: msg("applications-card-actions", { title }) });

describe("a card's captures", () => {
  it("leads the card's menu with the two captures, above the stages", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    const menu = within(screen.getByRole("dialog", { name: msg("applications-menu-label", { title: "Product Lead" }) }));
    const rows = menu.getAllByRole("button").map((row) => row.textContent);
    // Each key follows its name, so the names start on one edge.
    expect(rows.slice(0, 2)).toEqual([`${msg("applications-menu-add-step")}N`, `${msg("applications-menu-add-comment")}C`]);
    expect(rows[2]).toContain(msg("taxonomy-stage-saved"));
  });

  it("keeps the composer and its words on a press outside, and closes on one with no words", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    const label = msg("applications-composer-comment", { title: "Product Lead" });
    const outside = () => screen.queryByRole("button", { name: msg("ui-close-label", { label }) });
    const words = within(screen.getByRole("dialog", { name: label })).getByLabelText(msg("applications-capture-comment"));
    await user.type(words, "The recruiter prefers mornings");
    expect(outside()).not.toBeInTheDocument();
    await user.click(screen.getByRole("textbox", { name: "Search the board" }));
    expect(screen.getByRole("dialog", { name: label })).toBeInTheDocument();
    expect(words).toHaveValue("The recruiter prefers mornings");

    await user.clear(words);
    await user.click(outside() as HTMLElement);
    expect(screen.queryByRole("dialog", { name: label })).not.toBeInTheDocument();
  });

  it("keeps a step's chosen due date on a press outside, before any words", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    const label = msg("applications-composer-step", { title: "Product Lead" });
    const composer = screen.getByRole("dialog", { name: label });
    const week = within(composer).getByRole("button", { name: msg("applications-capture-due-week") });
    await user.click(week);
    expect(screen.queryByRole("button", { name: msg("ui-close-label", { label }) })).not.toBeInTheDocument();
    await user.click(screen.getByRole("textbox", { name: "Search the board" }));
    expect(screen.getByRole("dialog", { name: label })).toBeInTheDocument();
    expect(week).toHaveAttribute("aria-pressed", "true");
  });

  it("N opens the composer for that card, and Cmd and Enter writes the step on that role", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    const composer = screen.getByRole("dialog", { name: msg("applications-composer-step", { title: "Product Lead" }) });
    const words = within(composer).getByLabelText(msg("applications-capture-step"));
    expect(words).toHaveFocus();
    await user.type(words, "Ask for the written offer");
    await user.click(within(composer).getByRole("button", { name: msg("applications-capture-due-week") }));
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() => expect(api.addStep).toHaveBeenCalledExactlyOnceWith(422, {
      text: "Ask for the written offer", due: dueFromDay(dayKey(shiftDay(new Date(), 7))),
    }));
    await waitFor(() => expect(composer).not.toBeInTheDocument());
    expect(api.addComment).not.toHaveBeenCalled();
    // The keyboard goes back to the card's own menu button.
    expect(menuOf("Product Lead")).toHaveFocus();
  });

  it("C opens the composer for a comment; Enter starts a line and Ctrl and Enter saves", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Staff PM, Payments"));
    await user.keyboard("c");
    const composer = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Staff PM, Payments" }) });
    const words = within(composer).getByLabelText(msg("applications-capture-comment"));
    await user.type(words, "Recruiter called{Enter}Four rounds");
    expect(api.addComment).not.toHaveBeenCalled();
    await user.keyboard("{Control>}{Enter}{/Control}");

    await waitFor(() => expect(api.addComment).toHaveBeenCalledExactlyOnceWith(311, "Recruiter called\nFour rounds"));
    // The title is its own content element inside the toast's sentence.
    await waitFor(() => expect(document.body.textContent).toContain(msg("applications-capture-comment-added", { title: "Staff PM, Payments" })));
  });

  it("after a saved comment, the next composer on the same card opens ready to type", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    const comment = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) });
    await user.type(within(comment).getByLabelText(msg("applications-capture-comment")), "Four rounds");
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    await waitFor(() => expect(comment).not.toBeInTheDocument());

    await user.keyboard("{Enter}");
    await user.keyboard("n");
    const step = screen.getByRole("dialog", { name: msg("applications-composer-step", { title: "Product Lead" }) });
    const words = within(step).getByLabelText(msg("applications-capture-step"));
    expect(words).toBeEnabled();
    expect(words).toHaveFocus();
    await user.keyboard("Email the recruiter{Enter}");
    await waitFor(() => expect(api.addStep).toHaveBeenCalledExactlyOnceWith(422, { text: "Email the recruiter", due: null }));
  });

  it("a letter typed in a field while the menu is open stays in the field", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Product Lead"));
    const search = screen.getByLabelText("Search the board");
    search.focus();
    await user.keyboard("nc2");

    expect(search).toHaveValue("nc2");
    expect(screen.queryByRole("dialog", { name: msg("applications-composer-step", { title: "Product Lead" }) })).toBeNull();
    expect(screen.queryByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) })).toBeNull();
  });

  it("holds the month while the step is written, so no day picked then is left behind", async () => {
    const user = userEvent.setup();
    vi.mocked(api.addStep).mockReturnValue(new Promise(() => {}));
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    await user.type(screen.getByLabelText(msg("applications-capture-step")), "Send the deck");
    await user.click(screen.getByRole("button", { name: msg("applications-capture-due-pick") }));
    const month = document.querySelector(".capture-due-month");
    expect(month).not.toHaveAttribute("inert");
    await user.click(screen.getByLabelText(msg("applications-capture-step")));
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() => expect(api.addStep).toHaveBeenCalledTimes(1));
    expect(document.querySelector(".capture-due-month")).toHaveAttribute("inert");
  });

  it("a step written while the next composer opened leaves that composer and its words alone", async () => {
    const user = userEvent.setup();
    let land: () => void = () => {};
    vi.mocked(api.addStep).mockReturnValue(new Promise((resolve) => { land = () => resolve({ step: {} } as never); }));
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    await user.type(screen.getByLabelText(msg("applications-capture-step")), "Send the deck");
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    await waitFor(() => expect(api.addStep).toHaveBeenCalledTimes(1));
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    const comment = screen.getByLabelText(msg("applications-capture-comment"));
    await user.type(comment, "Met the team");

    land();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(msg("applications-capture-step-added", { title: "Product Lead" })));
    expect(screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) })).toBeInTheDocument();
    expect(comment).toHaveValue("Met the team");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a step that fails after the next composer opened says so in a toast, not on that composer", async () => {
    const user = userEvent.setup();
    let fail: () => void = () => {};
    vi.mocked(api.addStep).mockReturnValue(new Promise((_, reject) => { fail = () => reject(new Error("offline")); }));
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    await user.type(screen.getByLabelText(msg("applications-capture-step")), "Send the deck");
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    await waitFor(() => expect(api.addStep).toHaveBeenCalledTimes(1));
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    const composer = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) });

    fail();
    await waitFor(() => expect(document.body).toHaveTextContent(msg("applications-capture-failed-on", { title: "Product Lead" })));
    expect(within(composer).queryByRole("alert")).toBeNull();
    expect(within(composer).getByLabelText(msg("applications-capture-comment"))).toBeEnabled();
  });

  it("has the words of a step that failed after the next composer opened, to try again", async () => {
    const user = userEvent.setup();
    let fail: () => void = () => {};
    vi.mocked(api.addStep).mockReturnValueOnce(new Promise((_, reject) => { fail = () => reject(new Error("offline")); }));
    board();
    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    await user.type(screen.getByLabelText(msg("applications-capture-step")), "Send the deck");
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    fail();
    await waitFor(() => expect(document.body).toHaveTextContent(msg("applications-capture-failed-on", { title: "Product Lead" })));
    await user.keyboard("{Escape}");

    await user.click(menuOf("Product Lead"));
    await user.keyboard("n");
    expect(screen.getByLabelText(msg("applications-capture-step"))).toHaveValue("Send the deck");
  });

  it("keeps the words when the board leaves under the composer, and Escape drops them", async () => {
    const user = userEvent.setup();
    const first = board();
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    await user.type(screen.getByLabelText(msg("applications-capture-comment")), "Four rounds");
    first.unmount();

    board();
    await user.click(menuOf("Staff PM, Payments"));
    await user.keyboard("c");
    expect(screen.getByLabelText(msg("applications-capture-comment")), "another role's composer").toHaveValue("");
    await user.keyboard("{Escape}");
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    expect(screen.getByLabelText(msg("applications-capture-comment"))).toHaveValue("Four rounds");

    await user.keyboard("{Escape}");
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    expect(screen.getByLabelText(msg("applications-capture-comment"))).toHaveValue("");
  });

  it("says a comment did not save when its board left before the save failed", async () => {
    const user = userEvent.setup();
    let fail: () => void = () => {};
    vi.mocked(api.addComment).mockReturnValueOnce(new Promise((_, reject) => { fail = () => reject(new Error("offline")); }));
    const page = (shown: boolean) => (
      <MemoryRouter>
        <ToastProvider>{shown && <ApplicationTile card={figma} now={now} onMove={vi.fn()} onRemove={vi.fn()} />}</ToastProvider>
      </MemoryRouter>
    );
    const view = render(page(true));
    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    await user.type(screen.getByLabelText(msg("applications-capture-comment")), "Four rounds");
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    view.rerender(page(false));
    fail();

    await waitFor(() => expect(document.body).toHaveTextContent(msg("applications-capture-failed-on", { title: "Product Lead" })));
  });

  it("names the role it writes on, its own card's and no other", async () => {
    const user = userEvent.setup();
    board();

    await user.click(menuOf("Staff PM, Payments"));
    await user.keyboard("n");
    const composer = screen.getByRole("dialog", { name: msg("applications-composer-step", { title: "Staff PM, Payments" }) });
    expect(composer).toHaveTextContent("Staff PM, Payments");
    expect(composer).not.toHaveTextContent("Product Lead");
    await user.keyboard("{Escape}");

    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    const other = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) });
    expect(other).toHaveTextContent("Product Lead");
    expect(other).not.toHaveTextContent("Staff PM, Payments");
  });

  it("N and C choose nothing while no menu is open", async () => {
    const user = userEvent.setup();
    board();

    menuOf("Product Lead").focus();
    await user.keyboard("nc");

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("writes nothing without words, Escape closes, and a failed write keeps the words", async () => {
    const user = userEvent.setup();
    vi.mocked(api.addComment).mockRejectedValueOnce(new Error("offline"));
    board();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    let composer = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) });
    const add = within(composer).getByRole("button", { name: new RegExp(msg("applications-capture-comment-add")) });
    expect(add).toBeDisabled();
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    expect(api.addComment).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    expect(composer).not.toBeInTheDocument();

    await user.click(menuOf("Product Lead"));
    await user.keyboard("c");
    composer = screen.getByRole("dialog", { name: msg("applications-composer-comment", { title: "Product Lead" }) });
    const words = within(composer).getByLabelText(msg("applications-capture-comment"));
    await user.type(words, "Sent the deck");
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    expect(await within(composer).findByRole("alert")).toHaveTextContent(msg("applications-capture-failed"));
    expect(words).toHaveValue("Sent the deck");
  });
});

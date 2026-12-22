import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { applicationCardFixture, applicationDetailFixture, jobDetailFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import PostingWorkspace from "./PostingWorkspace";
import type { WorkspaceProps } from "./Workspace";

/* Two lines can stand above a role's blocks.
 *
 * The posting's own state (closed, or at a company nobody checks any more) is
 * a fact about the posting: it needs no application, survives every stage
 * move, and cannot be put away.
 *
 * What changed on the posting since the person applied is a meeting of the two
 * records, and can be put away. What they put away is one of their view
 * choices, kept in the database, and the read of those choices can answer
 * after the tab first draws: a line put away before stays away, and putting
 * one away keeps every other. */

vi.mock("./Workspace", () => ({ Workspace: () => <p>The role's blocks</p> }));

const CHOICE = "pipeline.crossings-dismissed";
const NOW = new Date("2026-12-04T10:00:00Z");
const REPOSTED_AT = "2026-11-10T09:00:00Z";
const THIS_LINE = `101:reopened:${REPOSTED_AT}`;
const ANOTHER_ROLES_LINE = "102:reopened:2026-11-12T09:00:00Z";

const repostedLine = () => screen.queryByText(msg("applications-crossing-reopened", { days: 9 }));
const closedLine = (ago: string) => screen.queryByText(msg("applications-posting-closed", { ago }));

/** The view-choice server, its read held until `answer` is called. */
function slowServer(held: Record<string, unknown>) {
  const server = fakeViewChoiceServer(held);
  let answer!: () => void;
  server.read.mockImplementationOnce(() => new Promise((resolve) => {
    answer = () => resolve({ choices: held as never });
  }));
  return {
    server,
    answer: () => act(async () => {
      await vi.waitFor(() => expect(server.read).toHaveBeenCalled());
      answer();
    }),
  };
}

/** The tab as the role page mounts it: the posting, and the application it
 *  was opened from. `detail` decides what a crossing is measured against. */
function renderTab(
  job: Partial<Parameters<typeof jobDetailFixture>[0]> = {},
  detail = applicationDetailFixture(),
) {
  const workspace = { detail, now: NOW } as unknown as WorkspaceProps;
  const posting = jobDetailFixture({
    id: 101,
    lifecycle: [{ event_type: "reopened", at: REPOSTED_AT, detail: {} }],
    ...job,
  });
  return render(<PostingWorkspace job={posting} onShowPosting={vi.fn()} {...workspace} />, { wrapper: MemoryRouter });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("a closed posting", () => {
  it("says so with no way to put it away, however the role moves through the pipeline", async () => {
    const { answer } = slowServer({});
    // Moved on to interviewing, and the applied step is not among the stages
    // the role reached: neither is what the line is read from.
    const detail = applicationDetailFixture({
      stages_reached: [{ stage: "saved", at: "2026-10-20T09:00:00Z" }],
    });
    renderTab({ status: "closed", closed_at: "2026-11-25T09:00:00Z" }, detail);
    await answer();

    expect(closedLine("9 days ago")).not.toBeNull();
    expect(screen.queryByRole("button", { name: msg("applications-crossing-dismiss") })).toBeNull();
  });

  it("stands in place of what else changed on the posting", async () => {
    const { answer } = slowServer({});
    renderTab({ status: "closed", closed_at: "2026-11-25T09:00:00Z" });
    await answer();

    expect(closedLine("9 days ago")).not.toBeNull();
    expect(repostedLine(), "a reposting line beside a closing is noise").toBeNull();
  });
});

describe("a role its company took to a new careers page", () => {
  const movedTo = (certain: boolean) => applicationDetailFixture({
    application: applicationCardFixture({ job_id: 101, company: "openai", moved_to: { job_id: 202, certain } }),
  });

  it("opens the new posting instead of reporting a closing", async () => {
    const { answer } = slowServer({});
    renderTab({ status: "closed", closed_at: "2026-11-25T09:00:00Z" }, movedTo(true));
    await answer();

    expect(screen.getByRole("status")).toHaveTextContent(msg("applications-posting-moved"));
    expect(closedLine("9 days ago")).toBeNull();
    expect(screen.getByRole("link", { name: msg("applications-open-moved") }).getAttribute("href")).toContain("202");
  });

  it("says it may have moved when only the title matches, and still offers the page", async () => {
    const { answer } = slowServer({});
    renderTab({ status: "closed", closed_at: "2026-11-25T09:00:00Z" }, movedTo(false));
    await answer();

    expect(screen.getByRole("status")).toHaveTextContent(msg("applications-posting-moved-unsure"));
    expect(screen.getByRole("link", { name: msg("applications-open-moved") })).toBeInTheDocument();
  });
});

describe("a posting nobody checks any more", () => {
  it("says so rather than letting its state read as current", async () => {
    const { answer } = slowServer({});
    renderTab({ status: "open", company_unfollowed: true });
    await answer();

    expect(screen.getByRole("status")).toHaveTextContent(/no longer scanned/);
  });
});

describe("a posting's change since applying", () => {
  it("stays away when it was put away before, also when the read answers after the tab draws", async () => {
    const { answer } = slowServer({ [CHOICE]: [THIS_LINE] });
    renderTab();
    expect(screen.getByText("The role's blocks")).toBeInTheDocument();
    await answer();
    expect(repostedLine(), "a line put away in another session stays away").toBeNull();
  });

  it("is put away alongside every line put away before", async () => {
    const { server, answer } = slowServer({ [CHOICE]: [ANOTHER_ROLES_LINE] });
    renderTab();
    await answer();
    expect(repostedLine()).not.toBeNull();

    await userEvent.click(screen.getByRole("button", { name: msg("applications-crossing-dismiss") }));
    expect(repostedLine()).toBeNull();
    await vi.waitFor(() => expect(server.saved()[CHOICE]).toEqual([ANOTHER_ROLES_LINE, THIS_LINE]));
  });
});

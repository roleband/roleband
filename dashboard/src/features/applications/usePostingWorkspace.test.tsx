import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, type ApplicationDetail, type ApplicationInterview, type ApplicationProposal } from "../../api";
import { applicationDetailFixture } from "../../test/fixtures";
import { ToastProvider } from "../../ui";
import type { PostingApplication } from "./usePostingApplication";
import { usePostingWorkspace } from "./usePostingWorkspace";

vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: () => ({ favVersion: 0 }) }));

/* Answering a proposed change to the rounds: the list shows what the engine
 * answered, whether or not the role's next read gets through. */

const screenRound: ApplicationInterview = {
  id: 31, position: 1, label: "Screen", scheduled_at: "2026-12-02T15:00:00Z", all_day: false, format: null,
  link: null, outcome: null, notes: null, prepared: [], calendar_uid: "interview-31@roleband",
  created_at: "2026-11-20T09:00:00Z", updated_at: "2026-11-20T09:00:00Z",
};
const proposed: ApplicationProposal = {
  id: 7, kind: "round_add", interview_id: null, fields: { label: "Onsite", scheduled_at: "2026-12-09T15:00:00Z", all_day: false },
  reason: null, actor: "calendar", source: "calendar", status: "pending", created_at: "2026-11-21T09:00:00Z", resolved_at: null,
};
const added: ApplicationInterview = {
  ...screenRound, id: 32, position: 2, label: "Onsite", scheduled_at: "2026-12-09T15:00:00Z", calendar_uid: "interview-32@roleband",
};

/** The open role as its page holds it. Every read of the role fails, so
 *  what shows is what the answer itself painted. */
function openRole() {
  let detail: ApplicationDetail = applicationDetailFixture({ interviews: [screenRound], proposals: [proposed] });
  const application = {
    card: detail.application,
    paintDetail: (change: (current: ApplicationDetail) => ApplicationDetail) => { detail = change(detail); },
    rereadRole: vi.fn(async () => undefined),
    writeRole: async (_target: unknown, send: () => Promise<unknown>) => { await send(); },
  } as unknown as PostingApplication;
  const wrapper = ({ children }: { children: ReactNode }) => <ToastProvider>{children}</ToastProvider>;
  const hook = renderHook(() => usePostingWorkspace(application, { showing: false, paintNotes: vi.fn(), startPursuit: vi.fn() }), { wrapper });
  return { hook, application, shown: () => detail };
}

afterEach(() => vi.restoreAllMocks());

describe("answering a proposed round", () => {
  it("shows the round the engine added in place of the proposal, though the next read fails", async () => {
    const accept = vi.spyOn(api, "acceptProposal").mockResolvedValue({ proposal: { ...proposed, status: "accepted" }, interview: added });
    const { hook, application, shown } = openRole();

    act(() => hook.result.current.answerProposal(proposed, "accept"));

    await waitFor(() => expect(shown().proposals).toEqual([]));
    expect(shown().interviews.map((one) => one.label)).toEqual(["Screen", "Onsite"]);
    expect(application.rereadRole).not.toHaveBeenCalled();
    // The engine refuses a proposal that changed since the page showed it.
    expect(accept).toHaveBeenCalledWith(expect.any(Number), proposed.id, proposed.fields);
  });

  it("changes a round in its place when the proposal was a new date", async () => {
    const moved = { ...screenRound, scheduled_at: "2026-12-03T15:00:00Z" };
    const dated = { ...proposed, kind: "round_date" as const, interview_id: screenRound.id };
    vi.spyOn(api, "acceptProposal").mockResolvedValue({ proposal: { ...dated, status: "accepted" }, interview: moved });
    const { hook, shown } = openRole();

    act(() => hook.result.current.answerProposal(dated, "accept"));

    await waitFor(() => expect(shown().proposals).toEqual([]));
    expect(shown().interviews).toEqual([moved]);
  });

  it("sends one answer for two quick presses", async () => {
    let land: (value: Awaited<ReturnType<typeof api.acceptProposal>>) => void = () => undefined;
    const accept = vi.spyOn(api, "acceptProposal").mockImplementation(() => new Promise((resolve) => { land = resolve; }));
    const { hook, shown } = openRole();

    act(() => hook.result.current.answerProposal(proposed, "accept"));
    act(() => hook.result.current.answerProposal(proposed, "accept"));
    act(() => land({ proposal: { ...proposed, status: "accepted" }, interview: added }));

    await waitFor(() => expect(shown().proposals).toEqual([]));
    expect(accept).toHaveBeenCalledTimes(1);
  });

  it("takes a proposal already answered as done: it leaves the list and nothing says it failed", async () => {
    vi.spyOn(api, "acceptProposal").mockRejectedValue(new ApiError("answered", 409, "proposal-answered"));
    const { hook, application, shown } = openRole();

    act(() => hook.result.current.answerProposal(proposed, "accept"));

    await waitFor(() => expect(shown().proposals).toEqual([]));
    expect(shown().interviews).toEqual([screenRound]);
    expect(application.rereadRole).not.toHaveBeenCalled();
  });

  it("keeps the proposal to answer again when the answer fails", async () => {
    vi.spyOn(api, "dismissProposal").mockRejectedValue(new ApiError("unavailable", 503));
    const { hook, application, shown } = openRole();

    act(() => hook.result.current.answerProposal(proposed, "dismiss"));

    await waitFor(() => expect(application.rereadRole).toHaveBeenCalled());
    expect(shown().proposals).toEqual([proposed]);
    expect(shown().interviews).toEqual([screenRound]);
  });
});

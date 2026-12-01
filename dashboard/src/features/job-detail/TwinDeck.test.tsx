import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api";
import type { SystemStatus, TwinDetail } from "../../api";
import { MissionStateProvider } from "../../context/MissionState";
import { SyncStateProvider } from "../../context/SyncState";
import { jobDetailRowFixture, statsFixture, statusFixture, twinProposalFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { setReducedMotion } from "../../test/reducedMotion";
import { TwinDeck } from "./TwinDeck";

vi.mock("../../api", () => ({ api: { twins: vi.fn(), stats: vi.fn(), status: vi.fn() } }));

// Complete as `GET /api/jobs/{id}/twins` sends it: only the direct twin carries its link.
function twinDetail(): TwinDetail {
  return {
    job_id: 1,
    size: 3,
    direct_count: 1,
    members: [
      { job: jobDetailRowFixture({ id: 1, req_id: "A" }), direct: false, link: null },
      {
        job: jobDetailRowFixture({ id: 2, req_id: "B", title: "Staff Security Architect" }),
        direct: true,
        link: twinProposalFixture({ id: 31, job_id: 2, prior_job_id: 1, method: "manual", status: "confirmed", decision: "twin" }),
      },
      { job: jobDetailRowFixture({ id: 3, req_id: "C" }), direct: false, link: null },
    ],
  };
}

describe("TwinDeck", () => {
  beforeEach(() => vi.clearAllMocks());

  it("reveals direct twins and sends the whole pair to Compare", async () => {
    const detail = twinDetail();
    vi.mocked(api.twins).mockResolvedValue(detail);
    const onCompare = vi.fn();
    render(<TwinDeck jobId={1} onOpen={vi.fn()} onCompare={onCompare} />);

    await userEvent.click(await screen.findByRole("button", { name: /Has a related role/ }));
    expect(screen.getByText("Staff Security Architect")).toBeInTheDocument();
    // The member reached only through the group is named with its own req id.
    expect(
      screen.getByText(msg("role-twin-deck-req-2", { title: detail.members[2].job.title, id: "C" })),
    ).toBeInTheDocument();
    expect(screen.getByText(/not directly related/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Compare with related roles" }));
    expect(onCompare).toHaveBeenCalledWith([1, 2]);
  });
});

describe("TwinDeck opening a twin", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.unstubAllGlobals());

  async function openTwinsList(onOpen: () => void) {
    vi.mocked(api.twins).mockResolvedValue(twinDetail());
    render(<TwinDeck jobId={1} onOpen={onOpen} onCompare={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: /Has a related role/ }));
  }

  it("turns the page for a beat before it opens the twin", async () => {
    setReducedMotion(false);
    const onOpen = vi.fn();
    await openTwinsList(onOpen);

    await userEvent.click(screen.getByRole("button", { name: /Staff Security Architect/ }));

    expect(onOpen, "not before the page has turned").not.toHaveBeenCalled();
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith(2, expect.any(String)));
  });

  it("opens the twin at once when the person asked for reduced motion", async () => {
    setReducedMotion(true);
    const onOpen = vi.fn();
    await openTwinsList(onOpen);

    await userEvent.click(screen.getByRole("button", { name: /Staff Security Architect/ }));

    expect(onOpen).toHaveBeenCalledWith(2, expect.any(String));
  });
});

describe("TwinDeck across a source switch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(api.stats).mockResolvedValue(statsFixture);
  });
  afterEach(() => vi.useRealTimers());

  /** The shared status poll as the app runs it: the mount reads one reference
   *  change, the next poll (a minute on) sees a newer one, a source switch. */
  function mountUnderPoll(onOpen = vi.fn()) {
    const answers: SystemStatus[] = [
      { ...statusFixture, reference: { ...statusFixture.reference, last_change_id: 1 } },
      { ...statusFixture, reference: { ...statusFixture.reference, last_change_id: 2 } },
    ];
    let last = answers[0];
    vi.mocked(api.status).mockImplementation(async () => (last = answers.shift() ?? last));
    return render(
      <MemoryRouter>
        <MissionStateProvider>
          <SyncStateProvider>
            <TwinDeck jobId={1} onOpen={onOpen} onCompare={vi.fn()} />
          </SyncStateProvider>
        </MissionStateProvider>
      </MemoryRouter>,
    );
  }

  async function flush() {
    await act(async () => {
      for (let i = 0; i < 10; i += 1) await Promise.resolve();
    });
  }

  it("drops the could-not-look line once the re-read after a switch answers", async () => {
    vi.mocked(api.twins).mockRejectedValueOnce(new Error("engine away")).mockResolvedValue(twinDetail());
    mountUnderPoll();
    await flush();
    expect(screen.getByRole("status")).toHaveTextContent(msg("role-twin-deck-could-not-load-twin-postings"));

    await act(async () => vi.advanceTimersByTime(60_000));
    await flush();
    expect(api.twins).toHaveBeenCalledTimes(2);
    expect(screen.queryByText(msg("role-twin-deck-could-not-load-twin-postings"))).toBeNull();
    expect(screen.getByRole("button", { name: /Has a related role/ })).toBeVisible();
  });

  it("keeps the deck open while a switch re-reads it in place", async () => {
    vi.mocked(api.twins).mockResolvedValue(twinDetail());
    mountUnderPoll();
    await flush();
    act(() => screen.getByRole("button", { name: /Has a related role/ }).click());
    expect(screen.getByText("Staff Security Architect")).toBeVisible();

    await act(async () => vi.advanceTimersByTime(60_000));
    await flush();
    expect(api.twins).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: /Has a related role/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Staff Security Architect")).toBeVisible();
  });
});

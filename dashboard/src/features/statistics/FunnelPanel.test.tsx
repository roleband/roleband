import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api";
import { FUNNEL_STAGES, funnelFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { FunnelPanel } from "./FunnelPanel";

vi.mock("../../api", () => ({
  api: { funnel: vi.fn() },
}));

const ORDER = FUNNEL_STAGES;
const funnel = funnelFixture;

const show = () => render(<MemoryRouter><FunnelPanel /></MemoryRouter>);

const row = (stage: string) => {
  const found = document.querySelector<HTMLTableRowElement>(`tr[data-stage="${stage}"]`);
  if (!found) throw new Error(`no row for ${stage}`);
  return within(found);
};

describe("FunnelPanel", () => {
  beforeEach(() => vi.clearAllMocks());

  it("lists every stage, an empty one included, with what reached it and where it stopped", async () => {
    vi.mocked(api.funnel).mockResolvedValue(funnel(4, {
      saved: { reached: 4, time_in_stage: { median_days: 2, measured: 4 } },
      researching: { reached: 2, time_in_stage: { median_days: 3.5, measured: 2 } },
      applied: { reached: 3, here_now: 1, time_in_stage: { median_days: 9, measured: 2 } },
      interviewing: { reached: 2, here_now: 1, stopped: [{ ending: "rejected", count: 1 }] },
      rejected: { reached: 1, here_now: 1 },
    }));

    show();

    expect(await screen.findByRole("heading", { level: 2 })).toHaveTextContent(
      msg("insights-funnel-applications", { count: 4 }),
    );
    expect(screen.getAllByRole("row").filter((r) => r.dataset.stage)).toHaveLength(ORDER.length);

    // Networking was skipped by every application: it stays, at zero.
    const networking = row("networking");
    expect(networking.getByRole("rowheader")).toHaveTextContent(msg("taxonomy-stage-networking"));
    expect(networking.getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "0", "0", msg("insights-funnel-time-none"), "",
    ]);
    expect(networking.getByRole("img")).toHaveAccessibleName(msg("insights-funnel-reached-share", { share: "0%" }));

    expect(row("researching").getByText(/3\.5/)).toBeInTheDocument();
    expect(row("researching").getByText(msg("insights-funnel-time-over", { count: 2 }))).toBeInTheDocument();
    // Still there: no time until an application leaves.
    expect(row("interviewing").getByText(msg("insights-funnel-time-none"))).toBeInTheDocument();
    expect(row("interviewing").getByRole("listitem")).toHaveTextContent(
      msg("insights-funnel-stopped-item", { ending: msg("taxonomy-stage-rejected"), count: 1 }),
    );
    // An ending has no time in it and nothing ends from it.
    expect(row("rejected").getAllByRole("cell").map((c) => c.textContent)).toEqual(["1", "1", "", ""]);
    expect(screen.getByRole("columnheader", { name: msg("insights-funnel-endings") })).toBeInTheDocument();
  });

  it("splits the applications into open and ended", async () => {
    vi.mocked(api.funnel).mockResolvedValue(funnel(5, {
      saved: { reached: 5, here_now: 1 },
      applied: { reached: 3, here_now: 2 },
      accepted: { reached: 1, here_now: 1 },
      withdrawn: { reached: 1, here_now: 1 },
    }));

    show();

    await screen.findByRole("table");
    const tiles = document.querySelectorAll(".kpi");
    expect([...tiles].map((t) => t.textContent)).toEqual([
      `${msg("insights-funnel-open")}3`, `${msg("insights-funnel-ended")}2`,
    ]);
  });

  it("says the pipeline is empty and leads to the radar instead of drawing zeros", async () => {
    vi.mocked(api.funnel).mockResolvedValue(funnel(0, {}));

    show();

    expect(await screen.findByText(msg("insights-funnel-empty"))).toBeInTheDocument();
    expect(screen.getByRole("link", { name: msg("insights-funnel-open-radar") })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says when the pipeline could not be read", async () => {
    vi.mocked(api.funnel).mockRejectedValue(new Error("offline"));

    show();

    expect(await screen.findByText(msg("insights-funnel-load-failed"))).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useCallback, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type Job } from "../../api";
import type { RowPaint } from "../../patterns/jobs/rowStageMenu";
import { ToastProvider } from "../../ui/Toast";
import { applicationCardFixture, applicationDetailFixture, jobFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import RowStageMenu from "./RowStageMenu";

/* The role page's stage menu on a list row, opened by the row's lit star. A
 * list row carries no pursuit, only the stage the server names for a role on
 * the board, and what the menu changes is painted on the row. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: {
    application: vi.fn(),
    setPursuit: vi.fn(),
    setFavorite: vi.fn(),
  },
}));

const appState = { refreshStats: vi.fn(), savedChanged: vi.fn(), favVersion: 0 };
vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: () => appState, useJobActions: () => appState }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => appState }));

const TITLE = "Head of Partnerships, Northern Europe";
const row = (over: Partial<Job> = {}): Job => ({ ...jobFixture, id: 7, title: TITLE, is_favorite: true, pipeline_stage: "applied", ...over });

/** A list of one row, with the row's star, and the menu as a list opens it. */
function List({ initial, painted }: { initial: Job; painted: (patch: RowPaint) => void }) {
  const [job, setJob] = useState(initial);
  const [star, setStar] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(true);
  const paint = useCallback((_jobId: number, patch: RowPaint) => {
    painted(patch);
    setJob((prev) => ({ ...prev, ...patch }));
  }, [painted]);
  return (
    <ToastProvider>
      <button ref={setStar} type="button" onClick={() => setOpen(true)}>
        {job.is_favorite ? `Saved at ${job.pipeline_stage}` : "Not saved"}
      </button>
      {open && star && <RowStageMenu job={job} anchor={star} onClose={() => setOpen(false)} paint={paint} reread={vi.fn()} />}
    </ToastProvider>
  );
}

const menu = () => screen.findByRole("dialog", { name: msg("applications-stage-menu-label", { title: TITLE }) });

beforeEach(() => {
  vi.mocked(api.application).mockReset().mockResolvedValue(
    applicationDetailFixture({ application: applicationCardFixture({ job_id: 7, title: TITLE, stage: "applied", pursuit_id: 3 }) }),
  );
  vi.mocked(api.setFavorite).mockReset().mockImplementation(async (id, on) => ({ job_id: id, is_favorite: on }));
  vi.mocked(api.setPursuit).mockReset();
});

describe("a saved role's stage menu on a list row", () => {
  it("offers the stages, the endings and Remove from pipeline for a role past Considering", async () => {
    render(<List initial={row()} painted={vi.fn()} />);
    const open = await menu();
    expect(within(open).getByRole("button", { name: /Researching/ })).toBeInTheDocument();
    expect(within(open).getByRole("button", { name: /Withdrawn/ })).toBeInTheDocument();
    expect(within(open).getByRole("button", { name: msg("applications-menu-remove") })).toBeInTheDocument();
  });

  it("takes the role out of the pipeline with nothing refused, and Undo puts it back at Applied", async () => {
    const painted = vi.fn();
    render(<List initial={row()} painted={painted} />);
    await userEvent.click(within(await menu()).getByRole("button", { name: msg("applications-menu-remove") }));

    await waitFor(() => expect(api.setFavorite).toHaveBeenCalledWith(7, false));
    expect(await screen.findByRole("button", { name: "Not saved" })).toBeInTheDocument();
    expect(painted).toHaveBeenLastCalledWith({ is_favorite: false, pipeline_stage: null });
    expect(screen.queryByText(msg("applications-remove-failed", { title: TITLE }))).toBeNull();
    expect(screen.getByText(msg("applications-removed", { title: TITLE }))).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: msg("applications-move-undo") }));
    await waitFor(() => expect(api.setFavorite).toHaveBeenLastCalledWith(7, true, { restore: true }));
    expect(await screen.findByRole("button", { name: "Saved at applied" })).toBeInTheDocument();
  });

  it("says the removal failed and puts the row back as it was", async () => {
    vi.mocked(api.setFavorite).mockRejectedValue(new Error("engine away"));
    render(<List initial={row()} painted={vi.fn()} />);
    await userEvent.click(within(await menu()).getByRole("button", { name: msg("applications-menu-remove") }));
    expect(await screen.findByText(msg("applications-remove-failed", { title: TITLE }))).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Saved at applied" })).toBeInTheDocument();
  });

  it("moves the role from the row and paints the row's stage", async () => {
    vi.mocked(api.setPursuit).mockResolvedValue({} as Awaited<ReturnType<typeof api.setPursuit>>);
    const painted = vi.fn();
    render(<List initial={row({ pipeline_stage: "saved" })} painted={painted} />);
    vi.mocked(api.application).mockResolvedValue(
      applicationDetailFixture({ application: applicationCardFixture({ job_id: 7, title: TITLE, stage: "saved" }) }),
    );
    await userEvent.click(within(await menu()).getByRole("button", { name: /Researching/ }));
    expect(painted).toHaveBeenCalledWith({ pipeline_stage: "researching" });
    await waitFor(() => expect(api.setPursuit).toHaveBeenCalledWith(7, expect.objectContaining({ stage: "researching" })));
    expect(api.setFavorite).not.toHaveBeenCalled();
  });
});

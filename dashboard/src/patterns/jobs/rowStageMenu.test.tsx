import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Job } from "../../api";
import { jobFixture } from "../../test/fixtures";
import { WithRowStageMenu, rowMenuName } from "../../test/rowStageMenu";
import { useRowStageMenu } from "./rowStageMenu";

const TITLE = "Head of Partnerships";
const saved: Job = { ...jobFixture, id: 7, title: TITLE, is_favorite: true, pipeline_stage: "applied" };

function Rows({ rows }: { rows: Job[] }) {
  const stageMenu = useRowStageMenu({ find: (id) => rows.find((r) => r.id === id), paint: vi.fn(), reread: vi.fn() });
  return (
    <>
      {rows.map((job) => (
        <button
          key={job.id}
          type="button"
          aria-label={`Star for ${job.title}`}
          aria-expanded={stageMenu.openFor === job.id}
          onClick={(event) => stageMenu.open(job, event.currentTarget)}
        />
      ))}
      {stageMenu.menu}
    </>
  );
}

describe("useRowStageMenu", () => {
  it("closes the menu when its row leaves the list, so the row comes back closed", async () => {
    const { rerender } = render(<WithRowStageMenu><Rows rows={[saved]} /></WithRowStageMenu>);
    await userEvent.click(screen.getByRole("button", { name: `Star for ${TITLE}` }));
    expect(screen.getByRole("dialog", { name: rowMenuName(TITLE) })).toBeInTheDocument();

    rerender(<WithRowStageMenu><Rows rows={[]} /></WithRowStageMenu>);
    expect(screen.queryByRole("dialog", { name: rowMenuName(TITLE) })).not.toBeInTheDocument();

    rerender(<WithRowStageMenu><Rows rows={[saved]} /></WithRowStageMenu>);
    expect(screen.queryByRole("dialog", { name: rowMenuName(TITLE) })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: `Star for ${TITLE}` })).toHaveAttribute("aria-expanded", "false");
  });

  it("leaves an unsaved star to the list, and opens nothing", async () => {
    render(<WithRowStageMenu><Rows rows={[{ ...saved, is_favorite: false, pipeline_stage: null }]} /></WithRowStageMenu>);
    await userEvent.click(screen.getByRole("button", { name: `Star for ${TITLE}` }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

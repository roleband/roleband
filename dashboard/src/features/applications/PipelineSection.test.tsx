import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationCard } from "../../api";
import { applicationCardFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { PipelineSection } from "./PipelineSection";

/* The role page's Pipeline block says how long the application has stood in
 * its stage in the reader's calendar days: a move made late yesterday is one
 * day old just after midnight, never "Since today". */

const NOW = new Date(2026, 11, 19, 1, 42);

function inThisStage(card: ApplicationCard): string | null {
  render(
    <PipelineSection
      card={card}
      history={{ stages_reached: [], interviews: [] }}
      now={NOW}
      column={null}
      stageOpen={false}
      onStage={vi.fn()}
      stageRef={vi.fn()}
      onPriority={vi.fn()}
    />,
  );
  const term = screen.getAllByRole("term").find((dt) => dt.textContent === msg("applications-fact-days"));
  return term?.nextElementSibling?.textContent ?? null;
}

const applied = (at: Date) => applicationCardFixture({
  job_id: 7, pursuit_id: 70, stage: "applied", stage_since: at.toISOString(), last_activity_at: at.toISOString(),
});

describe("the Pipeline block's days in this stage", () => {
  it("says one day for a move made late yesterday, read just after midnight", () => {
    expect(inThisStage(applied(new Date(2026, 11, 18, 20, 44)))).toBe(msg("applications-fact-days-value", { days: 1 }));
  });

  it("says Since today for a move made after midnight", () => {
    expect(inThisStage(applied(new Date(2026, 11, 19, 0, 30)))).toBe(msg("applications-posting-since-today"));
  });
});

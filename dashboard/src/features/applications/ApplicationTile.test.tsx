import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationCard } from "../../api";
import { daysAgo, weekday } from "../../copy/format";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui/Toast";
import { ApplicationTile } from "./ApplicationTile";

/* An Applied card's lead says what needs the person: a step that is late or
 * close is named with its day, as every other column names its step, so a
 * lateness always has a subject; with nothing pressing it says when the
 * person applied, and that the role has gone quiet once it has. Either way
 * the lead stays two lines. */

// A Thursday morning, just after the reader's midnight.
const NOW = new Date(2026, 11, 17, 0, 20);

// The card's menu carries a composer that writes through the app's contexts;
// the lead under test reads none of them.
vi.mock("../../context/JobWorkspace", () => ({ useJobActions: () => ({ savedChanged: vi.fn() }) }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => ({ refreshStats: vi.fn() }) }));
const on = (day: number, hour = 9) => new Date(2026, 11, day, hour).toISOString();
const STEP = "Follow up with the recruiter if no reply";

function applied(overrides: Partial<ApplicationCard> = {}): ApplicationCard {
  return applicationCardFixture({
    job_id: 7, pursuit_id: 70, stage: "applied", company: "anthropic", title: "Product Manager, Claude Code",
    stage_since: on(16, 20), last_activity_at: on(16, 20), ...overrides,
  });
}

/** The lead's facts as the card shows them, top to bottom. */
function lead(card: ApplicationCard): string[] {
  const { container } = render(
    <MemoryRouter>
      <ToastProvider>
        <ApplicationTile card={card} now={NOW} onMove={vi.fn()} onRemove={vi.fn()} />
      </ToastProvider>
    </MemoryRouter>,
  );
  const facts = container.querySelector(".app-tile-facts");
  return [...(facts?.children ?? [])].map((fact) => fact.textContent ?? "");
}

describe("an Applied card's lead", () => {
  it("names a late step and how late it is, in place of the day applied", () => {
    const card = applied({ steps: [stepFixture({ id: 1, text: STEP, due: on(14) })] });

    expect(lead(card)).toEqual([STEP, msg("applications-card-overdue", { days: 3 })]);
  });

  it("names a step due soon with its day, as the other columns do", () => {
    const card = applied({ steps: [stepFixture({ id: 1, text: STEP, due: on(18) })] });

    expect(lead(card)).toEqual([STEP, msg("applications-posting-due-day", { offset: 1, date: weekday(4) })]);
  });

  it("says when the person applied while the next step is days away, and does not name it", () => {
    const card = applied({ steps: [stepFixture({ id: 1, text: STEP, due: on(24) })] });

    expect(lead(card)).toEqual([msg("applications-card-applied", { ago: daysAgo(1) })]);
  });

  it("counts an application sent late yesterday as yesterday's, not today's", () => {
    expect(lead(applied())).toEqual([msg("applications-card-applied", { ago: daysAgo(1) })]);
    expect(lead(applied({ stage_since: on(17, 0), last_activity_at: on(17, 0) })))
      .toEqual([msg("applications-card-applied", { ago: daysAgo(0) })]);
  });

  it("says the role has gone quiet under the day applied on the fourteenth calendar day without news", () => {
    // Late on Dec 3 is fourteen days back on Dec 17, though under fourteen
    // times 24 hours.
    const card = applied({ stage_since: on(3, 23), last_activity_at: on(3, 23) });

    expect(lead(card)).toEqual([msg("applications-card-applied", { ago: daysAgo(14) }), msg("applications-card-gone-quiet")]);
    expect(lead(applied({ stage_since: on(4, 23), last_activity_at: on(4, 23) })))
      .toEqual([msg("applications-card-applied", { ago: daysAgo(13) })]);
  });

  it("puts a late step ahead of gone quiet: what to do leads", () => {
    const card = applied({
      stage_since: on(1), last_activity_at: on(1), steps: [stepFixture({ id: 1, text: STEP, due: on(10) })],
    });

    expect(lead(card)).toEqual([STEP, msg("applications-card-overdue", { days: 7 })]);
  });
});

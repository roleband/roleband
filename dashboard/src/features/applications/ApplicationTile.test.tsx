import { render, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationCard } from "../../api";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui/Toast";
import { ApplicationTile } from "./ApplicationTile";
import { recordDay } from "./recordDays";

/* A card's last row as the person sees and hears it: glyphs with their days,
 * each said whole to a screen reader, on a card that stays one link. Which
 * signals a card has is cardSignals.test.ts's; when the row fits its words
 * again, and what its tips follow, is SignalRow.test.tsx's; how it fits its
 * column is tests/ux/board-signals.spec.ts's. */

const NOW = new Date(2026, 11, 17, 10, 0);

// The card's menu carries a composer that writes through the app's contexts;
// the row under test reads none of them.
vi.mock("../../context/JobWorkspace", () => ({ useJobActions: () => ({ savedChanged: vi.fn() }) }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => ({ refreshStats: vi.fn() }) }));
const on = (day: number, hour = 9) => new Date(2026, 11, day, hour).toISOString();
const STEP = "Follow up with the recruiter if no reply";

const PRIORITY = msg("applications-card-priority", { level: msg("applications-priority-urgent") });

const card = (overrides: Partial<ApplicationCard> = {}) => applicationCardFixture({
  job_id: 7, pursuit_id: 70, stage: "applied", company: "anthropic", title: "Product Manager, Claude Code",
  stage_since: on(16), last_activity_at: on(16), last_contact_at: on(16), ...overrides,
});

function draw(one: ApplicationCard) {
  const { container } = render(
    <MemoryRouter>
      <ToastProvider>
        <ApplicationTile card={one} now={NOW} onMove={vi.fn()} onRemove={vi.fn()} />
      </ToastProvider>
    </MemoryRouter>,
  );
  const tile = container.querySelector<HTMLElement>(".app-tile")!;
  return { tile, row: tile.querySelector<HTMLElement>(".app-signals") };
}

/** What a screen reader hears of an element: its text, less what is hidden from it. */
function heard(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll('[aria-hidden="true"]').forEach((node) => node.remove());
  return copy.textContent ?? "";
}

describe("a card's row", () => {
  it("is absent from a card with nothing set, and from one whose application is only days old", () => {
    expect(draw(card({ stage: "saved" })).row).toBeNull();
    expect(draw(card()).row, "no age on an Applied card that is not quiet").toBeNull();
  });

  it("stands for a priority or a posting's state alone", () => {
    const { row } = draw(card({ priority: 5, priority_set: true }));
    expect(within(row!).getByRole("img", { name: PRIORITY })).toBeInTheDocument();
    expect(heard(draw(card({ stage: "saved", posting_status: "closed" })).row!)).toBe(msg("applications-card-posting-closed"));
  });

  it.each<[string, Partial<ApplicationCard>, string]>([
    ["closed", { posting_status: "closed" }, "lucide-circle-x"],
    ["moved", { posting_status: "closed", moved_to: { job_id: 9, certain: true } }, "lucide-forward"],
    ["maybe_moved", { posting_status: "closed", moved_to: { job_id: 9, certain: false } }, "lucide-forward"],
    ["unscanned", { company_unfollowed: true }, "lucide-eye-off"],
  ])("draws the glyph of a posting that is %s", (kind, posting, glyph) => {
    const notice = draw(card(posting)).tile.querySelector('[data-signal="notice"]')!;
    expect(notice).toHaveAttribute("data-kind", kind);
    const drawn = notice.querySelectorAll("svg");
    expect(drawn).toHaveLength(1);
    expect(drawn[0]).toHaveClass(glyph);
  });

  it("draws no glyph for a posting that is listed and checked", () => {
    const { row } = draw(card({ steps: [stepFixture({ id: 1, text: STEP, due: on(14) })] }));
    expect(row!.querySelector("svg"), "a step's ring is not an icon").toBeNull();
  });

  it("shows the step's day and not its words, and says both to a screen reader", () => {
    const late = msg("applications-card-overdue", { days: 3 });
    const { row } = draw(card({ steps: [stepFixture({ id: 1, text: STEP, due: on(14) })] }));
    expect(row!.querySelector(".app-signal-day")).toHaveTextContent(late);
    expect(heard(row!)).toBe(msg("applications-card-step-spoken", { step: STEP, when: late }));
  });

  it("puts Gone quiet and its age before the step's ring", () => {
    const { row } = draw(card({ last_contact_at: on(1), steps: [stepFixture({ id: 1, text: STEP, due: null })] }));
    const [quiet, step] = row!.querySelectorAll("[data-signal]");
    expect(quiet).toHaveTextContent(msg("applications-quick-quiet"));
    expect(quiet).toHaveTextContent(msg("applications-card-age", { days: 16 }));
    expect(heard(quiet), "the age is heard in words").toContain(msg("applications-card-last-contact", { date: recordDay(on(1), NOW) }));
    expect(heard(quiet)).not.toContain(msg("applications-card-age", { days: 16 }));
    expect(step).toHaveAttribute("data-signal", "step");
  });

  it("adds no stop for the keyboard and no words to the card's link", () => {
    const { tile } = draw(card({
      stage: "interviewing", posting_status: "closed", priority: 5, priority_set: true,
      steps: [stepFixture({ id: 1, text: STEP, due: on(14) })],
    }));
    expect(tile.querySelectorAll("a, button, [tabindex]"), "the link and the menu").toHaveLength(2);
    expect(within(tile).getByRole("link")).toHaveAccessibleName("Product Manager, Claude Code");
  });
});

describe("an ended card", () => {
  const ended = (overrides: Partial<ApplicationCard> = {}) => card({ stage: "rejected", ended_at_stage: "interviewing", priority: 5, priority_set: true, ...overrides });

  it("keeps its line, with the posting's state at the end of it and never as an alarm", () => {
    const { tile, row } = draw(ended({ posting_status: "closed" }));
    const line = tile.querySelector<HTMLElement>(".app-tile-ended")!;
    expect(row).toBeNull();
    expect(line).toHaveTextContent(msg("applications-card-ended", { ending: msg("taxonomy-stage-rejected"), stage: msg("taxonomy-stage-interviewing") }));
    expect(within(line).getByText(msg("applications-card-posting-closed"))).toBeInTheDocument();
    expect(line.querySelector("[data-urgent]")).toBeNull();
  });

  it("has the line alone while its posting is listed", () => {
    const { tile, row } = draw(ended());
    expect(row).toBeNull();
    expect(tile.querySelector('[data-signal="notice"]')).toBeNull();
  });
});

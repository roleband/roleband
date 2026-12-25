import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApplicationCard } from "../../api";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { SignalRow } from "./SignalRow";

/* A row that stays on the board while its card changes: it fits its words
 * again whenever what it measured may have changed, and a tip never outlives
 * the signal it was opened from. No page is laid out here, so the widths are
 * given: `letter` for each letter drawn, and a glyph of 14. */

const NOW = new Date(2026, 11, 17, 10, 0);
const on = (day: number, month = 11) => new Date(2026, month, day, 9).toISOString();
const ROOM = 150;
let letter: number;
let fonts: EventTarget;

const card = (overrides: Partial<ApplicationCard>) => applicationCardFixture({
  job_id: 7, pursuit_id: 70, stage: "applied", stage_since: on(16), last_activity_at: on(16), ...overrides,
});
const step = (due: string | null) => [stepFixture({ id: 1, text: "Ask the recruiter", due })];
const interview = {
  id: 5, position: 1, calendar_uid: "interview-5@roleband", label: "Panel", scheduled_at: on(18), all_day: true, format: null, link: null,
};

/** The row in its tile, and the same row once a read brings its card changed. */
function draw(first: ApplicationCard) {
  const tile = document.body.appendChild(document.createElement("div"));
  const at = (one: ApplicationCard) => <SignalRow card={one} now={NOW} tile={tile} />;
  const { rerender } = render(at(first), { container: tile });
  return {
    refresh: (one: ApplicationCard) => rerender(at(one)),
    signal: (kind: string) => tile.querySelector<HTMLElement>(`[data-signal="${kind}"]`),
    shown: (kind: string) => tile.querySelector(`[data-signal="${kind}"]`)!.getAttribute("data-shown"),
  };
}

beforeEach(() => {
  letter = 6;
  fonts = new EventTarget();
  Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const seen = this.cloneNode(true) as Element;
    seen.querySelectorAll(".sr-only").forEach((node) => node.remove());
    const width = this.classList.contains("app-signals-start") ? ROOM
      : this.classList.contains("app-signal-glyph") ? 14 : (seen.textContent ?? "").length * letter;
    return new DOMRect(0, 0, width, 20);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "fonts");
  document.body.replaceChildren();
});

describe("a row fits its words again", () => {
  it("when they change on a card that stays", () => {
    const tomorrow = { stage: "interviewing" as const, next_interview: interview };
    const row = draw(card({ ...tomorrow, steps: step(on(21)) }));
    expect(row.shown("step"), "Tomorrow and Mon fit").toBeNull();

    row.refresh(card({ ...tomorrow, steps: step(on(5)) }));
    expect(row.signal("step")).toHaveTextContent(msg("applications-card-overdue", { days: 12 }));
    expect(row.shown("step"), "Tomorrow and 12 days overdue do not").toBe("glyph");
  });

  it("when a font arrives and draws them wider", () => {
    const row = draw(card({ stage: "interviewing", next_interview: interview, steps: step(on(21)) }));
    expect(row.shown("step")).toBeNull();
    letter = 12;
    act(() => { fonts.dispatchEvent(new Event("loadingdone")); });
    expect(row.shown("step")).toBe("glyph");
  });

  it("when the application goes quiet, with no day it was made to count from", () => {
    const undated = { stage_since: null, steps: step(on(2, 12)) };
    const row = draw(card({ ...undated, last_activity_at: on(16) }));
    expect(row.shown("step")).toBeNull();
    letter = 8;
    row.refresh(card({ ...undated, last_activity_at: on(1) }));
    expect(screen.getByText(msg("applications-card-gone-quiet"))).toBeInTheDocument();
    expect(row.shown("step"), "the words of the silence take the room").toBe("glyph");
  });
});

describe("a tip goes with its signal", () => {
  const tip = () => document.querySelector(".ui-tip");
  const priority = { priority: 5, priority_set: true };
  const rest = (signal: HTMLElement) => fireEvent.pointerMove(signal, { clientX: 5, clientY: 5 });

  it.each<[string, string, Partial<ApplicationCard>]>([
    ["step", msg("applications-ws-next"), { steps: step(on(21)) }],
    ["round", msg("applications-facts-interviews"), { next_interview: interview }],
  ])("when a read brings the card without its %s, the row still standing", (kind, title, holds) => {
    const row = draw(card({ stage: "interviewing", ...priority, ...holds }));
    rest(row.signal(kind)!);
    expect(tip()).toHaveTextContent(title);

    row.refresh(card({ stage: "interviewing", ...priority }));
    expect(row.signal(kind)).toBeNull();
    expect(screen.getByRole("img"), "the row stands through its priority").toBeInTheDocument();
    expect(tip()).toBeNull();
  });
});

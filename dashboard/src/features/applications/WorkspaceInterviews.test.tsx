import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationInterview } from "../../api";
import { msg } from "../../test/msg";
import type { PrepItem } from "./roundPrep";
import { Interviews } from "./WorkspaceInterviews";

/* A role's rounds in the Workspace: in the order they were added, whatever
 * their days; a round with no day yet says so in its place and has nothing
 * for a calendar; each round to come ticks its own preparation. */

const DAY = 86_400_000;
const NOW = new Date("2026-11-21T12:00:00Z");
const role = { job_id: 202, company: "stripe", title: "Principal Engineering Manager, Payments" };

const round = (id: number, position: number, label: string, at: Date | null, over: Partial<ApplicationInterview> = {}): ApplicationInterview => ({
  id, position, label, scheduled_at: at ? at.toISOString() : null, all_day: false, format: null, link: null,
  outcome: null, notes: null, prepared: [], calendar_uid: `interview-${id}@roleband`,
  created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z", ...over,
});

const PREP: PrepItem[] = [
  { key: "skill:python", text: "Your work with Python" },
  { key: "pay", text: "Comp band: $180K–$240K" },
  { key: "company", text: "Read up on Stripe", to: "/company/stripe" },
];

function show(interviews: ApplicationInterview[], prep: PrepItem[] = PREP) {
  const onPrepared = vi.fn();
  const onEdit = vi.fn();
  render(
    <MemoryRouter>
      <Interviews interviews={interviews} role={role} now={NOW} prep={prep}
                  onAdd={vi.fn()} onEdit={onEdit} onOutcome={vi.fn()} onPrepared={onPrepared} />
    </MemoryRouter>,
  );
  return { onPrepared, onEdit };
}

const roundRow = (label: string) => screen.getByText(label).closest<HTMLElement>(".app-ws-round")!;
const checklist = (label: string) => within(roundRow(label)).queryByRole("list", { name: msg("applications-round-prep", { label }) });
const tick = (label: string, item: string) =>
  within(checklist(label)!).getByRole("button", { name: msg("applications-round-prep-tick", { item }) });

describe("a role's rounds", () => {
  it("stand in the order they were added, the middle one with no day yet, whatever the others' days", () => {
    // The final round is booked before the screen: it stays third.
    show([
      round(3, 3, "Final", new Date(NOW.getTime() + DAY)),
      round(1, 1, "Screen", new Date(NOW.getTime() + 4 * DAY)),
      round(2, 2, "Technical", null),
    ]);

    const listed = [...document.querySelectorAll<HTMLElement>("ol.app-ws-rounds > li")];
    expect(listed.map((li) => li.querySelector(".app-ws-round-name")!.textContent)).toEqual(["Screen", "Technical", "Final"]);
    expect(listed.map((li) => li.querySelector(".app-ws-round-place")!.textContent)).toEqual([
      msg("applications-round-place", { place: 1 }), msg("applications-round-place", { place: 2 }), msg("applications-round-place", { place: 3 }),
    ]);
    expect(within(roundRow("Technical")).getByText(msg("applications-round-no-date"))).toBeInTheDocument();
  });

  it("offers no calendar file for a round with no day yet, and asks it nothing about how it went", () => {
    show([round(1, 1, "Screen", new Date(NOW.getTime() + DAY)), round(2, 2, "Technical", null)]);
    const calendar = (label: string) => within(roundRow(label))
      .queryByRole("button", { name: msg("applications-interview-calendar-label", { label }) });

    expect(calendar("Screen")).not.toBeNull();
    expect(calendar("Technical")).toBeNull();
    expect(within(roundRow("Technical")).queryByRole("button", { name: msg("applications-ws-ask-outcome") })).toBeNull();
  });
});

describe("a round's preparation", () => {
  it("is a checklist on each round to come, ticked for that round alone", () => {
    show([
      round(1, 1, "Screen", new Date(NOW.getTime() - 2 * DAY), { outcome: "passed", prepared: ["pay"] }),
      round(2, 2, "Technical", null, { prepared: ["skill:python"] }),
      round(3, 3, "Final", new Date(NOW.getTime() + 5 * DAY)),
    ]);

    expect(checklist("Screen"), "a round behind the person is not prepared for again").toBeNull();
    expect(tick("Technical", "Your work with Python")).toHaveAttribute("aria-pressed", "true");
    expect(tick("Technical", "Comp band: $180K–$240K")).toHaveAttribute("aria-pressed", "false");
    expect(tick("Final", "Your work with Python")).toHaveAttribute("aria-pressed", "false");
    expect(within(checklist("Final")!).getByRole("link", { name: "Read up on Stripe" })).toHaveAttribute("href", "/company/stripe");
  });

  it("adds a ticked item to what the round holds and takes an unticked one away, keeping the rest", async () => {
    const technical = round(2, 2, "Technical", null, { prepared: ["skill:python", "skill:go"] });
    const { onPrepared } = show([technical]);

    await userEvent.click(tick("Technical", "Comp band: $180K–$240K"));
    expect(onPrepared).toHaveBeenLastCalledWith(technical, ["skill:python", "skill:go", "pay"]);

    await userEvent.click(tick("Technical", "Your work with Python"));
    expect(onPrepared).toHaveBeenLastCalledWith(technical, ["skill:go"]);
  });

  it("lists no checklist when the role offers nothing to prepare from", () => {
    show([round(2, 2, "Technical", null)], []);
    expect(checklist("Technical")).toBeNull();
    // The notes are still there to start.
    expect(within(roundRow("Technical")).getByRole("button", { name: msg("applications-ws-round-prepare") })).toBeInTheDocument();
  });
});

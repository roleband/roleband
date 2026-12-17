import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationInterview, ApplicationProposal } from "../../api";
import { msg } from "../../test/msg";
import type { PrepItem } from "./roundPrep";
import { interviewWhen } from "./interviewWords";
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

/* Proposed changes to the rounds, over them: each says what it asks and
 * where it came from, and only the person's answer acts on it. */

const proposal = (id: number, over: Partial<ApplicationProposal>): ApplicationProposal => ({
  id, kind: "round_add", interview_id: null, fields: { all_day: false }, reason: null, actor: "agent", source: "mail",
  status: "pending", created_at: "2026-11-20T09:00:00Z", resolved_at: null, ...over,
});

function showProposals(interviews: ApplicationInterview[], proposals: ApplicationProposal[]) {
  const onProposal = vi.fn();
  render(
    <MemoryRouter>
      <Interviews interviews={interviews} proposals={proposals} role={role} now={NOW} prep={[]}
                  onAdd={vi.fn()} onEdit={vi.fn()} onOutcome={vi.fn()} onPrepared={vi.fn()} onProposal={onProposal} />
    </MemoryRouter>,
  );
  return { onProposal };
}

const proposals = () => screen.queryByRole("list", { name: msg("applications-proposals") });

describe("proposed changes to the rounds", () => {
  const thursday = new Date(NOW.getTime() + 2 * DAY);
  const screen1 = round(1, 1, "Screen", new Date(NOW.getTime() + DAY));

  it("say each change, where it came from and why, over the rounds", () => {
    showProposals([screen1], [
      proposal(7, { fields: { label: "Technical", scheduled_at: thursday.toISOString(), all_day: false },
                    reason: "The recruiter asks to meet the team on Thursday." }),
      proposal(8, { kind: "round_date", interview_id: 1, fields: { scheduled_at: thursday.toISOString(), all_day: false },
                    actor: "calendar", source: "calendar" }),
      proposal(9, { kind: "round_cancel", interview_id: 1, fields: { all_day: false } }),
    ]);

    const lines = within(proposals()!).getAllByRole("listitem");
    const when = interviewWhen({ scheduled_at: thursday.toISOString(), all_day: false }, NOW);
    expect(lines.map((li) => li.querySelector(".app-ws-proposal-what")!.textContent)).toEqual([
      msg("applications-proposal-add", { label: "Technical", when }),
      msg("applications-proposal-date", { label: "Screen", when }),
      msg("applications-proposal-cancel", { label: "Screen" }),
    ]);
    expect(within(lines[0]).getByText(msg("applications-proposal-from-mail"))).toBeInTheDocument();
    expect(within(lines[0]).getByText("The recruiter asks to meet the team on Thursday.")).toBeInTheDocument();
    expect(within(lines[1]).getByText(msg("applications-proposal-from-calendar"))).toBeInTheDocument();
    // The proposals come before the rounds they change.
    expect(proposals()!.compareDocumentPosition(document.querySelector("ol.app-ws-rounds")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("a new round with no day yet says so", () => {
    showProposals([], [proposal(7, { fields: { label: "Final", all_day: false } })]);

    expect(screen.getByText(msg("applications-proposal-add", { label: "Final", when: msg("applications-round-no-date") }))).toBeInTheDocument();
  });

  it("show on a role with no round yet, above the way to add one", () => {
    showProposals([], [proposal(7, { fields: { label: "Technical", all_day: false } })]);

    expect(proposals()).toBeInTheDocument();
    expect(document.querySelector("ol.app-ws-rounds")).toBeNull();
    expect(screen.getByRole("button", { name: msg("applications-interview-add") })).toBeInTheDocument();
  });

  it("act only on the person's answer, the one asked", async () => {
    const technical = proposal(7, { fields: { label: "Technical", all_day: false } });
    const cancel = proposal(9, { kind: "round_cancel", interview_id: 1, fields: { all_day: false } });
    const { onProposal } = showProposals([screen1], [technical, cancel]);
    expect(onProposal).not.toHaveBeenCalled();

    const what = msg("applications-proposal-cancel", { label: "Screen" });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-proposal-dismiss-label", { what }) }));
    expect(onProposal).toHaveBeenLastCalledWith(cancel, "dismiss");

    const added = msg("applications-proposal-add", { label: "Technical", when: msg("applications-round-no-date") });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-proposal-accept-label", { what: added }) }));
    expect(onProposal).toHaveBeenLastCalledWith(technical, "accept");
    expect(onProposal).toHaveBeenCalledTimes(2);
  });

  it("are not listed when none waits", () => {
    showProposals([screen1], []);

    expect(proposals()).toBeNull();
  });
});

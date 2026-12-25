import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationInterview, ApplicationProposal } from "../../api";
import { msg } from "../../test/msg";
import type { PrepItem } from "./roundPrep";
import { interviewWhen } from "./interviewWords";
import { Interviews } from "./WorkspaceInterviews";

/* A role's rounds in the Workspace show what is to come: the next round in
 * the sequence leads with its preparation, each later one is a line, and a
 * round behind the person asks how it went until they say. Rounds with an
 * outcome fold under one line and open as their history, the newest first. */

const DAY = 86_400_000;
// Local times, so a round's clock time reads the same in any test zone.
const NOW = new Date(2026, 10, 21, 12, 0);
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

/** A loop part way through: two rounds passed, one cancelled, the reschedule
 *  next, then a system design round and a partner conversation with no day. */
const SCREEN = round(1, 1, "Recruiter screen", new Date(2026, 10, 6, 17, 0), { outcome: "passed", notes: "Comp range shared; they move fast." });
const MANAGER = round(2, 2, "Hiring manager", new Date(2026, 10, 13, 19, 0), { outcome: "passed", notes: "Talked about the migration project." });
const CODING = round(3, 3, "Coding interview", new Date(2026, 10, 16, 16, 0), { outcome: "cancelled", notes: "Interviewer sick, to be rescheduled." });
const RESCHEDULED = round(4, 4, "Coding interview (rescheduled)", new Date(2026, 10, 24, 17, 0), {
  format: "video", link: "https://meet.example.com/abc-defg-hij",
});
const DESIGN = round(5, 5, "System design", new Date(2026, 10, 28, 15, 0), { format: "video" });
const PARTNER = round(6, 6, "Partner conversation", null);
const LOOP = [SCREEN, MANAGER, CODING, RESCHEDULED, DESIGN, PARTNER];

function show(interviews: ApplicationInterview[], prep: PrepItem[] = PREP) {
  const onPrepared = vi.fn();
  const onEdit = vi.fn();
  const onOutcome = vi.fn();
  const view = (rounds: ApplicationInterview[]) => (
    <MemoryRouter>
      <Interviews interviews={rounds} role={role} now={NOW} prep={prep}
                  onAdd={vi.fn()} onEdit={onEdit} onOutcome={onOutcome} onPrepared={onPrepared} />
    </MemoryRouter>
  );
  const { rerender } = render(view(interviews));
  return { onPrepared, onEdit, onOutcome, rerender: (rounds: ApplicationInterview[]) => rerender(view(rounds)) };
}

/** The rounds above the fold, by name, in the order shown. */
const shownRounds = () =>
  [...document.querySelectorAll<HTMLElement>("ol.app-ws-rounds > li")].map((li) => li.querySelector(".app-ws-round-name")!.textContent);
const roundRow = (label: string) => screen.getByText(label).closest<HTMLElement>(".app-ws-round")!;
const checklist = (label: string) => within(roundRow(label)).queryByRole("list", { name: msg("applications-round-prep", { label }) });
const tick = (label: string, item: string) =>
  within(checklist(label)!).getByRole("button", { name: msg("applications-round-prep-tick", { item }) });
const fold = (count: number) => screen.queryByRole("button", { name: msg("applications-ws-interviews-past", { count }) });
/** The opened history's rows, in the order shown. */
const pastRows = () => [...document.querySelectorAll<HTMLElement>("ol.app-ws-past > li")];
const pastNames = () => pastRows().map((li) => li.querySelector(".app-ws-past-name")!.textContent);
const momentOf = (label: string) =>
  pastRows().find((li) => li.querySelector(".app-ws-past-name")!.textContent === label)!.querySelector(".app-ws-past-when")!.textContent!;

describe("what is to come", () => {
  it("leads with the next round and its preparation; each later round is one line with its day and no checklist", () => {
    show(LOOP);

    expect(shownRounds()).toEqual(["Coding interview (rescheduled)", "System design", "Partner conversation"]);
    const next = roundRow("Coding interview (rescheduled)");
    expect(checklist("Coding interview (rescheduled)")).not.toBeNull();
    expect(within(next).getByRole("button", { name: msg("applications-ws-round-prepare") })).toBeInTheDocument();
    expect(within(next).getByRole("link", { name: msg("applications-next-interview-join-label", { label: "Coding interview (rescheduled)" }) }))
      .toHaveAttribute("href", "https://meet.example.com/abc-defg-hij");
    expect(within(next).getByRole("button", { name: msg("applications-interview-calendar-label", { label: "Coding interview (rescheduled)" }) }))
      .toBeInTheDocument();
    expect(next.querySelector(".app-ws-round-when")!.textContent).toBe(
      msg("applications-next-interview-meta", { when: interviewWhen(RESCHEDULED, NOW), format: msg("applications-interview-format-video") }),
    );

    for (const later of ["System design", "Partner conversation"]) {
      expect(checklist(later), `${later} shows no preparation`).toBeNull();
      expect(within(roundRow(later)).queryByRole("button", { name: msg("applications-ws-round-prepare") })).toBeNull();
    }
    expect(roundRow("System design").querySelector(".app-ws-round-when")!.textContent).toBe(
      msg("applications-next-interview-meta", { when: interviewWhen(DESIGN, NOW), format: msg("applications-interview-format-video") }),
    );
    expect(within(roundRow("Partner conversation")).getByText(msg("applications-round-no-date"))).toBeInTheDocument();
  });

  it("follows the sequence the person built, not the dates: a round added later but booked sooner stays behind", () => {
    show([
      round(3, 3, "Final", new Date(NOW.getTime() + DAY)),
      round(1, 1, "Screen", new Date(NOW.getTime() + 4 * DAY)),
      round(2, 2, "Technical", null),
    ]);

    expect(shownRounds()).toEqual(["Screen", "Technical", "Final"]);
    expect(checklist("Screen")).not.toBeNull();
    expect(checklist("Final")).toBeNull();
  });

  it("offers no calendar file for a round with no day yet, and asks it nothing about how it went", () => {
    show([round(1, 1, "Screen", new Date(NOW.getTime() + DAY)), round(2, 2, "Technical", null)]);
    const calendar = (label: string) => within(roundRow(label))
      .queryByRole("button", { name: msg("applications-interview-calendar-label", { label }) });

    expect(calendar("Screen")).not.toBeNull();
    expect(calendar("Technical")).toBeNull();
    expect(within(roundRow("Technical")).queryByRole("button", { name: msg("applications-ws-ask-outcome") })).toBeNull();
  });

  it("names no round by its place in the sequence", () => {
    show(LOOP);
    expect(document.body.textContent).not.toMatch(/Round \d/);
  });
});

describe("a round that is over", () => {
  it("asks how it went above the fold until the person says, then folds away with the others", async () => {
    const asking = { ...CODING, outcome: null };
    const { onOutcome, rerender } = show([SCREEN, MANAGER, asking, RESCHEDULED]);

    expect(shownRounds()).toEqual(["Coding interview", "Coding interview (rescheduled)"]);
    const ask = within(roundRow("Coding interview")).getByRole("button", { name: msg("applications-ws-ask-outcome") });
    expect(checklist("Coding interview"), "a round behind the person is not prepared for again").toBeNull();
    expect(fold(2)).toBeInTheDocument();

    await userEvent.click(ask);
    const outcomes = await screen.findByRole("dialog", { name: msg("applications-upnext-outcome-label", { label: "Coding interview" }) });
    await userEvent.click(within(outcomes).getByRole("button", { name: msg("applications-interview-outcome-cancelled") }));
    expect(onOutcome).toHaveBeenCalledWith(asking, "cancelled");

    rerender([SCREEN, MANAGER, CODING, RESCHEDULED]);
    expect(shownRounds()).toEqual(["Coding interview (rescheduled)"]);
    expect(screen.queryByRole("button", { name: msg("applications-ws-ask-outcome") })).toBeNull();
    expect(fold(2)).toBeNull();
    expect(fold(3)).toBeInTheDocument();
    expect(fold(3), "the question left with its round, so the keyboard carries on from the fold").toHaveFocus();
  });

  it("hands the focus to the fold when a round saved with its outcome from its edit leaves, once its dialog lets go", () => {
    const asking = { ...CODING, outcome: null };
    const { rerender } = show([SCREEN, MANAGER, asking, RESCHEDULED]);
    // The edit's dialog holds the focus while the saved round moves.
    const dialog = document.body.appendChild(document.createElement("input"));
    dialog.focus();
    rerender([SCREEN, MANAGER, CODING, RESCHEDULED]);
    expect(dialog, "an open dialog keeps the focus").toHaveFocus();
    dialog.remove();
    rerender([SCREEN, MANAGER, CODING, RESCHEDULED]);
    expect(fold(3)).toHaveFocus();
  });

  it("hands the focus to the round's edit when its Prepare goes with the notes it was pressed for, once the dialog lets go", async () => {
    const { rerender, onEdit } = show([RESCHEDULED, DESIGN]);
    const edit = () => screen.getByRole("button", { name: msg("applications-interview-edit-label", { label: RESCHEDULED.label }) });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-ws-round-prepare") }));
    expect(onEdit).toHaveBeenCalledWith(RESCHEDULED, "notes");
    const dialog = document.body.appendChild(document.createElement("input"));
    dialog.focus();
    const written = [{ ...RESCHEDULED, notes: "Ask about on-call" }, DESIGN];
    rerender(written);
    expect(dialog, "an open dialog keeps the focus").toHaveFocus();
    dialog.remove();
    rerender(written);
    expect(edit()).toHaveFocus();
  });

  it("takes no focus for notes that arrive on a round whose Prepare was not pressed", () => {
    const { rerender } = show([RESCHEDULED, DESIGN]);
    rerender([{ ...RESCHEDULED, notes: "Ask about on-call" }, DESIGN]);
    expect(document.body).toHaveFocus();
  });

  it("leaves the focus where the person has moved it when a round folds away", () => {
    const asking = { ...CODING, outcome: null };
    const { rerender } = show([SCREEN, MANAGER, asking, RESCHEDULED]);
    const add = screen.getByRole("button", { name: msg("applications-interview-add") });
    add.focus();
    rerender([SCREEN, MANAGER, CODING, RESCHEDULED]);
    expect(add).toHaveFocus();
  });

  it("takes no focus when nothing left the rows above", () => {
    const { rerender } = show([SCREEN, MANAGER, CODING, RESCHEDULED]);
    rerender([SCREEN, MANAGER, CODING, RESCHEDULED, DESIGN]);
    expect(fold(3)).not.toHaveFocus();
  });

  it("with an outcome, is not in the block until the fold opens, and the fold closes again", async () => {
    show(LOOP);

    for (const name of ["Recruiter screen", "Hiring manager", "Coding interview"]) {
      expect(screen.queryByText(name), `${name} is folded away`).toBeNull();
    }
    expect(screen.queryByText("Talked about the migration project.")).toBeNull();
    const line = fold(3)!;
    expect(line).toHaveAttribute("aria-expanded", "false");

    await userEvent.click(line);
    expect(line).toHaveAttribute("aria-expanded", "true");
    expect(pastNames()).toEqual(["Coding interview", "Hiring manager", "Recruiter screen"]);
    expect(screen.getByText("Talked about the migration project.")).toBeInTheDocument();

    await userEvent.click(line);
    expect(screen.queryByText("Hiring manager")).toBeNull();
  });

  it("opens newest first, whatever order the rounds were added in; two at one moment keep the sequence", async () => {
    const sameHour = round(7, 7, "Team lunch", new Date(2026, 10, 13, 19, 0), { outcome: "passed" });
    // Added after the screen but held before it.
    const early = round(8, 8, "Intro call", new Date(2026, 10, 2, 9, 30), { outcome: "passed" });
    show([early, SCREEN, sameHour, MANAGER, CODING].map((one, index) => ({ ...one, position: index + 1 })));

    await userEvent.click(fold(5)!);
    expect(pastNames()).toEqual(["Coding interview", "Team lunch", "Hiring manager", "Recruiter screen", "Intro call"]);
  });

  it("says each round's day and clock time, an all-day round's day and all day, and the year of a round from another year", async () => {
    const onsite = round(7, 7, "Onsite loop", new Date(2026, 10, 18), { outcome: "passed", all_day: true });
    const lastYear = round(8, 8, "Hiring-manager-conversation-with-avery-long-unspaced-title", new Date(2025, 10, 28, 10, 0), { outcome: "not_passed" });
    show([lastYear, SCREEN, MANAGER, CODING, onsite]);

    await userEvent.click(fold(5)!);
    const allDay = msg("applications-next-interview-all-day", { date: "" });
    expect(momentOf("Hiring manager")).toMatch(/\b13\b.*7:00/);
    expect(momentOf("Coding interview")).toMatch(/\b16\b.*4:00/);
    expect(momentOf("Recruiter screen")).toMatch(/\b6\b.*5:00/);
    for (const timed of ["Hiring manager", "Coding interview", "Recruiter screen"]) {
      expect(momentOf(timed)).not.toContain(allDay);
      expect(momentOf(timed), "this year's days carry no year").not.toContain("2026");
    }
    expect(momentOf("Onsite loop")).toMatch(/\b18\b/);
    expect(momentOf("Onsite loop")).toContain(allDay);
    expect(momentOf("Onsite loop")).not.toMatch(/\d:\d\d/);
    expect(momentOf("Hiring-manager-conversation-with-avery-long-unspaced-title")).toMatch(/2025.*10:00/);
  });

  it("shows its outcome as a mark that says it to assistive technology, with no outcome word on the page", async () => {
    const failed = round(7, 7, "Panel", new Date(2026, 10, 19, 11, 0), { outcome: "not_passed" });
    show([SCREEN, MANAGER, CODING, failed, RESCHEDULED]);

    await userEvent.click(fold(4)!);
    const marks = (outcome: string) => screen.getAllByRole("img", { name: outcome });
    const passed = msg("applications-interview-outcome-passed");
    const notPassed = msg("applications-interview-outcome-not-passed");
    const cancelled = msg("applications-interview-outcome-cancelled");
    expect(marks(passed)).toHaveLength(2);
    expect(marks(notPassed)).toHaveLength(1);
    expect(marks(cancelled)).toHaveLength(1);
    // Each mark heads its own round's row.
    const row = (label: string) => pastRows().find((li) => li.textContent!.includes(label))!;
    expect(within(row("Panel")).getByRole("img")).toHaveAccessibleName(notPassed);
    expect(within(row("Coding interview")).getByRole("img")).toHaveAttribute("title", cancelled);
    for (const word of [passed, notPassed, cancelled]) {
      expect(screen.queryByText(word), `"${word}" is not written out`).toBeNull();
    }
  });

  it("opens its edit from its row in the fold", async () => {
    const { onEdit } = show(LOOP);

    await userEvent.click(fold(3)!);
    await userEvent.click(screen.getByRole("button", { name: msg("applications-interview-edit-label", { label: "Hiring manager" }) }));
    expect(onEdit).toHaveBeenCalledWith(MANAGER);
  });

  it("is not folded at all on a first round with nothing behind it", () => {
    show([round(1, 1, "Recruiter screen", new Date(2026, 10, 23, 17, 0))]);

    expect(shownRounds()).toEqual(["Recruiter screen"]);
    expect(document.querySelector(".app-ws-done")).toBeNull();
    expect(screen.getByRole("button", { name: msg("applications-interview-add") })).toBeInTheDocument();
  });

  it("leaves only the add line and the fold when nothing is to come", () => {
    show([SCREEN, MANAGER, CODING, { ...RESCHEDULED, outcome: "passed" }]);

    expect(document.querySelector("ol.app-ws-rounds")).toBeNull();
    expect(screen.getByRole("button", { name: msg("applications-interview-add") })).toBeInTheDocument();
    expect(fold(4)).toBeInTheDocument();
  });
});

describe("a round's preparation", () => {
  it("is the next round's checklist, ticked for that round", () => {
    show([
      round(1, 1, "Screen", new Date(NOW.getTime() - 2 * DAY), { outcome: "passed", prepared: ["pay"] }),
      round(2, 2, "Technical", null, { prepared: ["skill:python"] }),
      round(3, 3, "Final", new Date(NOW.getTime() + 5 * DAY)),
    ]);

    expect(tick("Technical", "Your work with Python")).toHaveAttribute("aria-pressed", "true");
    expect(tick("Technical", "Comp band: $180K–$240K")).toHaveAttribute("aria-pressed", "false");
    const reading = within(checklist("Technical")!).getByRole("link", { name: "Read up on Stripe" });
    expect(reading).toHaveAttribute("href", "/company/stripe");
    expect(reading, "the workspace stays open beside what is read").toHaveAttribute("target", "_blank");
    expect(checklist("Final")).toBeNull();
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

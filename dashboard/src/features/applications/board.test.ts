import { describe, expect, it } from "vitest";
import type { ApplicationCard } from "../../api";
import { STAGES } from "../../copy/vocabulary";
import { applicationCardFixture as card, stepFixture } from "../../test/fixtures";
import { COLUMNS, byStage, dayOffset, daysInStage, daysOverdue, daysSince, dueOf, dueState, lullOf, movedCard, needsNextStep, owesNothing, sortColumn, withStep, withoutStep } from "./board";

/* The board's rules as the spec states them: ten stages in seven columns,
 * one due field that is the sooner of two dates, three due states, a stale
 * threshold per stage, and a column order of urgent first, then latest
 * activity. Each rule carries the case a plausible wrong version gets wrong. */

const NOW = new Date("2026-11-04T12:00:00Z");
const hours = (n: number) => new Date(NOW.getTime() + n * 3_600_000).toISOString();
const days = (n: number) => hours(n * 24);

describe("the columns", () => {
  it("place every stage but Networking in exactly one column, in the taxonomy's order", () => {
    const placed = COLUMNS.flatMap((column) => column.stages);
    expect(placed).toEqual(STAGES.filter((stage) => stage !== "networking"));
    expect(COLUMNS.map((column) => column.id)).toEqual([
      "saved", "researching", "applied", "interviewing", "offer", "decided", "closed",
    ]);
  });

  it("show a Networking card in Researching, keeping its own stage", () => {
    const groups = byStage([card({ job_id: 1, stage: "networking" }), card({ job_id: 2, stage: "researching" })], NOW);
    expect(groups.get("researching")!.map((c) => c.job_id).sort()).toEqual([1, 2]);
    expect(groups.get("researching")!.find((c) => c.job_id === 1)!.stage).toBe("networking");
    expect(groups.has("networking")).toBe(false);
  });

  it("split the endings by who decided: the person's in Decided, the company's in Closed", () => {
    expect(COLUMNS.find((column) => column.id === "decided")!.stages).toEqual(["accepted", "declined", "withdrawn"]);
    expect(COLUMNS.find((column) => column.id === "closed")!.stages).toEqual(["rejected", "role_closed"]);
  });

  it("keep a card whose stage has no cards beside it in its own stage, and leave other stages empty", () => {
    const groups = byStage([card({ job_id: 1, stage: "applied" })], NOW);
    expect(groups.get("applied")!.map((c) => c.job_id)).toEqual([1]);
    expect(groups.get("saved")).toEqual([]);
    expect(groups.size).toBe(STAGES.length - 1);
  });
});

describe("the due field", () => {
  it("is the sooner of the next interview and the next step", () => {
    const interviewFirst = card({
      next_action_due: days(3),
      next_interview: { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Hiring manager", scheduled_at: days(1), all_day: false, format: "video", link: null },
    });
    expect(dueOf(interviewFirst)).toMatchObject({ kind: "interview" });
    const stepFirst = card({
      next_action_due: days(1),
      next_interview: { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Hiring manager", scheduled_at: days(3), all_day: false, format: null, link: null },
    });
    expect(dueOf(stepFirst)).toMatchObject({ kind: "step" });
    expect(dueOf(card())).toBeNull();
  });

  it("holds an all-day interview open until its day ends: the next local midnight", () => {
    const allDay = (on: Date) => dueOf(card({
      next_interview: { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Onsite", scheduled_at: on.toISOString(), all_day: true, format: "onsite", link: null },
    }))!;
    expect(allDay(new Date(2026, 10, 4)).at).toEqual(new Date(2026, 10, 5));

    // A day the reader's clock changes on is 23 or 25 hours long, and still
    // ends at the next midnight. In a zone with no clock change, none is found
    // and the plain day above is the whole case.
    const changes = Array.from({ length: 365 }, (_, i) => new Date(2026, 0, 1 + i))
      .filter((day) => new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime() - day.getTime() !== 86_400_000);
    for (const change of changes) {
      const next = new Date(change.getFullYear(), change.getMonth(), change.getDate() + 1);
      expect(allDay(change).at, change.toDateString()).toEqual(next);
    }
  });

  it("is overdue once a step's day has passed, but an interview that started is never overdue", () => {
    const step = dueOf(card({ next_action_due: days(-1) }))!;
    expect(dueState(step, NOW)).toBe("overdue");
    const interview = dueOf(card({
      next_interview: { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Screen", scheduled_at: hours(-1), all_day: false, format: "phone", link: null },
    }))!;
    expect(dueState(interview, NOW)).toBe("soon");
  });

  it("turns urgent within two calendar days, and not before", () => {
    expect(dueState(dueOf(card({ next_action_due: hours(47) }))!, NOW)).toBe("soon");
    expect(dueState(dueOf(card({ next_action_due: days(3) }))!, NOW)).toBe("set");
  });

  describe("by the reader's calendar days, as the day headings count them", () => {
    // Early morning: a step due late two days ago is two days back on the
    // calendar, though fewer than 48 hours have passed.
    const morning = new Date(2026, 10, 4, 9, 0);
    const at = (day: number, hour: number, minute = 0) => new Date(2026, 10, day, hour, minute).toISOString();

    it("count a step due late two days ago as two days overdue, not one", () => {
      const step = dueOf(card({ next_action_due: at(2, 23, 59) }))!;
      expect(dueState(step, morning)).toBe("overdue");
      expect(daysOverdue(step, morning)).toBe(2);
    });

    it("count yesterday as one day overdue whatever the hour", () => {
      const step = dueOf(card({ next_action_due: at(3, 23, 59) }))!;
      expect(daysOverdue(step, morning)).toBe(1);
      expect(daysOverdue(dueOf(card({ next_action_due: at(3, 0, 1) }))!, new Date(2026, 10, 4, 23, 30))).toBe(1);
    });

    it("leave a step whose time today has passed on today, not overdue", () => {
      expect(dueState(dueOf(card({ next_action_due: at(4, 8) }))!, new Date(2026, 10, 4, 14, 0))).toBe("soon");
    });

    it("read tomorrow's last minute as urgent and the day after next's as set only past two days", () => {
      expect(dueState(dueOf(card({ next_action_due: at(6, 23, 59) }))!, morning)).toBe("soon");
      expect(dueState(dueOf(card({ next_action_due: at(7, 0, 1) }))!, morning)).toBe("set");
    });
  });
});

describe("a card's steps after a local change", () => {
  const steps = [
    stepFixture({ id: 11, text: "Email Sam", due: days(1) }),
    stepFixture({ id: 12, text: "Send portfolio", due: days(3) }),
    stepFixture({ id: 13, text: "Read the blog", due: null }),
  ];
  const base = card({ steps });

  it("re-sorts an edited step into the server's order and derives the next step from it", () => {
    const moved = withStep(base, { ...steps[1], text: "Send portfolio now", due: days(0) });
    expect(moved.steps.map((step) => step.id)).toEqual([12, 11, 13]);
    expect([moved.next_action, moved.next_action_due]).toEqual(["Send portfolio now", days(0)]);
  });

  it("puts a step that loses its day after the dated ones, ordered by id among the undated", () => {
    const undated = withStep(base, { ...steps[0], due: null });
    expect(undated.steps.map((step) => step.id)).toEqual([12, 11, 13]);
    expect(undated.next_action).toBe("Send portfolio");
  });

  it("inserts a step the card does not hold yet", () => {
    const added = withStep(base, stepFixture({ id: 99, text: "Call Pat", due: days(2) }));
    expect(added.steps.map((step) => step.id)).toEqual([11, 99, 12, 13]);
    expect(added.next_action).toBe("Email Sam");
  });

  it("agrees with withoutStep about the mirror: the soonest of what is left", () => {
    expect(withoutStep(base, 11)).toMatchObject({ next_action: "Send portfolio", next_action_due: days(3) });
    expect(withoutStep(card({ steps: [steps[0]] }), 11)).toMatchObject({ steps: [], next_action: null, next_action_due: null });
  });
});

describe("an ending that owes nothing", () => {
  it("is every ending but an accepted offer, which still has signing and a start date", () => {
    for (const stage of ["declined", "withdrawn", "rejected", "role_closed"] as const) expect(owesNothing(card({ stage })), stage).toBe(true);
    for (const stage of ["saved", "applied", "offer", "accepted"] as const) expect(owesNothing(card({ stage })), stage).toBe(false);
  });

  it("asks only a moving role past Considering for a next step: an ending, accepted included, is asked for none", () => {
    expect(needsNextStep(card({ stage: "applied" }))).toBe(true);
    expect(needsNextStep(card({ stage: "applied", next_action: "Chase" }))).toBe(false);
    expect(needsNextStep(card({ stage: "accepted" }))).toBe(false);
    expect(needsNextStep(card({ stage: "rejected" }))).toBe(false);
  });

  it("counts a round waiting for its day as the role's next step", () => {
    const waiting = { id: 7, position: 2, label: "Technical", scheduled_at: null, all_day: false, format: null, link: null, calendar_uid: "interview-7@roleband" };
    expect(needsNextStep(card({ stage: "interviewing" }))).toBe(true);
    expect(needsNextStep(card({ stage: "interviewing", unscheduled_round: waiting }))).toBe(false);
  });
});

describe("a column's order", () => {
  it("puts overdue and soon-due cards first, soonest first, then the latest activity", () => {
    const sorted = sortColumn([
      card({ job_id: 1, last_activity_at: hours(-1) }),
      card({ job_id: 2, next_action_due: hours(30), last_activity_at: days(-10) }),
      card({ job_id: 3, next_action_due: days(-2), last_activity_at: days(-9) }),
      card({ job_id: 4, last_activity_at: days(-5) }),
    ], NOW);
    expect(sorted.map((c) => c.job_id)).toEqual([3, 2, 1, 4]);
  });

  it("does not lift a card whose due date is weeks away above fresher activity", () => {
    const sorted = sortColumn([
      card({ job_id: 1, next_action_due: days(20), last_activity_at: days(-8) }),
      card({ job_id: 2, last_activity_at: hours(-2) }),
    ], NOW);
    expect(sorted.map((c) => c.job_id)).toEqual([2, 1]);
  });
});

describe("a role gone quiet", () => {
  const quiet = (overrides: Partial<ApplicationCard>, now = NOW) => lullOf(card(overrides), now);
  const booked = { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Panel", all_day: false, format: null, link: null };

  it("is one whose company has not been in touch for its stage's days, and not a day before", () => {
    expect(quiet({ stage: "applied", last_contact_at: days(-14) })).toEqual({ kind: "quiet", since: days(-14), days: 14 });
    expect(quiet({ stage: "applied", last_contact_at: days(-13) })).toBeNull();
    expect(quiet({ stage: "interviewing", last_contact_at: days(-7) })).toMatchObject({ kind: "quiet", days: 7 });
    expect(quiet({ stage: "interviewing", last_contact_at: days(-6) })).toBeNull();
  });

  it("counts calendar days, not elapsed hours", () => {
    const now = new Date(2026, 11, 17, 0, 20);
    // Late on Dec 3: fourteen calendar days back, under fourteen times 24 hours.
    expect(quiet({ stage: "applied", last_contact_at: new Date(2026, 11, 3, 23).toISOString() }, now)?.days).toBe(14);
    expect(quiet({ stage: "applied", last_contact_at: new Date(2026, 11, 4, 0, 10).toISOString() }, now)).toBeNull();
  });

  it("stays quiet through the person's own edits and plans", () => {
    const silent = { stage: "applied" as const, last_contact_at: days(-37) };
    expect(quiet({ ...silent, last_activity_at: hours(-1), priority: 5, priority_set: true })?.days).toBe(37);
    for (const due of [days(9), days(-2), null]) {
      expect(quiet({ ...silent, next_action: "Check the posting is still up", next_action_due: due })?.days, String(due)).toBe(37);
    }
  });

  it("is not one with a round booked or waiting for its outcome, but is one whose round has no day", () => {
    const silent = { stage: "interviewing" as const, last_contact_at: days(-13) };
    expect(quiet({ ...silent, next_interview: { ...booked, scheduled_at: days(5) } })).toBeNull();
    expect(quiet({ ...silent, awaiting_outcome: { ...booked, scheduled_at: days(-1) } })).toBeNull();
    expect(quiet({ ...silent, unscheduled_round: { ...booked, scheduled_at: null } })?.days).toBe(13);
  });
});

describe("a stalled role", () => {
  const stalled = (overrides: Partial<ApplicationCard>) => lullOf(card(overrides), NOW);

  it("is one the person has not touched for its stage's days, and not a day before", () => {
    expect(stalled({ stage: "researching", last_activity_at: days(-14) })).toEqual({ kind: "stalled", since: days(-14), days: 14 });
    expect(stalled({ stage: "researching", last_activity_at: days(-13) })).toBeNull();
    expect(stalled({ stage: "networking", last_activity_at: days(-14) })?.kind).toBe("stalled");
    expect(stalled({ stage: "offer", last_activity_at: days(-3) })).toMatchObject({ kind: "stalled", days: 3 });
    expect(stalled({ stage: "offer", last_activity_at: days(-2) })).toBeNull();
  });

  it("moves again with any edit, whenever the company was last in touch", () => {
    expect(stalled({ stage: "researching", last_contact_at: days(-40), last_activity_at: days(-1) })).toBeNull();
  });

  it("is not one with a day set to go on, and is one whose day has passed or was never given", () => {
    const left = { stage: "researching" as const, last_activity_at: days(-19), next_action: "Tailor your CV" };
    expect(stalled({ ...left, next_action_due: days(4) })).toBeNull();
    expect(stalled({ ...left, next_action_due: NOW.toISOString() }), "today is still ahead").toBeNull();
    expect(stalled({ ...left, next_action_due: days(-3) })?.days).toBe(19);
    expect(stalled({ ...left, next_action_due: null })?.days).toBe(19);
    // The soonest step is late, and the one behind it is planned.
    const late = stepFixture({ id: 1, text: "Tailor your CV", due: days(-3) });
    const planned = stepFixture({ id: 2, text: "Ask Sam for a word", due: days(1) });
    expect(stalled({ ...left, steps: [late, planned] })).toBeNull();
    expect(stalled({ ...left, steps: [late, stepFixture({ ...planned, due: days(-1) })] })?.days).toBe(19);
  });
});

it("a role in Considering or ended is neither quiet nor stalled", () => {
  for (const stage of ["saved", "accepted", "declined", "withdrawn", "rejected", "role_closed"] as const) {
    expect(lullOf(card({ stage, last_activity_at: days(-200), last_contact_at: days(-200) }), NOW), stage).toBeNull();
  }
});

describe("a move's paint", () => {
  const at = "2026-11-10T12:00:00Z";

  it("names the stage an ending was reached from, as the server does", () => {
    const moved = movedCard(card({ stage: "applied", stage_since: "2026-11-01T09:00:00Z" }), "rejected", at);
    expect(moved).toMatchObject({ stage: "rejected", ended_at_stage: "applied", stage_since: at, last_activity_at: at, last_contact_at: at });
  });

  it("keeps that stage from one ending to another, and drops it once the card moves again", () => {
    const declined = card({ stage: "declined", ended_at_stage: "offer" });
    expect(movedCard(declined, "accepted", at).ended_at_stage).toBe("offer");
    expect(movedCard(declined, "offer", at).ended_at_stage).toBeNull();
    expect(movedCard(card({ stage: "saved" }), "applied", at).ended_at_stage).toBeNull();
  });
});

/** The days in 2026 on which the reader's clock changes: 23 or 25 hours
 *  long. None in a zone with no clock change, where the plain cases are the
 *  whole test. */
const clockChanges = Array.from({ length: 365 }, (_, i) => new Date(2026, 0, 1 + i))
  .filter((day) => new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime() - day.getTime() !== 86_400_000);

describe("days in stage, as the card and the Pipeline block say them", () => {
  it("counts the day of the move as 0, from its first minute to its last", () => {
    const evening = new Date(2026, 11, 18, 23, 50);
    expect(daysInStage(card({ stage: "applied", stage_since: new Date(2026, 11, 18, 0, 5).toISOString() }), evening)).toBe(0);
  });

  it("counts calendar days in the reader's zone: late yesterday is one day, whatever the hours", () => {
    const justAfterMidnight = new Date(2026, 11, 19, 1, 42);
    const lateYesterday = new Date(2026, 11, 18, 20, 44).toISOString();
    expect(daysInStage(card({ stage: "applied", stage_since: lateYesterday }), justAfterMidnight)).toBe(1);
    // Just before midnight two days back is two days, though barely 24 hours ago.
    expect(daysInStage(card({ stage: "applied", stage_since: new Date(2026, 11, 17, 23, 59).toISOString() }), new Date(2026, 11, 19, 0, 1)))
      .toBe(2);
    expect(daysInStage(card({ stage: "applied", stage_since: new Date(2026, 11, 7, 9).toISOString() }), justAfterMidnight)).toBe(12);
  });

  it("counts one day across a night the clock changes, and whole days across a week holding one", () => {
    for (const change of clockChanges) {
      const y = change.getFullYear();
      const m = change.getMonth();
      const d = change.getDate();
      const since = new Date(y, m, d, 0, 10).toISOString();
      expect(daysInStage(card({ stage: "applied", stage_since: since }), new Date(y, m, d + 1, 0, 5)), change.toDateString()).toBe(1);
      expect(daysInStage(card({ stage: "applied", stage_since: since }), new Date(y, m, d + 7, 0, 5)), change.toDateString()).toBe(7);
      expect(dayOffset(new Date(y, m, d - 3, 23, 30), new Date(y, m, d + 3, 0, 30))).toBe(-6);
    }
  });

  it("never counts below 0 for a move a little ahead of the reader's clock", () => {
    expect(daysSince(hours(1), NOW)).toBe(0);
  });

  it("says nothing when no date says when the stage began", () => {
    expect(daysInStage(card({ stage: "applied", stage_since: null }), NOW)).toBeNull();
  });
});

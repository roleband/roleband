import { describe, expect, it } from "vitest";
import type { ApplicationWeek, WeekDue } from "../../api";
import { dueKind, matchesDue, matchesMove, matchesStill, weekCounts, type WeekFilter } from "./weekFilters";

/* The week's kinds: a move is of the stage it went into, a due row of its
 * kind, a role that waited of none. The counts are the rows of each kind. */

const now = new Date(2026, 11, 14, 10, 30);
/** A step due at `at`, local time, with the server's flag as an instant
 *  comparison sets it. */
const stepAt = (at: Date, id: number): Extract<WeekDue, { kind: "step" }> => ({
  kind: "step", job_id: 1, company: "openai", title: "Staff PM", at: at.toISOString(),
  step_id: id, text: "Follow up", step_kind: null, overdue: at < now,
});
const step = (overdue: boolean, id: number) => stepAt(overdue ? new Date(2026, 11, 12, 9) : new Date(2026, 11, 16, 9), id);
const interview: WeekDue = {
  kind: "interview", job_id: 2, company: "stripe", title: "Principal PM", at: "2026-12-16T15:00:00Z",
  interview_id: 4, text: "Panel", all_day: false,
};
type Move = ApplicationWeek["moved"][number];
const move = (to: Move["to_stage"], company = "openai"): Move => ({
  job_id: 1, company, title: "Staff PM", from_stage: "saved", to_stage: to, at: "2026-12-10T09:00:00Z", actor: "user",
});
const week = (moved: ApplicationWeek["moved"], due: WeekDue[]): ApplicationWeek => ({
  start: "2026-12-08T00:00:00Z", end: "2026-12-15T00:00:00Z", moved, due, entered: [], still: [],
});
const filter = (quick: WeekFilter["quick"], query = ""): WeekFilter => ({ quick, query, mode: "only" });

describe("the week's filters", () => {
  it("calls a step overdue or a next step by its day, and an interview an interview", () => {
    expect([step(true, 1), step(false, 2), interview].map((item) => dueKind(item, now))).toEqual(["overdue", "step", "interview"]);
  });

  it("calls a step overdue by the reader's calendar day, as the board does, not by the instant it fell due", () => {
    const earlierToday = stepAt(new Date(2026, 11, 14, 9), 1);
    expect(earlierToday.overdue, "the server's flag says it has passed").toBe(true);
    expect(dueKind(earlierToday, now), "but its day is today, so it is a next step").toBe("step");
    expect(dueKind(stepAt(new Date(2026, 11, 13, 23, 59), 2), now)).toBe("overdue");
    expect(weekCounts(week([], [earlierToday]), now).due).toEqual([{ id: "step", count: 1 }]);
    expect(matchesDue(earlierToday, filter(["overdue"]), now)).toBe(false);
  });

  it("counts the rows of each kind in the menu's order, leaving out kinds with none unless they are on", () => {
    const counts = weekCounts(week([move("applied"), move("saved"), move("applied")], [step(false, 1), interview]), now, ["offer"]);
    expect(counts.moved).toEqual([
      { id: "saved", count: 1 }, { id: "applied", count: 2 }, { id: "offer", count: 0 },
    ]);
    expect(counts.due).toEqual([{ id: "step", count: 1 }, { id: "interview", count: 1 }]);
    expect(weekCounts(null, now)).toEqual({ moved: [], due: [] });
  });

  it("matches a row of any kind that is on, and a role that waited matches none", () => {
    const on = filter(["applied", "overdue"]);
    expect(matchesMove(move("applied"), on)).toBe(true);
    expect(matchesMove(move("interviewing"), on)).toBe(false);
    expect(matchesDue(step(true, 1), on, now)).toBe(true);
    expect(matchesDue(step(false, 2), on, now)).toBe(false);
    expect(matchesStill({ company: "openai", title: "Staff PM" }, on)).toBe(false);
    expect(matchesStill({ company: "openai", title: "Staff PM" }, filter([]))).toBe(true);
  });

  it("asks the search too, on the company and the title", () => {
    expect(matchesMove(move("applied", "stripe"), filter(["applied"], "stripe"))).toBe(true);
    expect(matchesMove(move("applied", "openai"), filter(["applied"], "stripe"))).toBe(false);
    expect(matchesStill({ company: "linear", title: "Product Lead" }, filter([], "product"))).toBe(true);
  });
});

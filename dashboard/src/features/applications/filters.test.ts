import { describe, expect, it } from "vitest";
import { applicationCardFixture } from "../../test/fixtures";
import type { ApplicationCard } from "../../api";
import { upNext } from "./dueByDay";
import {
  QUICK_FILTERS,
  VIEW_FILTERS,
  matches,
  matchesQuick,
  matchesSearch,
  quickCounts,
  readFilter,
  writeFilter,
  type BoardFilter,
} from "./filters";

/* The quick filters are about work in motion; the search reads the company
 * and the title; the address holds the whole choice and nothing else. */

const NOW = new Date("2026-11-04T12:00:00Z");
const day = (offset: number) => new Date(NOW.getTime() + offset * 86_400_000).toISOString();

describe("a quick filter", () => {
  it("finds an overdue next step, and leaves one due today out", () => {
    expect(matchesQuick(applicationCardFixture({ stage: "applied", next_action: "Chase", next_action_due: day(-2) }), "overdue", NOW)).toBe(true);
    expect(matchesQuick(applicationCardFixture({ stage: "applied", next_action: "Chase", next_action_due: day(0) }), "overdue", NOW)).toBe(false);
  });

  it("finds an overdue next step behind a round that comes before it", () => {
    const round = { id: 9, position: 9, calendar_uid: "interview-9@roleband", label: "Screen", scheduled_at: new Date(NOW.getTime() - 2 * 86_400_000 - 3 * 3_600_000).toISOString(), all_day: false, format: null, link: null };
    const card = applicationCardFixture({ stage: "interviewing", next_action: "Chase", next_action_due: day(-2), next_interview: round });
    expect(matchesQuick(card, "overdue", NOW)).toBe(true);
  });

  it("counts what falls due within seven days, not what is already overdue or further out", () => {
    const due = (at: string) => applicationCardFixture({ stage: "applied", next_action: "Chase", next_action_due: at });
    expect(matchesQuick(due(day(3)), "due_week", NOW)).toBe(true);
    expect(matchesQuick(due(day(-2)), "due_week", NOW)).toBe(false);
    expect(matchesQuick(due(day(12)), "due_week", NOW)).toBe(false);
  });

  it("matches an accepted offer's dated step, as Up next lists it, and no step of an ending that owes nothing", () => {
    const step = (stage: ApplicationCard["stage"], at: string) =>
      applicationCardFixture({ stage, next_action: "Sign the offer", next_action_due: at });
    expect(matchesQuick(step("accepted", day(-2)), "overdue", NOW)).toBe(true);
    expect(matchesQuick(step("accepted", day(3)), "due_week", NOW)).toBe(true);
    for (const stage of ["declined", "withdrawn", "rejected", "role_closed"] as const) {
      expect(matchesQuick(step(stage, day(-2)), "overdue", NOW), stage).toBe(false);
      expect(matchesQuick(step(stage, day(3)), "due_week", NOW), stage).toBe(false);
    }
  });

  it("keeps every row under Up next's Overdue heading when the Overdue filter is turned on", () => {
    const cards = (["applied", "offer", "accepted"] as const).map((stage, index) =>
      applicationCardFixture({ job_id: index + 1, stage, next_action: "Chase", next_action_due: day(-2) }));
    const overdueRows = upNext(cards, NOW).find((group) => group.key === "overdue")!.items.map((item) => item.card.job_id);
    expect(overdueRows).toEqual([1, 2, 3]);
    expect(cards.filter((card) => matchesQuick(card, "overdue", NOW)).map((card) => card.job_id)).toEqual(overdueRows);
  });

  it("finds a card past Considering with nothing next, but not one in Considering", () => {
    expect(matchesQuick(applicationCardFixture({ stage: "applied" }), "needs_next", NOW)).toBe(true);
    expect(matchesQuick(applicationCardFixture({ stage: "saved" }), "needs_next", NOW)).toBe(false);
    expect(matchesQuick(applicationCardFixture({ stage: "applied", next_action: "Chase" }), "needs_next", NOW)).toBe(false);
  });

  it("tells a company gone quiet from a role the person left to stall", () => {
    const found = (overrides: Partial<ApplicationCard>) =>
      (["quiet", "stalled"] as const).filter((quick) => matchesQuick(applicationCardFixture(overrides), quick, NOW));
    const old = { last_activity_at: day(-20), last_contact_at: day(-20) };
    expect(found({ stage: "applied", ...old })).toEqual(["quiet"]);
    expect(found({ stage: "researching", ...old })).toEqual(["stalled"]);
    expect(found({ stage: "applied", ...old, last_contact_at: day(-2) }), "the company wrote").toEqual([]);
    expect(found({ stage: "applied", ...old, last_activity_at: day(0) }), "the person tidied").toEqual(["quiet"]);
    expect(found({ stage: "researching", ...old, last_activity_at: day(0) })).toEqual([]);
  });

  it("finds priority 4 and 5, and a closed posting", () => {
    expect(matchesQuick(applicationCardFixture({ priority: 4, priority_set: true }), "high_priority", NOW)).toBe(true);
    expect(matchesQuick(applicationCardFixture({ priority: 3, priority_set: true }), "high_priority", NOW)).toBe(false);
    // A stored number the person never chose is no priority at all.
    expect(matchesQuick(applicationCardFixture({ priority: 5, priority_set: false }), "high_priority", NOW)).toBe(false);
    expect(matchesQuick(applicationCardFixture({ posting_status: "closed" }), "posting_closed", NOW)).toBe(true);
    expect(matchesQuick(applicationCardFixture({ posting_status: "open" }), "posting_closed", NOW)).toBe(false);
    // Its old page closed because the company left it; the role is up.
    const moved = applicationCardFixture({ posting_status: "closed", moved_to: { job_id: 9, certain: true } });
    expect(matchesQuick(moved, "posting_closed", NOW)).toBe(false);
    // The filter follows the mark the card shows, and this one says "May have moved".
    const maybe = applicationCardFixture({ posting_status: "closed", moved_to: { job_id: 9, certain: false } });
    expect(matchesQuick(maybe, "posting_closed", NOW)).toBe(false);
  });

  it("never matches an application that has ended", () => {
    const ended = applicationCardFixture({ stage: "rejected", priority: 5, priority_set: true, posting_status: "closed", last_activity_at: day(-90), last_contact_at: day(-90) });
    for (const quick of ["high_priority", "posting_closed", "quiet", "stalled", "needs_next"] as const) {
      expect(matchesQuick(ended, quick, NOW)).toBe(false);
    }
  });

  it("treats a Networking card as Researching", () => {
    expect(matchesQuick(applicationCardFixture({ stage: "networking" }), "needs_next", NOW)).toBe(true);
  });
});

describe("the search", () => {
  it("reads the company's name and the title, whatever the case or accents", () => {
    const card = applicationCardFixture({ company: "stripe", title: "Café Platform Lead" });
    expect(matchesSearch(card, "STRIPE")).toBe(true);
    expect(matchesSearch(card, "cafe plat")).toBe(true);
    expect(matchesSearch(card, "openai")).toBe(false);
    expect(matchesSearch(card, "   ")).toBe(true);
  });

  it("must pass with every quick filter that is on", () => {
    const card = applicationCardFixture({ stage: "applied", priority: 5, priority_set: true, company: "stripe" });
    const filter = (over: Partial<BoardFilter>): BoardFilter => ({ quick: [], query: "", mode: "only", ...over });
    expect(matches(card, filter({ quick: ["high_priority", "needs_next"], query: "stripe" }), NOW)).toBe(true);
    expect(matches(card, filter({ quick: ["high_priority", "posting_closed"] }), NOW)).toBe(false);
    expect(matches(card, filter({ quick: ["high_priority"], query: "openai" }), NOW)).toBe(false);
  });
});

describe("the address", () => {
  it("round-trips a filter and keeps every other parameter", () => {
    const filter: BoardFilter = { quick: ["quiet", "overdue"], query: "stripe", mode: "highlight" };
    const params = writeFilter(new URLSearchParams("tab=x"), filter, QUICK_FILTERS);
    expect(params.get("tab")).toBe("x");
    expect(params.get("only")).toBe("overdue,quiet");
    expect(readFilter(params, QUICK_FILTERS)).toEqual({ quick: ["overdue", "quiet"], query: "stripe", mode: "highlight" });
  });

  it("drops what it does not know, and an empty filter leaves no trace", () => {
    expect(readFilter(new URLSearchParams("only=overdue,bogus&show=sideways"), QUICK_FILTERS)).toEqual({ quick: ["overdue"], query: "", mode: "only" });
    expect(writeFilter(new URLSearchParams("only=overdue&q=x&show=highlight"), { quick: [], query: "", mode: "only" }, QUICK_FILTERS).toString()).toBe("");
  });
});

describe("each view's own filters", () => {
  // Every kind of card a view can hold: untouched for months, overdue, due this
  // week, with nothing next, with an interview, high priority, closed.
  const old = { stage_since: day(-90), last_activity_at: day(-90), last_contact_at: day(-90) };
  const kinds = (stage: ApplicationCard["stage"]): ApplicationCard[] => [
    applicationCardFixture({ stage, ...old }),
    applicationCardFixture({ stage, next_action: "Chase", next_action_due: day(-2), ...old }),
    applicationCardFixture({ stage, next_action: "Chase", next_action_due: day(3), ...old }),
    applicationCardFixture({ stage, next_interview: { id: 1, position: 1, calendar_uid: "interview-1@roleband", label: "Screen", scheduled_at: day(2), all_day: false, format: "video", link: null } }),
    applicationCardFixture({ stage, priority: 5, priority_set: true, next_action: "Chase", next_action_due: day(1) }),
    applicationCardFixture({ stage, posting_status: "closed", next_action: "Chase", next_action_due: day(1) }),
  ];
  const matchable = (cards: readonly ApplicationCard[]) =>
    QUICK_FILTERS.filter((quick) => cards.some((card) => matchesQuick(card, quick, NOW)));

  it("the List offers exactly those a role in Considering can match: none goes quiet or stalls, and no next step is owed yet", () => {
    expect(matchable(kinds("saved"))).toEqual(VIEW_FILTERS.list);
    expect(VIEW_FILTERS.list).not.toContain("quiet");
    expect(VIEW_FILTERS.list).not.toContain("stalled");
    expect(VIEW_FILTERS.list).not.toContain("needs_next");
  });

  it("Up next offers exactly those its rows can match: each has a date, so none needs a next step", () => {
    const stages = ["saved", "researching", "applied", "interviewing", "offer"] as const;
    const rows = upNext(stages.flatMap(kinds), NOW).flatMap((d) => d.items.map((item) => item.card));
    expect(matchable(rows)).toEqual(VIEW_FILTERS.up_next);
    expect(VIEW_FILTERS.up_next).not.toContain("needs_next");
  });

  it("the Board offers every one", () => {
    expect(VIEW_FILTERS.board).toEqual(QUICK_FILTERS);
  });

  it("counts only what the view offers, in its order", () => {
    expect(quickCounts(kinds("saved"), NOW, VIEW_FILTERS.list)).toEqual([
      { quick: "overdue", count: 1 },
      { quick: "due_week", count: 4 },
      { quick: "high_priority", count: 1 },
      { quick: "posting_closed", count: 1 },
    ]);
  });

  it("ignores a filter in the address the view does not offer", () => {
    const params = new URLSearchParams("only=quiet,high_priority,needs_next&q=api");
    expect(readFilter(params, VIEW_FILTERS.list)).toEqual({ quick: ["high_priority"], query: "api", mode: "only" });
    expect(readFilter(params, VIEW_FILTERS.board).quick).toEqual(["needs_next", "quiet", "high_priority"]);
  });
});

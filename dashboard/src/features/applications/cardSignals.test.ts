import { describe, expect, it } from "vitest";
import type { ApplicationCard, ApplicationCardInterview } from "../../api";
import { daysAgo, time, weekday } from "../../copy/format";
import type { StageSlug } from "../../copy/vocabulary";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { cardNotice, cardSignals, fitSignals, roundLines, stepLines, type MeasuredSignal, type SignalState } from "./cardSignals";

/* What a Board card's row says for each state of its application, and which
 * signal keeps its words when the row is too narrow for all of them. */

// A Thursday morning.
const NOW = new Date(2026, 11, 17, 10, 0);
const on = (day: number, hour = 9) => new Date(2026, 11, day, hour, 30).toISOString();
const day = (offset: number, of: number) => msg("applications-posting-due-day", { offset, date: weekday(of) });
const timed = (dayWords: string, at: string) => msg("applications-card-day-time", { day: dayWords, time: time(new Date(at)) });

const STEP = "Ask the recruiter";
const step = (due: string | null, text = STEP, id = 1) => stepFixture({ id, text, due });
const round = (label: string, at: string | null, overrides: Partial<ApplicationCardInterview> = {}): ApplicationCardInterview => ({
  id: 5, position: 1, calendar_uid: "interview-5@roleband", label, scheduled_at: at, all_day: false, format: null, link: null, ...overrides,
});
const card = (stage: StageSlug, overrides: Partial<ApplicationCard> = {}): ApplicationCard => applicationCardFixture({
  job_id: 7, pursuit_id: 70, stage, stage_since: on(16), last_activity_at: on(16), ...overrides,
});
const brief = (one: ApplicationCard) => {
  const { round: r, quiet, step: s } = cardSignals(one, NOW);
  return { round: r && [r.state, r.words], quiet: quiet && quiet.days, step: s && [s.state, s.words] };
};
const NOTHING = { round: null, quiet: null, step: null };

describe("the next step on a card", () => {
  it.each(["saved", "researching", "networking", "applied", "interviewing", "offer"] as const)(
    "stands on a card in %s whenever the card has an open step, however far off", (stage) => {
      expect(brief(card(stage, { steps: [step(on(22))] })).step).toEqual(["set", day(5, 1)]);
      expect(brief(card(stage))).toEqual(NOTHING);
    },
  );

  it("says how late it is, the day when it is close, and nothing for a step with no day", () => {
    const at = (due: string | null) => brief(card("researching", { steps: [step(due)] })).step;
    expect(at(on(15))).toEqual(["overdue", msg("applications-card-overdue", { days: 2 })]);
    expect(at(on(17))).toEqual(["soon", day(0, 3)]);
    expect(at(on(19))).toEqual(["soon", day(2, 5)]);
    expect(at(on(20))).toEqual(["set", day(3, 6)]);
    expect(at(null)).toEqual(["none", null]);
  });

  it("is heard with the step's own words", () => {
    const heard = (due: string | null) => cardSignals(card("offer", { steps: [step(due)] }), NOW).step?.spoken;
    expect(heard(on(15))).toBe(msg("applications-card-step-spoken", { step: STEP, when: msg("applications-card-overdue", { days: 2 }) }));
    expect(heard(null)).toBe(msg("applications-upnext-step", { step: STEP }));
  });
});

describe("the round on an Interviewing card", () => {
  const past = round("Screen", on(16));
  const next = round("Panel", on(18, 14));
  const open = round("Final", null);

  it("is the one that waits for its outcome, else the next, else the first without a day", () => {
    const of = (overrides: Partial<ApplicationCard>) => cardSignals(card("interviewing", overrides), NOW).round;
    expect(of({ awaiting_outcome: past, next_interview: next, unscheduled_round: open }))
      .toMatchObject({ state: "ask", words: msg("applications-card-ask-outcome"), spoken: msg("applications-card-round-ask-spoken", { label: "Screen", day: day(-1, 2) }) });
    expect(of({ next_interview: next, unscheduled_round: open }))
      .toMatchObject({ state: "soon", words: day(1, 4), wordsWithHour: timed(day(1, 4), on(18, 14)) });
    expect(of({ unscheduled_round: open })).toMatchObject({ state: "set", words: msg("applications-round-no-date"), wordsWithHour: null });
    expect(of({})).toBeNull();
  });

  it("has no hour when it takes the whole day", () => {
    const { round: signal } = cardSignals(card("interviewing", { next_interview: { ...next, all_day: true } }), NOW);
    expect(signal).toMatchObject({ words: day(1, 4), wordsWithHour: null });
  });

  it("stands beside the next step, and on no card of another stage", () => {
    const facts = { next_interview: next, steps: [step(on(15))] };
    expect(brief(card("interviewing", facts))).toEqual({
      round: ["soon", day(1, 4)], quiet: null, step: ["overdue", msg("applications-card-overdue", { days: 2 })],
    });
    expect(brief(card("offer", facts)).round).toBeNull();
    expect(brief(card("applied", facts)).round).toBeNull();
  });
});

describe("an application gone quiet", () => {
  // Fourteen calendar days back, though under fourteen times 24 hours.
  const silent = { stage_since: on(3, 23), last_activity_at: on(3, 23) };

  it("is said from the fourteenth day without news, with the days since applying", () => {
    expect(cardSignals(card("applied", silent), NOW).quiet).toEqual({ days: 14, applied: msg("applications-card-applied", { ago: daysAgo(14) }) });
    expect(brief(card("applied", { stage_since: on(4, 23), last_activity_at: on(4, 23) }))).toEqual(NOTHING);
  });

  it("counts from the day the person applied, not from the last news", () => {
    expect(brief(card("applied", { stage_since: on(1), last_activity_at: on(3) })).quiet).toBe(16);
    // News since: the application is old and not quiet, and its age is not said.
    expect(brief(card("applied", { stage_since: on(1), last_activity_at: on(12) }))).toEqual(NOTHING);
  });

  it("stands beside a step days away, and gives way to one that is late or close", () => {
    const withStep = (due: string | null) => brief(card("applied", { ...silent, steps: [step(due)] }));
    expect(withStep(on(27))).toMatchObject({ quiet: 14, step: ["set", expect.any(String)] });
    expect(withStep(null)).toEqual({ round: null, quiet: 14, step: ["none", null] });
    expect(withStep(on(15)).quiet).toBeNull();
    expect(withStep(on(19)).quiet).toBeNull();
  });

  it("is said on Applied alone", () => {
    const old = { stage_since: on(1), last_activity_at: "2026-10-01T09:00:00Z" };
    for (const stage of ["saved", "researching", "interviewing", "offer", "rejected"] as const) {
      expect(cardSignals(card(stage, old), NOW).quiet, stage).toBeNull();
    }
  });
});

it("an ended card has no signals, whatever dates it still holds", () => {
  const ended = card("rejected", { ended_at_stage: "interviewing", steps: [step(on(15))], awaiting_outcome: round("Panel", on(16)) });
  expect(brief(ended)).toEqual(NOTHING);
});

describe("the posting's state", () => {
  it("asks something of the person only when it closed before they applied", () => {
    const urgent = (stage: StageSlug) => cardNotice(card(stage, { posting_status: "closed" }))?.urgent;
    expect((["saved", "researching", "networking"] as const).map(urgent)).toEqual([true, true, true]);
    expect((["applied", "interviewing", "offer", "role_closed"] as const).map(urgent)).toEqual([false, false, false, false]);
  });

  it("names a move and a posting nobody checks, neither as urgent, and nothing for a listed one", () => {
    expect(cardNotice(card("saved", { posting_status: "closed", moved_to: { job_id: 9, certain: true } })))
      .toEqual({ kind: "moved", words: msg("applications-card-posting-moved"), urgent: false });
    expect(cardNotice(card("saved", { moved_to: { job_id: 9, certain: false } })))
      .toEqual({ kind: "maybe_moved", words: msg("applications-card-posting-maybe-moved"), urgent: false });
    expect(cardNotice(card("saved", { company_unfollowed: true })))
      .toEqual({ kind: "unscanned", words: msg("jobs-unfollowed-badge"), urgent: false });
    expect(cardNotice(card("saved"))).toBeNull();
  });
});

describe("what a signal opens", () => {
  it("lists every open step with its day, the engine's own in the reader's words", () => {
    const lines = stepLines(card("researching", {
      steps: [step(on(16)), step(on(21), "Read their papers", 2), stepFixture({ id: 3, kind: "tailor_cv", text: "tailor_cv", due: null })],
    }), NOW);
    expect(lines.map(({ words, when, state }) => [words, when, state])).toEqual([
      [STEP, msg("applications-card-overdue", { days: 1 }), "overdue"],
      ["Read their papers", day(4, 0), "set"],
      [msg("applications-step-tailor-cv"), null, "none"],
    ]);
  });

  it("lists the rounds: the one to answer for, the next with how it is held, and the one with no day", () => {
    const lines = roundLines(card("interviewing", {
      awaiting_outcome: round("Screen", on(16), { id: 4 }), next_interview: round("Panel", on(18, 14), { format: "video" }), unscheduled_round: round("Final", null),
    }), NOW);
    expect(lines.map(({ words, when, state }) => [words, when, state])).toEqual([
      ["Screen", msg("applications-card-when-detail", { when: day(-1, 2), detail: msg("applications-card-ask-outcome") }), "ask"],
      ["Panel", msg("applications-card-when-detail", { when: timed(day(1, 4), on(18, 14)), detail: msg("applications-interview-format-video") }), "soon"],
      ["Final", msg("applications-round-no-date"), "set"],
    ]);
  });

  it("lists a round that has begun once, as the one to answer for, though the server also gives it as the next", () => {
    const begun = round("Panel", on(17, 8), { format: "video" });
    const one = card("interviewing", { awaiting_outcome: begun, next_interview: begun });
    const today = day(0, 3);
    expect(roundLines(one, NOW).map(({ words, when, state }) => [words, when, state])).toEqual([
      ["Panel", msg("applications-card-when-detail", { when: today, detail: msg("applications-card-ask-outcome") }), "ask"],
    ]);
    // The card's face and what is heard of it say that one round too, and once.
    expect(cardSignals(one, NOW).round).toMatchObject({
      state: "ask", words: msg("applications-card-ask-outcome"), wordsWithHour: null, spoken: msg("applications-card-round-ask-spoken", { label: "Panel", day: today }),
    });
  });
});

describe("a row too narrow for all its words", () => {
  const signal = (kind: "round" | "step", state: SignalState, words: number, hour = 0): MeasuredSignal => ({ kind, state, glyph: 14, words, hour });
  const fit = (signals: MeasuredSignal[], room: number, quiet = 0) => {
    const shown = fitSignals(signals, { room, gap: 14, quiet });
    return signals.map((one) => shown.get(one));
  };

  it("says everything while it fits", () => {
    expect(fit([signal("round", "soon", 100, 40), signal("step", "soon", 60)], 202)).toEqual(["all", "all"]);
  });

  it("counts a fraction of a pixel as too narrow: the words drawn there would end in dots", () => {
    expect(fit([signal("round", "soon", 100, 40), signal("step", "soon", 60)], 201.75)).toEqual(["day", "all"]);
  });

  it("gives up the hour first, and only then a signal's words", () => {
    const signals = [signal("round", "soon", 100, 40), signal("step", "soon", 60)];
    expect(fit(signals, 201)).toEqual(["day", "all"]);
    expect(fit(signals, 162)).toEqual(["day", "all"]);
    expect(fit(signals, 120)).toEqual(["day", "glyph"]);
  });

  it("brings the hour back once another signal's words have made room for it", () => {
    expect(fit([signal("round", "soon", 100, 40), signal("step", "overdue", 100)], 150)).toEqual(["all", "glyph"]);
  });

  // Each pair in turn: the first keeps its words, the second gives them up.
  it.each<[["round" | "step", SignalState], ["round" | "step", SignalState]]>([
    [["round", "ask"], ["step", "overdue"]],
    [["round", "soon"], ["step", "overdue"]],
    [["step", "overdue"], ["round", "set"]],
    [["step", "soon"], ["round", "set"]],
    [["round", "set"], ["step", "set"]],
  ])("%s speaks longer than %s", (longer, shorter) => {
    const a = signal(...longer, 80);
    const b = signal(...shorter, 80);
    expect(fit([a, b], 130)).toEqual(["all", "glyph"]);
    expect(fit([b, a], 130)).toEqual(["glyph", "all"]);
  });

  it("leaves the last signal its words, to end in dots, however little room there is", () => {
    expect(fit([signal("round", "set", 100, 40)], 30)).toEqual(["day"]);
    expect(fit([signal("round", "set", 60), signal("step", "overdue", 100)], 90)).toEqual(["glyph", "all"]);
  });

  it("keeps Gone quiet ahead of the step's day", () => {
    expect(fit([signal("step", "set", 70)], 190, 90)).toEqual(["all"]);
    expect(fit([signal("step", "set", 70)], 150, 90)).toEqual(["glyph"]);
    // 174 of glyph and words, and the gap between the two that makes it 188.
    expect(fit([signal("step", "set", 70)], 188, 90)).toEqual(["all"]);
    expect(fit([signal("step", "set", 70)], 180, 90)).toEqual(["glyph"]);
  });
});

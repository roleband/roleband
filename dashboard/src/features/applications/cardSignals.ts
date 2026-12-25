/* What a Board card's one-line row holds: the round an Interviewing card
 * waits on, how long the role has been quiet or stalled, the next step, and
 * what became of the posting. Pure functions of the card and a clock, in the reader's words, and
 * the rule for which signal keeps its words when the row is too narrow. The
 * row itself is drawn by SignalRow.tsx. */

import type { ApplicationCard, ApplicationCardInterview } from "../../api";
import { time as formatTime } from "../../copy/format";
import {
  applicationsCardAskOutcome,
  applicationsCardDayTime,
  applicationsCardLastContact,
  applicationsCardLastTouched,
  applicationsCardPostingClosed,
  applicationsCardPostingMaybeMoved,
  applicationsCardPostingMoved,
  applicationsCardRoundAskSpoken,
  applicationsCardRoundSpoken,
  applicationsCardStepSpoken,
  applicationsCardWhenDetail,
  applicationsRoundNoDate,
  applicationsUpnextStep,
} from "../../copy/gen/applications";
import { jobsUnfollowedBadge } from "../../copy/gen/jobs";
import { boardStage, dueOfStep, dueState, isMoving, lullOf, stepDue, type Due, type DueState, type Lull } from "./board";
import { cardDay } from "./dayWords";
import { dueText } from "./DueBadge";
import { FORMAT_LABEL, interviewEnds, isDated } from "./interviewWords";
import { cardNoticeKind, type NoticeKind } from "./postingNotice";
import { recordDay } from "./recordDays";
import { firstStepWords, stepWords } from "./stepWords";

/** How a signal reads: `ask` is a round that waits for its outcome, `none` a
 *  step with no day; the rest are a due date's own states. */
export type SignalState = DueState | "ask" | "none";

export interface CardSignal {
  kind: "round" | "step";
  state: SignalState;
  /** The day the signal falls on, or what it asks. None for a step with no day. */
  words: string | null;
  /** The same with the hour, for a round that has one. */
  wordsWithHour: string | null;
  /** The whole signal in words, for a reader that hears the row. */
  spoken: string;
}

export interface CardSignals {
  round: CardSignal | null;
  /** Set once the role has gone quiet or stalled, with the day it dates from
   *  in words. */
  lull: (Pick<Lull, "kind" | "days"> & { from: string }) | null;
  step: CardSignal | null;
}

/** A line of the tip a signal opens: what it is, and when. */
export interface TipLine {
  key: string;
  words: string;
  /** Its day, then how a round is held or what it asks. */
  when: string | null;
  state: SignalState;
}

type CardRound = ApplicationCardInterview;

const dueOfRound = (round: CardRound & { scheduled_at: string }): Due =>
  ({ kind: "interview", at: interviewEnds(round), on: new Date(round.scheduled_at) });

/** A step's day in words: how late it is, else the day it falls on. */
const stepWhen = (due: Due, now: Date): string =>
  dueState(due, now) === "overdue" ? dueText(due, now) : cardDay(due.on, now);

function roundDay(round: CardRound & { scheduled_at: string }, now: Date) {
  const at = new Date(round.scheduled_at);
  const day = cardDay(at, now);
  return { day, withHour: round.all_day ? null : applicationsCardDayTime({ day, time: formatTime(at) }) };
}

/** The round an Interviewing card leads with: the one that waits for its
 *  outcome, else the next one with a day, else the first without. */
function roundSignal(card: ApplicationCard, now: Date): CardSignal | null {
  const past = card.awaiting_outcome;
  if (past && isDated(past)) {
    return {
      kind: "round",
      state: "ask",
      words: applicationsCardAskOutcome(),
      wordsWithHour: null,
      spoken: applicationsCardRoundAskSpoken({ label: past.label, day: cardDay(new Date(past.scheduled_at), now) }),
    };
  }
  const next = card.next_interview;
  if (next && isDated(next)) {
    const { day, withHour } = roundDay(next, now);
    return {
      kind: "round",
      state: dueState(dueOfRound(next), now),
      words: day,
      wordsWithHour: withHour,
      spoken: applicationsCardRoundSpoken({ label: next.label, when: withHour ?? day }),
    };
  }
  const open = card.unscheduled_round;
  if (!open) return null;
  const words = applicationsRoundNoDate();
  return {
    kind: "round", state: "set", words, wordsWithHour: null,
    spoken: applicationsCardRoundSpoken({ label: open.label, when: words }),
  };
}

function stepSignal(card: ApplicationCard, now: Date): CardSignal | null {
  const step = firstStepWords(card);
  if (!step) return null;
  const due = stepDue(card);
  if (!due) return { kind: "step", state: "none", words: null, wordsWithHour: null, spoken: applicationsUpnextStep({ step }) };
  const when = stepWhen(due, now);
  return {
    kind: "step", state: dueState(due, now), words: when, wordsWithHour: null,
    spoken: applicationsCardStepSpoken({ step, when }),
  };
}

const LULL_FROM: Record<Lull["kind"], typeof applicationsCardLastContact> = {
  quiet: applicationsCardLastContact,
  stalled: applicationsCardLastTouched,
};

/** What a moving card's row says; nothing at all on an ended one. A card says
 *  it has gone quiet or stalled exactly when the filter of that name finds
 *  it, with the days the filter counted. */
export function cardSignals(card: ApplicationCard, now: Date): CardSignals {
  if (!isMoving(card)) return { round: null, lull: null, step: null };
  const lull = lullOf(card, now);
  return {
    round: boardStage(card.stage) === "interviewing" ? roundSignal(card, now) : null,
    lull: lull && { kind: lull.kind, days: lull.days, from: LULL_FROM[lull.kind]({ date: recordDay(lull.since, now) }) },
    step: stepSignal(card, now),
  };
}

const NOTICE_WORDS: Record<NoticeKind, () => string> = {
  closed: applicationsCardPostingClosed,
  moved: applicationsCardPostingMoved,
  maybe_moved: applicationsCardPostingMaybeMoved,
  unscanned: jobsUnfollowedBadge,
};

export interface CardNotice {
  kind: NoticeKind;
  words: string;
  /** The posting closed while the person could still have applied: that asks
   *  something of them. After that it is news. */
  urgent: boolean;
}

export function cardNotice(card: ApplicationCard): CardNotice | null {
  const kind = cardNoticeKind(card);
  if (!kind) return null;
  const stage = boardStage(card.stage);
  return { kind, words: NOTICE_WORDS[kind](), urgent: kind === "closed" && (stage === "saved" || stage === "researching") };
}

/** Every open step with its day, in the order the card holds them. */
export function stepLines(card: ApplicationCard, now: Date): TipLine[] {
  const steps = card.steps.map((step) => ({ key: String(step.id), words: stepWords(step), due: dueOfStep(step) }));
  const next = firstStepWords(card);
  if (steps.length === 0 && next) steps.push({ key: "next", words: next, due: stepDue(card) });
  return steps.map(({ key, words, due }) => ({
    key, words,
    when: due && stepWhen(due, now),
    state: due ? dueState(due, now) : "none",
  }));
}

/** The rounds a card knows of: the one that waits for its outcome, the next
 *  one, and the first without a day. A round that began a few hours ago is
 *  both of the first two, and is listed once, as the one that asks. */
export function roundLines(card: ApplicationCard, now: Date): TipLine[] {
  const lines: TipLine[] = [];
  const { awaiting_outcome: past, next_interview: next, unscheduled_round: open } = card;
  if (past && isDated(past)) {
    lines.push({
      key: "past", words: past.label, state: "ask",
      when: applicationsCardWhenDetail({ when: cardDay(new Date(past.scheduled_at), now), detail: applicationsCardAskOutcome() }),
    });
  }
  if (next && isDated(next) && !(past && isDated(past) && past.id === next.id)) {
    const { day, withHour } = roundDay(next, now);
    const when = withHour ?? day;
    lines.push({
      key: "next", words: next.label, state: dueState(dueOfRound(next), now),
      when: next.format ? applicationsCardWhenDetail({ when, detail: FORMAT_LABEL[next.format]() }) : when,
    });
  }
  if (open) lines.push({ key: "open", words: open.label, when: applicationsRoundNoDate(), state: "set" });
  return lines;
}

/** Who keeps their words longest. A step gives way before a round as close as
 *  it is: its ring still says late or soon by its colour, and a calendar
 *  cannot say "tomorrow" without the word. */
const SPEAKS_LONGEST: readonly (readonly [CardSignal["kind"], SignalState])[] = [
  ["round", "ask"], ["round", "soon"], ["step", "overdue"], ["step", "soon"], ["round", "set"], ["step", "set"], ["step", "none"],
];

type Ranked = Pick<CardSignal, "kind" | "state">;

/** The signals from the most pressing to the least. */
export function byPressing<T extends Ranked>(signals: readonly T[]): T[] {
  const rank = ({ kind, state }: T) => SPEAKS_LONGEST.findIndex((one) => one[0] === kind && one[1] === state);
  return [...signals].sort((a, b) => rank(a) - rank(b));
}

/** What a signal shows of itself: everything, its day without the hour, or
 *  its glyph alone. */
export type Shown = "all" | "day" | "glyph";

/** A signal's widths as drawn whole. `glyph` is what is left of it with no
 *  words; `words` includes `hour`, and both are 0 when it has none. */
export interface MeasuredSignal extends Ranked {
  glyph: number;
  words: number;
  hour: number;
}

/** Fits a row's signals into `room`. The hour goes first, since its day still
 *  reads; then whole signals fall back to their glyph, the least pressing
 *  first; then an hour returns where that made room. The most pressing signal
 *  keeps its words whatever the room, and may end in dots, unless the row
 *  also says the card has gone quiet or stalled (`lull`, its width): those
 *  words stay. */
export function fitSignals<T extends MeasuredSignal>(
  signals: readonly T[],
  { room, gap, lull = 0 }: { room: number; gap: number; lull?: number },
): Map<T, Shown> {
  const shown = new Map<T, Shown>(signals.map((signal) => [signal, "all"]));
  const widthOf = (signal: T) => {
    const as = shown.get(signal);
    return signal.glyph + (as === "glyph" ? 0 : signal.words - (as === "day" ? signal.hour : 0));
  };
  const parts = signals.length + (lull ? 1 : 0);
  const over = () => lull + signals.reduce((sum, signal) => sum + widthOf(signal), 0) + gap * Math.max(0, parts - 1) > room;

  const timed = signals.filter((signal) => signal.hour > 0);
  if (over()) timed.forEach((signal) => shown.set(signal, "day"));
  const speaking = byPressing(signals.filter((signal) => signal.words > 0));
  const keeps = lull ? 0 : 1;
  for (let last = speaking.length - 1; last >= keeps && over(); last -= 1) shown.set(speaking[last], "glyph");
  for (const signal of timed) {
    if (shown.get(signal) !== "day") continue;
    shown.set(signal, "all");
    if (over()) shown.set(signal, "day");
  }
  return shown;
}

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import type { ApplicationCard } from "../../api";
import { Content, Icon, Tip, type IconName } from "../../ui";
import {
  applicationsCardAge,
  applicationsCardPriority,
  applicationsFactsInterviews,
  applicationsQuickQuiet,
  applicationsQuickStalled,
  applicationsWsNext,
} from "../../copy/gen/applications";
import { isMoving, type Lull } from "./board";
import {
  byPressing,
  cardNotice,
  cardSignals,
  fitSignals,
  roundLines,
  stepLines,
  type CardNotice,
  type CardSignal,
  type SignalState,
  type TipLine,
} from "./cardSignals";
import type { NoticeKind } from "./postingNotice";
import { PRIORITY_LABEL, priorityOf } from "./priority";
import { PriorityMark } from "./PriorityMark";
import { endingName } from "./StageLabel";

const NOTICE_ICON: Record<NoticeKind, IconName> = {
  closed: "xCircle",
  moved: "forward",
  maybe_moved: "forward",
  unscanned: "eyeOff",
};

/** The words of the filter that finds the card. */
const LULL_WORDS: Record<Lull["kind"], () => string> = {
  quiet: applicationsQuickQuiet,
  stalled: applicationsQuickStalled,
};

/** How far past its edge a signal still answers the pointer: a ring alone is
 *  a small thing to find. */
const REACH = 4;

/** The signal of `tile` under a point. The card's title link covers the
 *  signals, so a click or a drag that starts on one is the card's own, and
 *  the pointer never enters them: they are found by where they are drawn. */
function signalAt(tile: HTMLElement, x: number, y: number): HTMLElement | null {
  for (const signal of tile.querySelectorAll<HTMLElement>("[data-signal]")) {
    const box = signal.getBoundingClientRect();
    if (x >= box.left - REACH && x <= box.right + REACH && y >= box.top - REACH && y <= box.bottom + REACH) return signal;
  }
  return null;
}

/** The signal the pointer rests on, and a way to put its tip away until the
 *  pointer has left it. A pressed pointer rests on none: it is opening the
 *  card or carrying it. */
function useSignalUnderPointer(tile: HTMLElement | null) {
  const [over, setOver] = useState<HTMLElement | null>(null);
  const dismissed = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!tile) return;
    const move = (event: PointerEvent) => {
      const under = event.pointerType === "touch" || event.buttons ? null : signalAt(tile, event.clientX, event.clientY);
      if (under !== dismissed.current) dismissed.current = null;
      setOver(dismissed.current ? null : under);
    };
    const leave = () => {
      dismissed.current = null;
      setOver(null);
    };
    tile.addEventListener("pointermove", move);
    tile.addEventListener("pointerdown", leave);
    tile.addEventListener("pointerleave", leave);
    return () => {
      tile.removeEventListener("pointermove", move);
      tile.removeEventListener("pointerdown", leave);
      tile.removeEventListener("pointerleave", leave);
    };
  }, [tile]);
  const dismiss = () => {
    dismissed.current = over;
    setOver(null);
  };
  return { over, dismiss };
}

/** Gives each signal of the row as many of its words as the row has room for
 *  (`fitSignals`), again when the row's width or its words change and when a
 *  font arrives. It writes `data-shown` on the drawn signals itself: every
 *  form of the words is in the markup, so a change of width draws nothing
 *  again. `words` names what the row says. */
function useFittedWords(row: RefObject<HTMLElement | null>, words: string) {
  useLayoutEffect(() => {
    const box = row.current;
    if (!box) return;
    let fittedTo = -1;
    const width = (element: Element | null) => element?.getBoundingClientRect().width ?? 0;
    const fit = () => {
      const room = width(box);
      fittedTo = room;
      const drawn = [...box.querySelectorAll<HTMLElement>(".app-signal")];
      const lull = box.querySelector(".app-signal-lull");
      drawn.forEach((signal) => signal.removeAttribute("data-shown"));
      if (!room || (drawn.length < 2 && !lull && !box.querySelector(".app-signal-hour"))) return;
      // Measured whole: no signal shrinks, and both forms of the words stand.
      box.setAttribute("data-measuring", "");
      const measured = drawn.map((signal) => {
        const day = width(signal.querySelector(".app-signal-day"));
        const hour = width(signal.querySelector(".app-signal-hour"));
        const gap = day ? parseFloat(getComputedStyle(signal).columnGap) || 0 : 0;
        return {
          signal,
          kind: signal.dataset.signal as CardSignal["kind"],
          state: signal.dataset.state as SignalState,
          glyph: width(signal.querySelector(".app-signal-glyph")),
          words: day ? gap + (hour || day) : 0,
          hour: hour ? hour - day : 0,
        };
      });
      const gap = parseFloat(getComputedStyle(box).columnGap) || 0;
      const shown = fitSignals(measured, { room, gap, lull: width(lull) });
      box.removeAttribute("data-measuring");
      for (const [{ signal }, as] of shown) if (as !== "all") signal.setAttribute("data-shown", as);
    };
    fit();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => {
      if (width(box) !== fittedTo) fit();
    });
    observer?.observe(box);
    const fonts = document.fonts as FontFaceSet | undefined;
    fonts?.addEventListener?.("loadingdone", fit);
    return () => {
      observer?.disconnect();
      fonts?.removeEventListener?.("loadingdone", fit);
    };
  }, [row, words]);
}

/** A round or a step: its glyph, then its day. `leads` marks the one that
 *  keeps its words to the end, and shortens them last. */
function Signal({ signal, leads }: { signal: CardSignal; leads: boolean }) {
  return (
    <span className="app-signal" data-signal={signal.kind} data-state={signal.state} data-leads={leads || undefined}>
      <span className="sr-only">{signal.spoken}</span>
      <span className="app-signal-glyph" aria-hidden="true">
        {signal.kind === "round" ? <Icon name="calendar" size={14} /> : <span className="app-signal-ring" />}
      </span>
      {signal.words && <span className="app-signal-words app-signal-day" aria-hidden="true">{signal.words}</span>}
      {signal.wordsWithHour && <span className="app-signal-words app-signal-hour" aria-hidden="true">{signal.wordsWithHour}</span>}
    </span>
  );
}

function Notice({ notice }: { notice: CardNotice }) {
  return (
    <span className="app-signal-notice" data-signal="notice" data-kind={notice.kind} data-urgent={notice.urgent || undefined}>
      <Icon name={NOTICE_ICON[notice.kind]} size={14} />
      <span className="sr-only">{notice.words}</span>
    </span>
  );
}

function TipList({ title, lines }: { title: string; lines: readonly TipLine[] }) {
  return (
    <>
      <p className="eyebrow app-signal-tip-title">{title}</p>
      <ul className="app-signal-tip-lines">
        {lines.map((line) => (
          <li key={line.key}>
            <span className="app-signal-tip-words"><Content text={line.words} /></span>
            {line.when && <span className="app-signal-tip-when" data-state={line.state}>{line.when}</span>}
          </li>
        ))}
      </ul>
    </>
  );
}

/** What stands under a card's title. A moving card ends in one row that never
 *  wraps: what waits on the person at its start, what became of the posting
 *  and the priority at its end, and no row with nothing to say. An ended card
 *  names its ending, with the posting's state at the end of that line. The
 *  words behind a glyph are under the pointer, and a screen reader hears them
 *  in place of it. */
export function SignalRow({ card, now, tile }: { card: ApplicationCard; now: Date; tile: HTMLElement | null }) {
  const row = useRef<HTMLSpanElement | null>(null);
  const { over, dismiss } = useSignalUnderPointer(tile);
  const { round, lull, step } = cardSignals(card, now);
  const notice = cardNotice(card);
  const level = priorityOf(card);
  const signals = [round, step].filter((signal) => signal != null);
  const leading = lull ? null : byPressing(signals)[0];
  useFittedWords(row, JSON.stringify([signals, lull]));

  // A read can take a signal off the card while the pointer rests on it: its
  // tip goes with it. A signal that stands always has a line to list.
  const tipOf = (kind: string | undefined) => {
    if (kind === "round") return round && <TipList title={applicationsFactsInterviews()} lines={roundLines(card, now)} />;
    if (kind === "step") return step && <TipList title={applicationsWsNext()} lines={stepLines(card, now)} />;
    return kind === "notice" ? notice?.words : lull?.from;
  };
  const kind = over?.isConnected ? over.dataset.signal : undefined;
  const says = kind && tipOf(kind);
  const tip = over && says && (
    <Tip key={kind} anchor={over} roomy={kind === "round" || kind === "step"} onDismiss={dismiss}>{says}</Tip>
  );

  if (!isMoving(card)) {
    const ending = endingName(card);
    if (!ending && !notice) return null;
    return (
      <>
        <span className="app-tile-ended">
          {notice ? <span className="app-tile-ending">{ending}</span> : ending}
          {notice && <Notice notice={notice} />}
        </span>
        {tip}
      </>
    );
  }
  if (!signals.length && !lull && !notice && level === "none") return null;
  return (
    <>
      <div className="app-signals">
        <span ref={row} className="app-signals-start">
          {round && <Signal signal={round} leads={round === leading} />}
          {/* The words stand before the step's ring, which would otherwise
              read as a step called by them. */}
          {lull && (
            <span className="app-signal-lull" data-signal={lull.kind}>
              {LULL_WORDS[lull.kind]()}
              <span className="app-signal-age" aria-hidden="true">{applicationsCardAge({ days: lull.days })}</span>
              <span className="sr-only"> {lull.from}</span>
            </span>
          )}
          {step && <Signal signal={step} leads={step === leading} />}
        </span>
        {(notice || level !== "none") && (
          <span className="app-signals-end">
            {notice && <Notice notice={notice} />}
            {level !== "none" && <PriorityMark level={level} label={applicationsCardPriority({ level: PRIORITY_LABEL[level]() })} />}
          </span>
        )}
      </div>
      {tip}
    </>
  );
}

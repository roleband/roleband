import { useState, type ReactNode } from "react";
import { Button, Icon, Popover } from "../../ui";
import { recordMoment } from "./recordDays";
import "./RecordTimeline.css";

/** One record in a history: when it happened and what happened. */
export interface RecordLine {
  key: string;
  at: string;
  /** The record has a day and no time, such as an all-day interview. */
  allDay?: boolean;
  text: ReactNode;
  /** The words of `text`, shown whole on hover when the row cuts them short. */
  words?: string;
  tone?: string;
}

/** A history's order: the newest first; records at one moment keep the
 *  order they came in, and records with no moment follow every dated one, in
 *  that order too. */
export function newestFirst<T>(records: readonly T[], at: (record: T) => string | null): T[] {
  return records
    .map((record, index) => {
      const moment = at(record);
      return { record, index, time: moment == null ? -Infinity : new Date(moment).getTime() };
    })
    .sort((a, b) => (b.time === a.time ? a.index - b.index : b.time - a.time))
    .map(({ record }) => record);
}

/**
 * A history in its popover: each record is one row, the newest first. The
 * moments share one column as wide as the widest, so the records' words line
 * up and a time never breaks onto a line of its own; words longer than the
 * row are cut short with an ellipsis rather than wrapped.
 */
function RecordTimeline({ lines, label, now }: { lines: readonly RecordLine[]; label: string; now: Date }) {
  return (
    <ol className="timeline jd-history app-records" aria-label={label}>
      {newestFirst(lines, (line) => line.at).map((line) => (
        <li className={`tl-item${line.tone ? ` ${line.tone}` : ""}`} key={line.key}>
          <span className="tl-dot" />
          <time className="tl-when" dateTime={line.at}>{recordMoment(line.at, now, line.allDay)}</time>
          <span className="app-record-text" title={line.words}>{line.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** The lines, read only while the popover draws them. */
function Drawn({ lines, label, now, close }: {
  lines: (close: () => void) => readonly RecordLine[];
  label: string;
  now: Date;
  close: () => void;
}) {
  return <RecordTimeline lines={lines(close)} label={label} now={now} />;
}

/** The clock that stands right after the figure it explains, and the history
 *  it opens across the side column `column`. `lines` is handed the popover's
 *  close, for a record whose press opens something in its place. */
export function HistoryClock({ title, column, now, lines }: {
  title: string;
  column: HTMLElement | null;
  now: Date;
  lines: (close: () => void) => readonly RecordLine[];
}) {
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  return (
    <>
      <Button
        ref={setAnchor}
        variant="icon"
        size="sm"
        aria-label={title}
        title={title}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
      >
        <Icon name="clock" size={14} />
      </Button>
      <Popover isOpen={open} onClose={() => setOpen(false)} anchor={anchor} within={column} label={title} className="app-overlay jd-history-popover">
        <div className="jd-history-title">{title}</div>
        <Drawn lines={lines} label={title} now={now} close={() => setOpen(false)} />
      </Popover>
    </>
  );
}

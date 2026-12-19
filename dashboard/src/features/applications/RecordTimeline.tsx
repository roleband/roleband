import { useId, useState, type ReactNode } from "react";
import { time } from "../../copy/format";
import { applicationsHistoryDay, applicationsUpnextAllDay } from "../../copy/gen/applications";
import { Button, Icon, Popover } from "../../ui";
import { dayOffset } from "./board";
import { recordDay } from "./recordDays";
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

/** The records in runs of one local day, the newest first; records at one
 *  moment keep the order they came in. */
function byDay(lines: readonly RecordLine[]): { key: number; at: string; lines: RecordLine[] }[] {
  const days: { key: number; at: string; lines: RecordLine[] }[] = [];
  for (const line of newestFirst(lines, (record) => record.at)) {
    const at = new Date(line.at);
    const key = new Date(at.getFullYear(), at.getMonth(), at.getDate()).getTime();
    const last = days[days.length - 1];
    if (last?.key === key) last.lines.push(line);
    else days.push({ key, at: line.at, lines: [line] });
  }
  return days;
}

/**
 * A history in its popover, the newest first, in runs of one day under the
 * day's name: Today, Yesterday, then its date (with the year when it is not
 * this one). Each record is one row, its time and its words. The times of
 * every day share one column, so a record's age never narrows another's
 * words and they all start at one edge; words longer than the row are cut
 * short with an ellipsis rather than wrapped.
 */
function RecordTimeline({ lines, label, now }: { lines: readonly RecordLine[]; label: string; now: Date }) {
  const id = useId();
  return (
    <ol className="app-records" aria-label={label}>
      {byDay(lines).map((day) => (
        <li className="app-record-day" key={day.key}>
          <span className="app-record-day-name" id={`${id}-${day.key}`}>
            {applicationsHistoryDay({ offset: -dayOffset(new Date(day.at), now) || 0, date: recordDay(day.at, now) })}
          </span>
          <ol className="app-record-rows" aria-labelledby={`${id}-${day.key}`}>
            {day.lines.map((line) => (
              <li className="app-record" key={line.key}>
                <time className="app-record-when" dateTime={line.at}>
                  {line.allDay ? applicationsUpnextAllDay() : time(line.at)}
                </time>
                <span className="app-record-text" title={line.words}>{line.text}</span>
              </li>
            ))}
          </ol>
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

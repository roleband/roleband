import { date as formatDate, time, timestamp } from "../../copy/format";
import { applicationsNextInterviewAllDay, applicationsNextInterviewAt } from "../../copy/gen/applications";

/** A day on the record (a step done, a stage reached, a round held), with its
 *  year when that is not the reader's current year: after New Year, last
 *  year's days must not read as this year's. */
export function recordDay(value: string | Date, now: Date): string {
  return formatDate(value, new Date(value).getFullYear() === now.getFullYear() ? "day" : "full");
}

/** A day with its weekday, and its year when that is not the reader's current one. */
export function weekdayDay(value: string | Date, now: Date): string {
  return new Date(value).getFullYear() === now.getFullYear()
    ? formatDate(value, "weekday")
    : timestamp(value, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

/** A moment on the record, as a file's reader says when it was kept or sent
 *  and a past round says when it was held: its day (with the year when that
 *  is not the reader's current one) and its clock time, or the day and "all
 *  day" for a record that has no time. */
export function recordMoment(value: string | Date, now: Date, allDay = false): string {
  const day = recordDay(value, now);
  return allDay ? applicationsNextInterviewAllDay({ date: day }) : applicationsNextInterviewAt({ date: day, time: time(value) });
}

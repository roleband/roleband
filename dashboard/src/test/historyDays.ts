import { within } from "@testing-library/react";

/** A history popover as it reads: each day's name, then that day's records
 *  (each its time and its words), in the order they stand. The day's name is
 *  read as the name of its list, so a run the name does not label fails. */
export function historyDays(history: HTMLElement): { day: string; records: string[] }[] {
  const [all] = within(history).getAllByRole("list");
  return [...all.children].map((run) => {
    const rows = within(run as HTMLElement).getByRole("list");
    const name = document.getElementById(rows.getAttribute("aria-labelledby") ?? "")?.textContent ?? "";
    return { day: name, records: within(rows).getAllByRole("listitem").map((row) => row.textContent ?? "") };
  });
}

/** A moment `back` days before `now`'s local day, at a local clock time: the
 *  day a record falls on is the reader's, whatever zone the tests run in. */
export function localMoment(now: Date, back: number, hours: number, minutes = 0): string {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() - back, hours, minutes).toISOString();
}

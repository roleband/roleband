import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ApplicationCalendarItem, type ApplicationCard } from "../../api";
import { applicationCardFixture, stepFixture } from "../../test/fixtures";
import { msg } from "../../test/msg";
import { dayKey } from "./monthGrid";
import { UpNextMonth } from "./UpNextMonth";

/* The month beside Up next: a day says what falls on it; picking it tells Up
 * next, asking it to scroll on a click but not on an arrow; under the grid it
 * lists only the picked day's items Up next does not, past days included; the
 * arrows walk the days and cross into the next month; a month reads only its
 * own span; and the view's filter drops a role from the month as it does from
 * the list. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { calendar: vi.fn() },
}));
const calendar = vi.mocked(api.calendar);

const now = new Date(2026, 10, 4, 10, 0);
// A card lists every open step of its role, as the server's does: the month
// draws a step only while its card still has it.
const openai = applicationCardFixture({
  job_id: 1, title: "Staff Product Manager, API", company: "openai",
  steps: [
    stepFixture({ id: 30, text: "Send references", due: new Date(2026, 10, 6, 23, 59).toISOString() }),
    stepFixture({ id: 31, text: "Send references", due: new Date(2026, 10, 7, 23, 59).toISOString() }),
    stepFixture({ id: 32, text: "Book the flight", due: new Date(2026, 10, 7, 23, 59).toISOString() }),
  ],
});
const stripe = applicationCardFixture({
  job_id: 2, pursuit_id: 20, stage: "interviewing", title: "Principal Engineering Manager", company: "stripe",
});
const cards: ApplicationCard[] = [openai, stripe];

const interview = (jobId: number, at: Date, label: string, outcome: "passed" | null = null): ApplicationCalendarItem => ({
  kind: "interview", job_id: jobId, at: at.toISOString(), interview_id: at.getTime() % 100000, label,
  all_day: false, format: "video", link: null, outcome,
});
const step = (jobId: number, at: Date, text: string, id = at.getTime() % 100000, kind: "tailor_cv" | null = null): ApplicationCalendarItem => ({
  kind: "step", job_id: jobId, at: at.toISOString(), step: text, step_id: id, step_kind: kind,
});

const items = [
  interview(2, new Date(2026, 10, 2, 15, 0), "Recruiter screen", "passed"),
  interview(2, new Date(2026, 10, 6, 14, 0), "Hiring manager"),
  step(1, new Date(2026, 10, 6, 23, 59), "Send references", 30),
  // A role the board does not show: never drawn.
  interview(99, new Date(2026, 10, 9, 9, 0), "Someone else's round"),
];

function renderMonth(
  keep: (card: ApplicationCard) => { shown: boolean; match?: boolean } = () => ({ shown: true }),
  inAgenda: (item: ApplicationCalendarItem) => boolean = () => false,
) {
  const onPickDay = vi.fn();
  // Up next owns the picked day; this stands in for it.
  const Owner = ({ shown }: { shown: readonly ApplicationCard[] }) => {
    const [picked, setPicked] = useState(dayKey(now));
    return (
      <UpNextMonth
        cards={shown}
        now={now}
        picked={picked}
        keep={keep}
        inAgenda={inAgenda}
        onPickDay={(day, how) => {
          setPicked(dayKey(day));
          onPickDay(day, how);
        }}
      />
    );
  };
  const view = (shown: readonly ApplicationCard[]) => (
    <MemoryRouter>
      <Owner shown={shown} />
    </MemoryRouter>
  );
  const { rerender } = render(view(cards));
  return { onPickDay, reloadBoard: () => rerender(view([...cards])) };
}

const day = (name: RegExp) => screen.getByRole("button", { name });
const picked = () => screen.getByRole("heading", { level: 3 }).parentElement!;

beforeEach(() => {
  calendar.mockReset();
  calendar.mockResolvedValue({ items });
});

describe("UpNextMonth", () => {
  it("names what falls on each day, and draws nothing for a role off the board", async () => {
    renderMonth();
    await waitFor(() => expect(day(/^Fri, Nov 6: /)).toBeInTheDocument());
    expect(day(/^Fri, Nov 6: /)).toHaveAccessibleName(
      `Fri, Nov 6: ${msg("applications-month-interviews", { count: 1 })} and ${msg("applications-month-steps", { count: 1 })}`,
    );
    expect(day(/^Mon, Nov 2: /)).toHaveAccessibleName(`Mon, Nov 2: ${msg("applications-month-interviews", { count: 1 })}`);
    // The round on the 9th belongs to a role the board does not show.
    expect(day(/^Mon, Nov 9$/)).toBeInTheDocument();
  });

  it("opens on today, picked, and reads the grid's whole span once", async () => {
    renderMonth();
    await waitFor(() => expect(calendar).toHaveBeenCalledTimes(1));
    const [start, end] = calendar.mock.calls[0];
    expect(start).toEqual(new Date(2026, 9, 26));
    expect(end).toEqual(new Date(2026, 11, 7));
    expect(day(/^Wed, Nov 4/)).toHaveAttribute("aria-pressed", "true");
    expect(day(/^Wed, Nov 4/)).toHaveAttribute("aria-current", "date");
    expect(within(picked()).getByText(msg("applications-month-day-empty"))).toBeInTheDocument();
  });

  it("lists a picked day's items under the grid, a past round with its outcome, and tells the list", async () => {
    const user = userEvent.setup();
    const { onPickDay } = renderMonth();
    await waitFor(() => expect(day(/^Mon, Nov 2: /)).toBeInTheDocument());

    await user.click(day(/^Mon, Nov 2: /));

    expect(day(/^Mon, Nov 2: /)).toHaveAttribute("aria-pressed", "true");
    expect(day(/^Wed, Nov 4/)).toHaveAttribute("aria-pressed", "false");
    const list = within(picked());
    expect(list.getByText(msg("applications-upnext-interview", { label: "Recruiter screen" }))).toBeInTheDocument();
    expect(list.getByText(msg("applications-interview-outcome-passed"))).toBeInTheDocument();
    expect(list.getByRole("link", { name: /Principal Engineering Manager/ })).toHaveAttribute("href", "/company/stripe/job/2?tab=workspace");
    expect(onPickDay).toHaveBeenCalledWith(new Date(2026, 10, 2), { scroll: true });
  });

  it("lists under the grid only what Up next does not: nothing when it lists the whole day", async () => {
    const user = userEvent.setup();
    // Up next lists the hiring manager round, not the step.
    renderMonth(undefined, (item) => item.kind === "interview");
    await waitFor(() => expect(day(/^Fri, Nov 6: /)).toBeInTheDocument());

    await user.click(day(/^Fri, Nov 6: /));
    const list = within(picked());
    expect(list.getByText(msg("applications-upnext-step", { step: "Send references" }))).toBeInTheDocument();
    expect(list.queryByText(msg("applications-upnext-interview", { label: "Hiring manager" }))).toBeNull();
  });

  it("draws no list under the grid for a day Up next lists whole, and says so for an empty day", async () => {
    const user = userEvent.setup();
    renderMonth(undefined, () => true);
    await waitFor(() => expect(day(/^Fri, Nov 6: /)).toBeInTheDocument());

    await user.click(day(/^Fri, Nov 6: /));
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull();

    await user.click(day(/^Thu, Nov 5$/));
    expect(within(picked()).getByText(msg("applications-month-day-empty"))).toBeInTheDocument();
  });

  it("walks the days with the arrows, one Tab stop at a time, into the next month", async () => {
    const user = userEvent.setup();
    const { onPickDay } = renderMonth();
    await waitFor(() => expect(day(/^Wed, Nov 4/)).toHaveAttribute("tabindex", "0"));
    expect(screen.getAllByRole("button").filter((b) => b.dataset.day && b.tabIndex === 0)).toHaveLength(1);

    day(/^Wed, Nov 4/).focus();
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(day(/^Fri, Nov 6: /)).toHaveFocus();
    expect(within(picked()).getByText(msg("applications-upnext-step", { step: "Send references" }))).toBeInTheDocument();

    // Four weeks down from the 6th is 4 December: the grid turns the page.
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
    await waitFor(() => expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("December 2026"));
    await waitFor(() => expect(day(/^Fri, Dec 4/)).toHaveFocus());
    expect(calendar).toHaveBeenLastCalledWith(new Date(2026, 10, 30), new Date(2027, 0, 4), expect.anything());
    // Walking moves the mark but does not scroll the list on every step.
    expect(onPickDay).toHaveBeenLastCalledWith(new Date(2026, 11, 4), { scroll: false });
    expect(onPickDay.mock.calls.every(([, how]) => how.scroll === false)).toBe(true);
  });

  it("pages months with its buttons, and Today comes back", async () => {
    const user = userEvent.setup();
    renderMonth();
    await waitFor(() => expect(calendar).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole("button", { name: msg("applications-month-prev") }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("October 2026");
    await waitFor(() => expect(calendar).toHaveBeenLastCalledWith(new Date(2026, 8, 28), new Date(2026, 10, 2), expect.anything()));

    await user.click(screen.getByRole("button", { name: msg("applications-month-today") }));
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("November 2026");
    expect(day(/^Wed, Nov 4/)).toHaveAttribute("aria-pressed", "true");
  });

  it("drops a role the view's filter leaves out, from the days and the picked list", async () => {
    const user = userEvent.setup();
    renderMonth((card) => ({ shown: card.job_id !== 2 }));
    await waitFor(() => expect(day(/^Fri, Nov 6: /)).toBeInTheDocument());

    expect(day(/^Fri, Nov 6: /)).toHaveAccessibleName(`Fri, Nov 6: ${msg("applications-month-steps", { count: 1 })}`);
    expect(day(/^Mon, Nov 2$/)).toBeInTheDocument();
    await user.click(day(/^Fri, Nov 6: /));
    expect(within(picked()).queryByText(msg("applications-upnext-interview", { label: "Hiring manager" }))).toBeNull();
  });

  it("reads the month again when the board reloads, keeping its marks until the answer lands", async () => {
    const { reloadBoard } = renderMonth();
    await waitFor(() => expect(day(/^Fri, Nov 6: /)).toBeInTheDocument());
    let answer: (value: { items: ApplicationCalendarItem[] }) => void = () => {};
    calendar.mockImplementation(() => new Promise((resolve) => { answer = resolve; }));

    reloadBoard();

    await waitFor(() => expect(calendar).toHaveBeenCalledTimes(2));
    expect(day(/^Fri, Nov 6: /)).toBeInTheDocument();
    answer({ items: [] });
    await waitFor(() => expect(day(/^Fri, Nov 6$/)).toBeInTheDocument());
  });

  it("lists two steps of one role on one day, each its own row", async () => {
    const user = userEvent.setup();
    const at = new Date(2026, 10, 7, 23, 59);
    calendar.mockResolvedValue({
      items: [
        step(1, at, "Send references", 31),
        step(1, at, "Book the flight", 32),
      ],
    });
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    renderMonth();
    await waitFor(() => expect(day(/^Sat, Nov 7: /)).toBeInTheDocument());

    await user.click(day(/^Sat, Nov 7: /));

    const list = within(picked());
    expect(list.getByText(msg("applications-upnext-step", { step: "Send references" }))).toBeInTheDocument();
    expect(list.getByText(msg("applications-upnext-step", { step: "Book the flight" }))).toBeInTheDocument();
    expect(errors.mock.calls.flat().join(" ")).not.toMatch(/same key/);
    errors.mockRestore();
  });

  it("words the Tailor your CV step in the reader's language, whatever words it was stored in", async () => {
    const user = userEvent.setup();
    const at = new Date(2026, 10, 7, 23, 59);
    calendar.mockResolvedValue({ items: [step(1, at, "Adapter le CV", 31, "tailor_cv")] });
    renderMonth();
    await waitFor(() => expect(day(/^Sat, Nov 7: /)).toBeInTheDocument());

    await user.click(day(/^Sat, Nov 7: /));

    const list = within(picked());
    expect(list.getByText(msg("applications-upnext-step", { step: msg("applications-step-tailor-cv") }))).toBeInTheDocument();
    expect(list.queryByText(/Adapter le CV/)).toBeNull();
  });

  it("says so when the month cannot load, and keeps its grid", async () => {
    calendar.mockRejectedValue(new Error("offline"));
    renderMonth();

    expect(await screen.findByRole("alert")).toHaveTextContent(msg("applications-month-failed"));
    expect(day(/^Wed, Nov 4/)).toBeInTheDocument();
  });
});

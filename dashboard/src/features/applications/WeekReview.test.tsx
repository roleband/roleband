import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ApplicationBoard, type ApplicationCard, type ApplicationWeek } from "../../api";
import { useJobWorkspace } from "../../context/JobWorkspace";
import type { AsyncResource } from "../../hooks/useAsyncResource";
import { applicationCardFixture } from "../../test/fixtures";
import { date as formatDate, time } from "../../copy/format";
import { msg } from "../../test/msg";
import { WeekReview, weekOf } from "./WeekReview";

/* This week lays out what the server read: the moves of the week with the
 * same per-stage counts the funnel gives, the work in hand that did not move,
 * and what is due. Each row opens its application on the tab its stage now
 * opens on. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { week: vi.fn() },
}));

vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: vi.fn() }));

const now = new Date(2026, 11, 14, 10, 30);

const resource = (applications: ApplicationCard[]): AsyncResource<ApplicationBoard> => ({
  data: { applications },
  error: null,
  loading: false,
  refreshing: false,
  refreshError: null,
  mutate: vi.fn(),
  retry: vi.fn(),
  refresh: vi.fn(),
} as unknown as AsyncResource<ApplicationBoard>);

const openai = applicationCardFixture({ job_id: 1, pursuit_id: 10, stage: "interviewing", title: "Staff PM, API" });
const stripe = applicationCardFixture({ job_id: 2, pursuit_id: 20, stage: "applied", company: "stripe", title: "Principal PM" });
const linear = applicationCardFixture({ job_id: 3, pursuit_id: null, stage: "saved", company: "linear", title: "Product Lead" });

function week(overrides: Partial<ApplicationWeek> = {}): ApplicationWeek {
  const { start, end } = weekOf(now);
  return {
    start: start.toISOString(), end: end.toISOString(), moved: [], entered: [], still: [], due: [], ...overrides,
  };
}

/** The version every reader of a saved role re-reads on: a write the server
 *  confirmed, anywhere in the app, moves it on. */
const announced = (favVersion: number) =>
  vi.mocked(useJobWorkspace).mockReturnValue({ favVersion } as ReturnType<typeof useJobWorkspace>);

const tree = (cards: ApplicationCard[]) => <MemoryRouter><WeekReview resource={resource(cards)} now={now} /></MemoryRouter>;
const show = (cards: ApplicationCard[]) => render(tree(cards));

const section = async (name: string) => within(await screen.findByRole("region", { name }));

describe("WeekReview", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    announced(0);
  });

  it("asks for the six days before today and today, in local days", async () => {
    vi.mocked(api.week).mockResolvedValue(week());

    show([openai]);

    await screen.findByText(msg("applications-week-moved-none"));
    const [start, end] = vi.mocked(api.week).mock.calls[0];
    expect(start).toEqual(new Date(2026, 11, 8));
    expect(end).toEqual(new Date(2026, 11, 15));
  });

  it("lists the week's moves under the counts of what entered each stage, and who moved them", async () => {
    vi.mocked(api.week).mockResolvedValue(week({
      moved: [
        { job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "applied", to_stage: "interviewing",
          at: new Date(2026, 11, 13, 9).toISOString(), actor: "agent" },
        { job_id: 3, company: "linear", title: "Product Lead", from_stage: null, to_stage: "saved",
          at: new Date(2026, 11, 12, 9).toISOString(), actor: null },
        { job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "saved", to_stage: "applied",
          at: new Date(2026, 11, 9, 9).toISOString(), actor: "user" },
      ],
      entered: [{ stage: "saved", count: 1 }, { stage: "applied", count: 1 }, { stage: "interviewing", count: 1 }],
    }));

    show([openai, linear]);

    const moved = await section(msg("applications-week-moved"));
    expect(await moved.findByRole("list", { name: msg("applications-week-entered-label") })).toHaveTextContent(
      msg("applications-week-entered", { stage: msg("taxonomy-stage-saved"), count: 1 }),
    );
    const rows = moved.getAllByRole("listitem").filter((li) => li.classList.contains("app-week-item"));
    expect(rows.map((r) => r.querySelector(".app-week-name")?.textContent)).toEqual([
      msg("applications-week-move", { from: msg("taxonomy-stage-applied"), to: msg("taxonomy-stage-interviewing") })
        + msg("applications-week-by-assistant"),
      msg("applications-week-joined", { to: msg("taxonomy-stage-saved") }),
      msg("applications-week-move", { from: msg("taxonomy-stage-saved"), to: msg("taxonomy-stage-applied") }),
    ]);
    // A role opens on the tab its stage opens on now: the work at Interviewing,
    // the posting at Considering.
    expect(within(rows[0]).getByRole("link")).toHaveAttribute("href", expect.stringContaining("tab=workspace"));
    expect(within(rows[1]).getByRole("link")).toHaveAttribute("href", expect.stringContaining("tab=posting"));
  });

  it("says each move's day and clock time in the order sent, newest first, so two moves of one role on one day read in order", async () => {
    const morning = new Date(2026, 11, 11, 9, 5).toISOString();
    const afternoon = new Date(2026, 11, 11, 16, 40).toISOString();
    vi.mocked(api.week).mockResolvedValue(week({
      moved: [
        { job_id: 2, company: "stripe", title: "Principal PM", from_stage: "applied", to_stage: "interviewing",
          at: afternoon, actor: "user" },
        { job_id: 2, company: "stripe", title: "Principal PM", from_stage: "saved", to_stage: "applied",
          at: morning, actor: "user" },
        { job_id: 3, company: "linear", title: "Product Lead", from_stage: null, to_stage: "saved",
          at: morning, actor: null },
      ],
    }));

    show([stripe, linear]);

    const moved = await section(msg("applications-week-moved"));
    await moved.findByText(msg("applications-week-move", { from: msg("taxonomy-stage-saved"), to: msg("taxonomy-stage-applied") }));
    const whens = [...moved.getAllByRole("listitem")]
      .filter((li) => li.classList.contains("app-week-item"))
      .map((li) => li.querySelector("time")!);
    expect(whens.map((t) => t.textContent)).toEqual([
      msg("applications-next-interview-at", { date: formatDate(afternoon, "day"), time: time(afternoon) }),
      msg("applications-next-interview-at", { date: formatDate(morning, "day"), time: time(morning) }),
      msg("applications-next-interview-at", { date: formatDate(morning, "day"), time: time(morning) }),
    ]);
    expect(whens.map((t) => t.getAttribute("datetime"))).toEqual([afternoon, morning, morning]);
    // Two roles moved at one moment keep the order the server sent.
    expect(whens.map((t) => t.closest("li")!.dataset.jobId)).toEqual(["2", "2", "3"]);
    expect(whens[0].textContent, "the time tells the two moves of Dec 11 apart").not.toBe(whens[1].textContent);
  });

  it("says how long the work that did not move has waited, and what is due, overdue first as sent", async () => {
    vi.mocked(api.week).mockResolvedValue(week({
      still: [{ job_id: 2, company: "stripe", title: "Principal PM", stage: "applied",
        since: new Date(2026, 10, 30, 9).toISOString() }],
      due: [
        { kind: "step", job_id: 2, company: "stripe", title: "Principal PM", at: new Date(2026, 11, 11).toISOString(),
          step_id: 7, text: "Follow up with Sam", step_kind: null, overdue: true },
        { kind: "step", job_id: 1, company: "openai", title: "Staff PM, API", at: new Date(2026, 11, 16).toISOString(),
          step_id: 8, text: "Tailor your CV", step_kind: "tailor_cv", overdue: false },
        { kind: "interview", job_id: 1, company: "openai", title: "Staff PM, API", at: new Date(2026, 11, 17, 15).toISOString(),
          interview_id: 4, text: "Panel", all_day: false },
      ],
    }));

    show([openai, stripe]);

    const still = await section(msg("applications-week-still"));
    expect(await still.findByText(
      msg("applications-week-still-since", { stage: msg("taxonomy-stage-applied"), days: 14 }),
    )).toBeInTheDocument();
    expect((await section(msg("applications-week-moved"))).getByText(msg("applications-week-moved-none"))).toBeInTheDocument();

    const due = await section(msg("applications-week-due"));
    const rows = due.getAllByRole("listitem");
    expect(rows.map((r) => r.dataset.kind)).toEqual(["step", "step", "interview"]);
    expect(within(rows[0]).getByText(msg("applications-week-due-overdue"))).toBeInTheDocument();
    expect(within(rows[1]).getByText(msg("applications-step-tailor-cv"))).toBeInTheDocument();
    expect(within(rows[2]).getByText("Panel")).toBeInTheDocument();
  });

  it("reads the week again when a write to a role lands, so a step ticked over it is no longer due", async () => {
    const step = { kind: "step" as const, job_id: 1, company: "openai", title: "Staff PM, API",
      at: new Date(2026, 11, 13).toISOString(), step_id: 7, text: "Send the portfolio", step_kind: null, overdue: true };
    vi.mocked(api.week).mockResolvedValueOnce(week({ due: [step] })).mockResolvedValue(week());
    const { rerender } = show([openai]);
    expect(await (await section(msg("applications-week-due"))).findByText("Send the portfolio")).toBeInTheDocument();

    // A role page over the week ticks the step; nothing else about the week changed.
    rerender(tree([openai]));
    expect(api.week).toHaveBeenCalledTimes(1);
    announced(1);
    rerender(tree([openai]));

    expect(await (await section(msg("applications-week-due"))).findByText(msg("applications-week-due-none"))).toBeInTheDocument();
    expect(api.week).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.week).mock.calls[1].slice(0, 2)).toEqual(vi.mocked(api.week).mock.calls[0].slice(0, 2));
  });

  it("says when nothing moved, nothing waited and nothing is due", async () => {
    vi.mocked(api.week).mockResolvedValue(week());

    show([openai]);

    expect(await screen.findByText(msg("applications-week-moved-none"))).toBeInTheDocument();
    expect(screen.getByText(msg("applications-week-still-none"))).toBeInTheDocument();
    expect(screen.getByText(msg("applications-week-due-none"))).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: msg("applications-week-entered-label") })).toBeNull();
  });

  it("shows the empty pipeline, not an empty week, when nothing is saved", async () => {
    vi.mocked(api.week).mockResolvedValue(week());

    show([]);

    expect(await screen.findByText(msg("applications-empty"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-week-moved"))).toBeNull();
  });

  it("says when the week could not be read", async () => {
    vi.mocked(api.week).mockRejectedValue(new Error("offline"));

    show([openai]);

    expect(await screen.findByText(msg("applications-week-load-failed"))).toBeInTheDocument();
  });
});

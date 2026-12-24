import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ApplicationBoard, type ApplicationCard, type ApplicationWeek } from "../../api";
import { useJobWorkspace } from "../../context/JobWorkspace";
import type { AsyncResource } from "../../hooks/useAsyncResource";
import { applicationCardFixture } from "../../test/fixtures";
import { date as formatDate, time } from "../../copy/format";
import { msg } from "../../test/msg";
import { WeekReview, weekOf } from "./WeekReview";

/* This week lays out what the server read: the moves of the week under a
 * count of the moves into each stage, the work in hand that did not move,
 * and what is due. Each row opens its application on the tab its stage now
 * opens on. It filters as the Pipeline's other views do, with the counts as
 * shortcuts to the stages' filters. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { week: vi.fn() },
}));

vi.mock("../../context/JobWorkspace", () => ({ useJobWorkspace: vi.fn() }));

vi.mock("../../context/MissionState", () => ({
  useMissionActions: () => ({ screenSearchRef: { current: null } }),
}));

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
    start: start.toISOString(), end: end.toISOString(), moved: [], still: [], due: [], ...overrides,
  };
}

/** The version every reader of a saved role re-reads on: a write the server
 *  confirmed, anywhere in the app, moves it on. */
const announced = (favVersion: number) =>
  vi.mocked(useJobWorkspace).mockReturnValue({ favVersion } as ReturnType<typeof useJobWorkspace>);

/** The address's query, where the view keeps its filter. */
function Address() {
  return <output data-testid="address">{useLocation().search}</output>;
}

const tree = (cards: ApplicationCard[], at = "/pipeline/week") => (
  <MemoryRouter initialEntries={[at]}>
    <WeekReview resource={resource(cards)} now={now} />
    <Address />
  </MemoryRouter>
);
const show = (cards: ApplicationCard[], at?: string) => render(tree(cards, at));
const address = () => screen.getByTestId("address").textContent;

const section = async (name: string) => within(await screen.findByRole("region", { name }));

describe("WeekReview", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    announced(0);
  });

  it("asks for the six days before today and today, in local days", async () => {
    vi.mocked(api.week).mockResolvedValue(week());

    show([openai]);

    await screen.findByText(msg("applications-week-none"));
    const [start, end] = vi.mocked(api.week).mock.calls[0];
    expect(start).toEqual(new Date(2026, 11, 8));
    expect(end).toEqual(new Date(2026, 11, 15));
  });

  it("lists the week's moves under the counts of the moves into each stage, and who moved them", async () => {
    vi.mocked(api.week).mockResolvedValue(week({
      moved: [
        { job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "applied", to_stage: "interviewing",
          at: new Date(2026, 11, 13, 9).toISOString(), actor: "agent" },
        { job_id: 3, company: "linear", title: "Product Lead", from_stage: null, to_stage: "saved",
          at: new Date(2026, 11, 12, 9).toISOString(), actor: null },
        { job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "saved", to_stage: "applied",
          at: new Date(2026, 11, 9, 9).toISOString(), actor: "user" },
      ],
    }));

    show([openai, linear]);

    const moved = await section(msg("applications-week-moved"));
    // The counts stand under the week's span, above every section.
    expect(moved.queryByRole("list", { name: msg("applications-week-entered-label") })).toBeNull();
    expect(screen.getByRole("list", { name: msg("applications-week-entered-label") })).toHaveTextContent(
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
          step_id: 7, text: "Follow up with Sam", step_kind: null },
        { kind: "step", job_id: 1, company: "openai", title: "Staff PM, API", at: new Date(2026, 11, 16).toISOString(),
          step_id: 8, text: "Tailor your CV", step_kind: "tailor_cv" },
        { kind: "interview", job_id: 1, company: "openai", title: "Staff PM, API", at: new Date(2026, 11, 17, 15).toISOString(),
          interview_id: 4, text: "Panel", all_day: false },
      ],
    }));

    show([openai, stripe]);

    const still = await section(msg("applications-week-still"));
    expect(await still.findByText(
      msg("applications-week-still-since", { stage: msg("taxonomy-stage-applied"), days: 14 }),
    )).toBeInTheDocument();
    // Nothing moved: the section is not drawn, and the week is not called empty.
    expect(screen.queryByRole("region", { name: msg("applications-week-moved") })).toBeNull();
    expect(screen.queryByText(msg("applications-week-none"))).toBeNull();

    const due = await section(msg("applications-week-due"));
    const rows = due.getAllByRole("listitem");
    expect(rows.map((r) => r.dataset.kind)).toEqual(["step", "step", "interview"]);
    expect(within(rows[0]).getByText(msg("applications-week-due-overdue"))).toBeInTheDocument();
    expect(within(rows[1]).getByText(msg("applications-step-tailor-cv"))).toBeInTheDocument();
    expect(within(rows[2]).getByText("Panel")).toBeInTheDocument();
  });

  it("reads the week again when a write to a role lands, so a step ticked over it is no longer due", async () => {
    const step = { kind: "step" as const, job_id: 1, company: "openai", title: "Staff PM, API",
      at: new Date(2026, 11, 13).toISOString(), step_id: 7, text: "Send the portfolio", step_kind: null };
    vi.mocked(api.week).mockResolvedValueOnce(week({ due: [step] })).mockResolvedValue(week());
    const { rerender } = show([openai]);
    expect(await (await section(msg("applications-week-due"))).findByText("Send the portfolio")).toBeInTheDocument();

    // A role page over the week ticks the step; nothing else about the week changed.
    rerender(tree([openai]));
    expect(api.week).toHaveBeenCalledTimes(1);
    announced(1);
    rerender(tree([openai]));

    expect(await screen.findByText(msg("applications-week-none"))).toBeInTheDocument();
    expect(screen.queryByText("Send the portfolio")).toBeNull();
    expect(api.week).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.week).mock.calls[1].slice(0, 2)).toEqual(vi.mocked(api.week).mock.calls[0].slice(0, 2));
  });

  it("says an empty week in one line under its span, with no section and no count", async () => {
    vi.mocked(api.week).mockResolvedValue(week());

    show([openai]);

    expect(await screen.findByText(msg("applications-week-none"))).toBeInTheDocument();
    expect(screen.getAllByRole("heading")).toHaveLength(1);
    expect(screen.queryAllByRole("region")).toHaveLength(0);
    expect(screen.queryByRole("list", { name: msg("applications-week-entered-label") })).toBeNull();
  });

  it("draws only the sections that have rows", async () => {
    vi.mocked(api.week).mockResolvedValue(week({
      moved: [{ job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "applied", to_stage: "interviewing",
        at: new Date(2026, 11, 13, 9).toISOString(), actor: "user" }],
    }));

    show([openai]);

    await section(msg("applications-week-moved"));
    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(screen.queryByText(msg("applications-week-none"))).toBeNull();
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

  describe("filters", () => {
    const at = (day: number, hour = 9) => new Date(2026, 11, day, hour).toISOString();
    // Stripe went to Applied twice this week (back from Researching and on
    // again), so Applied counts 2: the view counts the moves, not the roles.
    // OpenAI went on to Interviewing; Linear waited; three things are due.
    const busy = () => week({
      moved: [
        { job_id: 2, company: "stripe", title: "Principal PM", from_stage: "researching", to_stage: "applied",
          at: at(13), actor: "user" },
        { job_id: 1, company: "openai", title: "Staff PM, API", from_stage: "applied", to_stage: "interviewing",
          at: at(12), actor: "user" },
        { job_id: 2, company: "stripe", title: "Principal PM", from_stage: "applied", to_stage: "researching",
          at: at(11), actor: "user" },
        { job_id: 2, company: "stripe", title: "Principal PM", from_stage: "saved", to_stage: "applied",
          at: at(10), actor: "user" },
      ],
      still: [{ job_id: 3, company: "linear", title: "Product Lead", stage: "saved", since: at(1) }],
      due: [
        { kind: "step", job_id: 2, company: "stripe", title: "Principal PM", at: at(11), step_id: 7,
          text: "Follow up with Sam", step_kind: null },
        { kind: "step", job_id: 1, company: "openai", title: "Staff PM, API", at: at(16), step_id: 8,
          text: "Send the portfolio", step_kind: null },
        { kind: "interview", job_id: 1, company: "openai", title: "Staff PM, API", at: at(17, 15), interview_id: 4,
          text: "Panel", all_day: false },
      ],
    });
    const cards = [openai, stripe, linear];
    const count = (stage: string, n: number) =>
      screen.getByRole("button", { name: msg("applications-week-entered", { stage, count: n }) });
    const items = (region: ReturnType<typeof within>): HTMLElement[] =>
      region.getAllByRole("listitem").filter((li: HTMLElement) => li.classList.contains("app-week-item"));
    const region = (name: string) => screen.queryByRole("region", { name });

    it("counts the moves into each stage, not the roles, so a count is the rows it shows", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards);

      const counts = await screen.findByRole("list", { name: msg("applications-week-entered-label") });
      expect(within(counts).getAllByRole("button").map((b) => b.textContent)).toEqual([
        msg("applications-week-entered", { stage: msg("taxonomy-stage-researching"), count: 1 }),
        msg("applications-week-entered", { stage: msg("taxonomy-stage-applied"), count: 2 }),
        msg("applications-week-entered", { stage: msg("taxonomy-stage-interviewing"), count: 1 }),
      ]);
      expect(count(msg("taxonomy-stage-applied"), 2)).toHaveAttribute("aria-pressed", "false");
    });

    it("a count shows only the moves into its stage, lit, carries its own way off with no chip, and a second press shows the week again", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards);
      await screen.findByRole("list", { name: msg("applications-week-entered-label") });

      await userEvent.click(count(msg("taxonomy-stage-applied"), 2));

      expect(address()).toBe("?only=applied");
      expect(count(msg("taxonomy-stage-applied"), 2)).toHaveAttribute("aria-pressed", "true");
      const moved = within(region(msg("applications-week-moved"))!);
      const rows = items(moved);
      expect(rows.map((r) => r.querySelector(".app-week-name")?.textContent)).toEqual([
        msg("applications-week-move", { from: msg("taxonomy-stage-researching"), to: msg("taxonomy-stage-applied") }),
        msg("applications-week-move", { from: msg("taxonomy-stage-saved"), to: msg("taxonomy-stage-applied") }),
      ]);
      // The stage each row went into is lit, and only that word.
      expect(rows.map((r) => r.querySelector(".app-week-lit")?.textContent)).toEqual([
        msg("taxonomy-stage-applied"), msg("taxonomy-stage-applied"),
      ]);
      // What waited and what is due are of no stage: they leave.
      expect(region(msg("applications-week-still"))).toBeNull();
      expect(region(msg("applications-week-due"))).toBeNull();
      // The pressed count is the filter's one mark: it carries the ×, keeps
      // its name, and no chip repeats it.
      expect(count(msg("taxonomy-stage-applied"), 2).querySelector("svg")).not.toBeNull();
      expect(count(msg("taxonomy-stage-researching"), 1).querySelector("svg")).toBeNull();
      expect(screen.queryByRole("button", { name: msg("applications-filter-remove", { filter: msg("taxonomy-stage-applied") }) }))
        .toBeNull();
      expect(screen.getByRole("button", { name: msg("shared-filters-count", { count: 1 }) })).toBeInTheDocument();

      await userEvent.click(count(msg("taxonomy-stage-applied"), 2));

      expect(address()).toBe("");
      expect(count(msg("taxonomy-stage-applied"), 2).querySelector("svg")).toBeNull();
      expect(items(within(region(msg("applications-week-moved"))!))).toHaveLength(4);
      expect(region(msg("applications-week-still"))).not.toBeNull();
      expect(region(msg("applications-week-due"))).not.toBeNull();
      expect(document.querySelector(".app-week-lit")).toBeNull();
    });

    it("a stage that is on keeps its chip until the counts are drawn", async () => {
      const appliedChip = () =>
        screen.queryByRole("button", { name: msg("applications-filter-remove", { filter: msg("taxonomy-stage-applied") }) });
      let answer: (value: ApplicationWeek) => void = () => {};
      vi.mocked(api.week).mockReturnValue(new Promise((resolve) => { answer = resolve; }));
      show(cards, "/pipeline/week?only=applied");

      expect(await screen.findByText(msg("applications-week-loading"))).toBeInTheDocument();
      expect(appliedChip()).toBeInTheDocument();

      await act(async () => answer(busy()));

      expect(count(msg("taxonomy-stage-applied"), 2)).toHaveAttribute("aria-pressed", "true");
      expect(appliedChip()).toBeNull();
    });

    it("keeps a stage's chip when the week could not be read", async () => {
      vi.mocked(api.week).mockRejectedValue(new Error("offline"));
      show(cards, "/pipeline/week?only=applied");

      expect(await screen.findByText(msg("applications-week-load-failed"))).toBeInTheDocument();
      expect(screen.getByRole("button", {
        name: msg("applications-filter-remove", { filter: msg("taxonomy-stage-applied") }),
      })).toBeInTheDocument();
    });

    it("tells overdue steps, next steps and interviews apart, and kinds that are on add up", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards, "/pipeline/week?only=overdue,interview");

      const due = within(await screen.findByRole("region", { name: msg("applications-week-due") }));
      expect(items(due).map((r) => r.dataset.kind)).toEqual(["step", "interview"]);
      expect(due.getByText("Follow up with Sam")).toBeInTheDocument();
      expect(due.queryByText("Send the portfolio"), "a step not yet due is not overdue").toBeNull();
      expect(region(msg("applications-week-moved"))).toBeNull();

      await userEvent.click(count(msg("taxonomy-stage-interviewing"), 1));

      expect(address()).toBe("?only=interviewing%2Coverdue%2Cinterview");
      expect(items(within(region(msg("applications-week-moved"))!))).toHaveLength(1);
      expect(items(within(region(msg("applications-week-due"))!))).toHaveLength(2);
      // What is due is picked in the menu alone, so its kinds keep their
      // chips; the stage pressed on the page has none.
      const chip = (filter: string) => screen.queryByRole("button", { name: msg("applications-filter-remove", { filter }) });
      expect(chip(msg("applications-quick-overdue"))).toBeInTheDocument();
      expect(chip(msg("applications-week-due-interviews"))).toBeInTheDocument();
      expect(chip(msg("taxonomy-stage-interviewing"))).toBeNull();
    });

    it.each([
      ["a stage", "?only=applied"],
      ["a kind due", "?only=overdue"],
      ["a search", "?q=nobody"],
      ["a stage, highlighted", "?only=applied&show=highlight"],
    ])("an empty week under %s is still an empty week, not one the filters emptied", async (_, query) => {
      vi.mocked(api.week).mockResolvedValue(week());
      show(cards, `/pipeline/week${query}`);

      expect(await screen.findByText(msg("applications-week-none"))).toBeInTheDocument();
      expect(screen.queryByText(msg("applications-no-matches"))).toBeNull();
      expect(screen.queryAllByRole("region")).toHaveLength(0);
    });

    it.each([
      ["shown only", "?only=applied"],
      ["highlighted", "?only=applied&show=highlight"],
    ])("a stage that is on keeps its count over an empty week, %s, and pressing it takes the filter off", async (_, query) => {
      vi.mocked(api.week).mockResolvedValue(week());
      show(cards, `/pipeline/week${query}`);

      await screen.findByText(msg("applications-week-none"));
      const applied = count(msg("taxonomy-stage-applied"), 0);
      expect(applied).toHaveAttribute("aria-pressed", "true");
      expect(applied.querySelector("svg")).not.toBeNull();

      await userEvent.click(applied);

      expect(address()).not.toContain("only=");
      expect(screen.queryByRole("list", { name: msg("applications-week-entered-label") })).toBeNull();
      expect(screen.getByText(msg("applications-week-none"))).toBeInTheDocument();
    });

    it("Highlight draws no section the week has no rows for", async () => {
      vi.mocked(api.week).mockResolvedValue(week({ moved: busy().moved }));
      show(cards, "/pipeline/week?only=interviewing&show=highlight");

      const moved = within(await screen.findByRole("region", { name: msg("applications-week-moved") }));
      expect(items(moved)).toHaveLength(4);
      expect(screen.getAllByRole("region")).toHaveLength(1);
    });

    it("Highlight keeps every row and its section, and fades what does not match", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards, "/pipeline/week?only=applied&show=highlight");

      const moved = within(await screen.findByRole("region", { name: msg("applications-week-moved") }));
      expect(items(moved).map((r) => r.dataset.match)).toEqual(["true", "false", "false", "true"]);
      expect(items(within(region(msg("applications-week-still"))!)).map((r) => r.dataset.match)).toEqual(["false"]);
      expect(items(within(region(msg("applications-week-due"))!)).map((r) => r.dataset.match))
        .toEqual(["false", "false", "false"]);
      expect(document.querySelector(".app-week")).toHaveAttribute("data-highlight");
    });

    it("searches every section by company and title, and says when nothing matches", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards, "/pipeline/week?q=linear");

      const still = within(await screen.findByRole("region", { name: msg("applications-week-still") }));
      expect(items(still)).toHaveLength(1);
      expect(region(msg("applications-week-moved"))).toBeNull();
      expect(region(msg("applications-week-due"))).toBeNull();
      expect(screen.queryByText(msg("applications-no-matches"))).toBeNull();

      await userEvent.clear(screen.getByRole("searchbox"));
      await userEvent.type(screen.getByRole("searchbox"), "nobody");

      expect(await screen.findByText(msg("applications-no-matches"))).toBeInTheDocument();
      // The counts stay: they are the week's, and a way back to it.
      expect(screen.getByRole("list", { name: msg("applications-week-entered-label") })).toBeInTheDocument();
    });

    it("offers in Filters only what the week holds, and keeps a stage that is on though nothing moved there", async () => {
      vi.mocked(api.week).mockResolvedValue(busy());
      show(cards, "/pipeline/week?only=offer");

      await screen.findByText(msg("applications-no-matches"));
      await userEvent.click(screen.getByRole("button", { name: msg("shared-filters-count", { count: 1 }) }));

      const group = (name: string) => within(screen.getByRole("group", { name }))
        .getAllByRole("checkbox").map((box) => [box.getAttribute("aria-label"), (box as HTMLInputElement).checked]);
      expect(group(msg("applications-week-filter-moved"))).toEqual([
        [msg("taxonomy-stage-researching"), false],
        [msg("taxonomy-stage-applied"), false],
        [msg("taxonomy-stage-interviewing"), false],
        [msg("taxonomy-stage-offer"), true],
      ]);
      expect(group(msg("applications-week-filter-due"))).toEqual([
        [msg("applications-quick-overdue"), false],
        [msg("applications-week-due-steps"), false],
        [msg("applications-week-due-interviews"), false],
      ]);
      // The counts line holds the stages the week's moves went into, and the one on.
      expect(count(msg("taxonomy-stage-offer"), 0)).toHaveAttribute("aria-pressed", "true");
    });
  });
});

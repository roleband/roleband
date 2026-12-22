import { beforeEach, describe, expect, it } from "vitest";
import type { Job } from "../../api";
import { readViewChoices } from "../../hooks/viewChoicesRead";
import { applicationCardFixture as card, jobFixture } from "../../test/fixtures";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import {
  DEFAULT_LAYOUT,
  moveColumn,
  placeColumn,
  placedBand,
  changeListLayout,
  readListLayout,
  readSort,
  sortRows,
  stepColumn,
  writeSort,
  yearlyBase,
  type ListColumn,
  type ListRow,
} from "./listRows";

/* The List's rules: rows in the board's order read as Considering reads
 * down, and no column states a stage, since every row is in Considering; any other
 * sort keeps rows that lack the fact at the end, whichever way it runs; the
 * sort lives in the address and the default writes nothing; a level the
 * posting does not state is never shown; the columns' order and the hidden
 * set are this browser's, with a default, and the role never hides. */

const NOW = new Date("2026-11-04T12:00:00Z");
const days = (n: number) => new Date(NOW.getTime() + n * 86_400_000).toISOString();
const name = (slug: string) => ({ a: "Anthropic", n: "Notion", s: "Stripe" })[slug] ?? slug;
const job = (overrides: Partial<Job>): Job => ({ ...jobFixture, ...overrides });
const row = (overrides: Parameters<typeof card>[0], posting?: Partial<Job>): ListRow => {
  const c = card(overrides);
  return { card: c, job: posting ? job({ id: c.job_id, ...posting }) : undefined };
};
const order = (rows: ListRow[]) => rows.map((r) => r.card.job_id);

describe("sorting the List", () => {
  it("by the board's order, as the Considering column orders its cards", () => {
    const rows = [
      row({ job_id: 1, last_activity_at: days(-1) }),
      row({ job_id: 2, last_activity_at: days(-5) }),
      row({ job_id: 3, last_activity_at: days(-9), next_action: "Call", next_action_due: days(-1) }),
    ];
    // Overdue first, then the latest activity.
    expect(order(sortRows(rows, "board", "asc", NOW, name))).toEqual([3, 1, 2]);
    expect(order(sortRows(rows, "board", "desc", NOW, name))).toEqual([2, 1, 3]);
  });

  it("has no stage column: a row is always in Considering", () => {
    expect(DEFAULT_LAYOUT.order).not.toContain("stage");
  });

  it("keeps a row without the fact at the end, ascending and descending", () => {
    const rows = [
      row({ job_id: 1 }, { posted_base: { min: 200_000, max: 250_000, period: "year", currency: "USD" } }),
      row({ job_id: 2 }),
      row({ job_id: 3 }, { posted_base: null, comp_base_median: 300_000 }),
    ];
    expect(order(sortRows(rows, "pay", "desc", NOW, name))).toEqual([3, 1, 2]);
    expect(order(sortRows(rows, "pay", "asc", NOW, name))).toEqual([1, 3, 2]);
  });

  it("by role, by the company's name and then the title, not by the slug", () => {
    const rows = [
      row({ job_id: 1, company: "s", title: "B" }),
      row({ job_id: 2, company: "a", title: "Z" }),
      row({ job_id: 3, company: "s", title: "A" }),
      row({ job_id: 4, company: "n", title: "A" }),
    ];
    expect(order(sortRows(rows, "role", "asc", NOW, name))).toEqual([2, 4, 3, 1]);
  });

  it("by the posting's age, keeping a row that shows no age at the end", () => {
    const rows = [
      row({ job_id: 1 }, { listed_days: 4 }),
      row({ job_id: 2, posting_status: "closed" }, { listed_days: 1 }),
      row({ job_id: 3 }, { listed_days: 20 }),
      row({ job_id: 4, company_unfollowed: true }, { listed_days: 2 }),
    ];
    // The closed row and the unscanned one say so in place of their age, so
    // neither takes the place its hidden number would give it.
    expect(order(sortRows(rows, "posting", "asc", NOW, name))).toEqual([1, 3, 2, 4]);
    expect(order(sortRows(rows, "posting", "desc", NOW, name))).toEqual([3, 1, 2, 4]);
  });

  it("by next step, the soonest due first, a row with nothing due last", () => {
    const rows = [
      row({ job_id: 1, next_action: "Later", next_action_due: days(5) }),
      row({ job_id: 2 }),
      row({ job_id: 3, next_action: "Overdue", next_action_due: days(-2) }),
    ];
    expect(order(sortRows(rows, "next", "asc", NOW, name))).toEqual([3, 1, 2]);
  });
});

describe("the sort in the address", () => {
  it("reads the default when the address names none, or names one it does not know", () => {
    expect(readSort(new URLSearchParams())).toEqual({ sort: "board", order: "asc" });
    expect(readSort(new URLSearchParams("sort=salary&order=up"))).toEqual({ sort: "board", order: "asc" });
    // A link from when the List had a stage column opens on the default.
    expect(readSort(new URLSearchParams("sort=stage&order=desc"))).toEqual({ sort: "board", order: "desc" });
    expect(readSort(new URLSearchParams("sort=pay"))).toEqual({ sort: "pay", order: "desc" });
  });

  it("writes nothing for the default, and keeps the filter beside it", () => {
    const filtered = new URLSearchParams("q=stripe");
    expect(writeSort(filtered, "pay", "asc").toString()).toBe("q=stripe&sort=pay&order=asc");
    expect(writeSort(new URLSearchParams("q=stripe&sort=pay&order=asc"), "board", "asc").toString()).toBe("q=stripe");
  });
});

describe("a posting's facts", () => {
  it("shows no level for a posting that states none, or one no band maps", () => {
    expect(placedBand(job({ level_band: "senior", level_basis: "title" }))).toBe("senior");
    expect(placedBand(job({ level_band: "mid", level_basis: "none" }))).toBeNull();
    expect(placedBand(job({ level_band: "mid", level_basis: "unmapped" }))).toBeNull();
    expect(placedBand(undefined)).toBeNull();
  });

  it("orders pay by a yearly figure, never an hourly one taken as a salary", () => {
    expect(yearlyBase(job({ posted_base: { min: 90, max: 120, period: "hour", currency: "USD" }, comp_base_median: null }))).toBeNull();
    expect(yearlyBase(job({ posted_base: { min: 90, max: 120, period: "hour", currency: "USD" }, comp_base_median: 180_000 }))).toBe(180_000);
  });
});

describe("the columns' layout kept with the person's settings", () => {
  let server: ReturnType<typeof fakeViewChoiceServer>;
  beforeEach(async () => {
    server = fakeViewChoiceServer();
    await readViewChoices();
  });
  const holding = async (layout: unknown) => {
    fakeViewChoiceServer({ "pipeline.list-layout": layout });
    await readViewChoices();
  };

  it("starts with the role first and the next step, priority and last activity hidden", () => {
    expect(readListLayout()).toEqual(DEFAULT_LAYOUT);
    expect(readListLayout().order[0]).toBe("role");
    // Work that has not started yet: left to the reader to add.
    expect(readListLayout().hidden).toEqual(["next", "priority", "activity"]);
    expect(readListLayout().hidden).not.toContain("saved");
  });

  it("remembers an order and a hidden set, saves them, and never hides the role", async () => {
    const order = moveColumn(DEFAULT_LAYOUT.order, "pay", "role");
    changeListLayout(() => ({ order, hidden: ["role", "location"] }));
    expect(readListLayout()).toEqual({ order, hidden: ["location"] });
    expect(readListLayout().order.slice(0, 2)).toEqual(["pay", "role"]);
    await new Promise((done) => setTimeout(done, 0));
    expect(server.saved()).toEqual({ "pipeline.list-layout": { order, hidden: ["location"] } });
  });

  it("changes the layout the person saved when it is read late, not the first layout", async () => {
    const order = moveColumn(DEFAULT_LAYOUT.order, "pay", "role");
    server = fakeViewChoiceServer({ "pipeline.list-layout": { order, hidden: ["location"] } });
    changeListLayout((was) => ({ ...was, hidden: [...was.hidden, "level"] }));
    await new Promise((done) => setTimeout(done, 0));
    expect(server.saved()).toEqual({ "pipeline.list-layout": { order, hidden: ["level", "location"].sort((a, b) =>
      order.indexOf(a as never) - order.indexOf(b as never)) } });
  });

  it("makes a saved layout whole: unknown names go, repeats count once, a missing column comes back in its place", async () => {
    await holding({
      order: ["pay", "salary", "role", "pay", "stage", "location", "level", "next", "posting", "priority", "in_stage"],
      hidden: ["salary", "stage", "next"],
    });
    const { order, hidden } = readListLayout();
    // Columns the List no longer has (stage, days in stage) go; the day the
    // role was saved and its last activity come back where they first stand.
    expect(order).toEqual(["pay", "role", "location", "level", "next", "saved", "posting", "priority", "activity"]);
    expect(hidden).toEqual(["next"]);
  });

  it("falls back to the first layout when what was saved is something else", async () => {
    await holding(["priority"]);
    expect(readListLayout()).toEqual(DEFAULT_LAYOUT);
    await holding({ order: "pay" });
    expect(readListLayout()).toEqual(DEFAULT_LAYOUT);
  });
});

describe("moving a column", () => {
  it("lands beside the column it was dropped on, in whichever order that is", () => {
    const saved = { order: ["pay", "role", "location", "level", "posting"] as ListColumn[], hidden: ["location"] as ListColumn[] };
    expect(placeColumn(saved, "posting", "role", "after")).toEqual(["pay", "role", "location", "posting", "level"]);
    expect(placeColumn(saved, "posting", "role", "before")).toEqual(["pay", "posting", "role", "location", "level"]);
    expect(placeColumn(saved, "pay", "posting", "after")).toEqual(["role", "location", "level", "posting", "pay"]);
  });

  const order = ["role", "level", "pay", "location"] as const;

  it("puts it before the column it is dropped on, or last", () => {
    expect(moveColumn(order, "pay", "role")).toEqual(["pay", "role", "level", "location"]);
    expect(moveColumn(order, "role", null)).toEqual(["level", "pay", "location", "role"]);
    expect(moveColumn(order, "level", "level")).toEqual([...order]);
  });

  it("steps over hidden columns, so one step is one place the reader sees", () => {
    const layout = { order: [...order], hidden: ["level" as const] };
    expect(stepColumn(layout, "pay", -1)).toEqual(["pay", "role", "level", "location"]);
    expect(stepColumn(layout, "role", 1)).toEqual(["level", "pay", "role", "location"]);
    // The ends do not move further.
    expect(stepColumn(layout, "role", -1)).toEqual([...order]);
    expect(stepColumn(layout, "location", 1)).toEqual([...order]);
  });
});

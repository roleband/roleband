import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../../api";
import { companyName } from "../../../format";
import { msg } from "../../../test/msg";
import type { ActivityEntry, ActivityPage } from "../../../api/agentActivity";
import { ActivityScreen } from "./ActivityScreen";
import { byDay, dayHeading } from "./ActivityList";

/* Behaviour contracts for the Activity screen. The api is mocked at the
 * boundary; every assertion is about what the reader sees or what the
 * server was asked. */

vi.mock("../../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api")>()),
  api: { agentActivity: vi.fn(), agentActivityEntry: vi.fn() },
}));

const HOUR = 3_600_000;
// Entries are placed before today's local noon, not before the wall clock, so
// "today" and "yesterday" hold at any hour the suite runs.
const NOON = new Date(new Date().setHours(12, 0, 0, 0)).getTime();
const ago = (hours: number) => new Date(NOON - hours * HOUR).toISOString();

function entry(over: Partial<ActivityEntry> & { id: number }): ActivityEntry {
  return {
    occurred_at: ago(0),
    operation: "opportunities.search",
    kind: "read",
    categories: ["public_posting"],
    action_group: null,
    refusal: null,
    summary: "Read postings",
    subject: { topic: "read.public_posting" },
    changes: [],
    host: "claude-code",
    ...over,
  };
}

const MOVED = entry({
  id: 3,
  occurred_at: ago(0.1),
  operation: "pursuits.patch",
  kind: "change",
  categories: ["private_pursuit", "public_posting"],
  action_group: "tracking_progress",
  summary: "Moved Design Lead at contoso to interviewing",
  subject: { topic: "pursuit.moved", title: "Design Lead", company: "contoso", stage: "interviewing" },
  changes: [
    { field: "stage", before: "applied", after: "interviewing" },
    { field: "next_action", before: null, after: "Portfolio review" },
  ],
});
const REFUSED = entry({
  id: 2,
  occurred_at: ago(0.2),
  operation: "offer.get",
  kind: "refused",
  categories: ["offer"],
  refusal: "category_disabled",
  summary: "Asked for your offer",
  subject: { topic: "refused.category", category: "offer" },
});
const READ = entry({ id: 1, occurred_at: ago(30), subject: { topic: "read.public_posting", count: 42 } });

function page(over: Partial<ActivityPage> = {}): ActivityPage {
  return { items: [MOVED, REFUSED, READ], next_cursor: null, ...over };
}

const lastParams = () => {
  const calls = vi.mocked(api.agentActivity).mock.calls;
  return calls[calls.length - 1]?.[0];
};

function renderScreen(initial = "/settings/intelligence/activity") {
  return render(
    <MemoryRouter initialEntries={[initial]}>
      <ActivityScreen />
    </MemoryRouter>,
  );
}

const MOVED_TEXT = msg("activity-moved-role", {
  title: "Design Lead", company: "contoso", stage: msg("taxonomy-stage-interviewing"),
});
const ASKED_OFFER = msg("activity-asked-offer");
const entries = () => screen.getByRole("region", { name: msg("activity-list") });
const rows = () => within(entries()).getAllByRole("link");
const inspector = () => screen.getByRole("complementary", { name: msg("activity-inspector") });
const shownInspector = () => screen.findByRole("complementary", { name: msg("activity-inspector") });
const button = (name: string) => screen.getByRole("button", { name });
const range = (first: number, last: number) => msg("activity-page-range", { first, last });

beforeEach(() => {
  vi.mocked(api.agentActivity).mockReset();
  vi.mocked(api.agentActivity).mockResolvedValue(page());
  vi.mocked(api.agentActivityEntry).mockReset();
});

describe("ActivityScreen: the list", () => {
  it("says each entry from its facts, with a tag for what it is", async () => {
    renderScreen();
    await screen.findByText("Design Lead", { selector: "b *" });
    const [moved, refused, read] = rows();
    expect(moved).toHaveTextContent(MOVED_TEXT);
    expect(moved).toHaveTextContent(msg("activity-group-tracking-progress"));
    expect(refused).toHaveTextContent(ASKED_OFFER);
    expect(within(refused).getByText(msg("activity-tag-not-shared"))).toBeInTheDocument();
    expect(read).toHaveTextContent(msg("activity-read-postings-count", { count: 42 }));
    expect(within(read).getByText(msg("activity-category-postings"))).toBeInTheDocument();
  });

  it("says an app drafted a role's offer notes, and shows the person's words it replaced", async () => {
    const noted = entry({
      id: 4,
      operation: "offer.notes.patch",
      kind: "change",
      categories: ["offer", "private_pursuit", "public_posting"],
      action_group: "tracking_progress",
      summary: "Drafted the offer notes for Design Lead at contoso",
      subject: { topic: "offer.noted", title: "Design Lead", company: "contoso" },
      changes: [{ field: "notes", before: "Mine: ask about remote", after: "Ask for the posted top" }],
    });
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [noted] }));
    renderScreen();
    await screen.findByText("Design Lead", { selector: "b *" });

    const [row] = rows();
    expect(row).toHaveTextContent(
      msg("activity-drafted-offer-notes-role", { title: "Design Lead", company: companyName("contoso") }),
    );
    // The first entry is open: the person's own words are there, struck through, to put back.
    const changed = within(inspector()).getByLabelText(msg("activity-what-changed"));
    expect(within(changed).getByText("Mine: ask about remote").closest("s")).not.toBeNull();
    expect(within(changed).getByText("Ask for the posted top").closest("s")).toBeNull();
  });

  it("says an app drafted offer notes without naming a role it was not shown", async () => {
    const noted = entry({
      id: 4,
      operation: "offer.notes.patch",
      kind: "change",
      categories: ["offer", "private_pursuit"],
      action_group: "tracking_progress",
      summary: "stored sentence the screen never shows",
      subject: { topic: "offer.noted" },
      changes: [{ field: "notes", before: null, after: "Ask for the posted top" }],
    });
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [noted] }));
    renderScreen();
    await screen.findAllByText(msg("activity-drafted-offer-notes"));

    const [row] = rows();
    expect(row).toHaveTextContent(msg("activity-drafted-offer-notes"));
    expect(within(inspector()).getByRole("heading", { level: 2 })).toHaveTextContent(
      msg("activity-drafted-offer-notes"),
    );
    expect(row).not.toHaveTextContent("stored sentence the screen never shows");
  });

  it("counts what an app kept of what the person told it, and what it forgot", async () => {
    const told = (id: number, topic: string, count: number) => entry({
      id,
      operation: topic === "told.kept" ? "told.save" : "told.forget",
      kind: "change",
      categories: ["private_pursuit", "candidate"],
      action_group: "keeping_findings",
      summary: "stored sentence the screen never shows",
      subject: { topic, count },
    });
    vi.mocked(api.agentActivity).mockResolvedValue(page({
      items: [told(9, "told.kept", 2), told(8, "told.kept", 0), told(7, "told.forgotten", 1)],
    }));
    renderScreen();
    await screen.findAllByText(msg("activity-kept-told", { count: 2 }));

    const [kept, nothingNew, forgot] = rows();
    expect(kept).toHaveTextContent(msg("activity-kept-told", { count: 2 }));
    expect(kept).toHaveTextContent(msg("activity-group-keeping-findings"));
    expect(nothingNew).toHaveTextContent(msg("activity-kept-told-none"));
    expect(forgot).toHaveTextContent(msg("activity-forgot-told", { count: 1 }));
    expect(entries()).not.toHaveTextContent("stored sentence the screen never shows");
  });

  it("groups the entries under one heading per day, newest first", async () => {
    renderScreen();
    await screen.findByText(ASKED_OFFER);
    const headings = within(entries()).getAllByRole("heading", { level: 2 });
    expect(headings).toHaveLength(2);
    expect(headings[0].textContent?.startsWith(msg("activity-day-today"))).toBe(true);
    expect(headings[1].textContent?.startsWith(msg("activity-day-yesterday"))).toBe(true);
  });

  it("says why an app's own access was refused, and never the stored sentence", async () => {
    const refused = (id: number, state: string, summary: string) =>
      entry({ id, kind: "refused", refusal: `credential_${state}`, summary, subject: { topic: "refused.credential", state } });
    vi.mocked(api.agentActivity).mockResolvedValue(page({
      items: [
        refused(9, "pending", "stored pending"),
        refused(8, "revoked", "stored revoked"),
        refused(7, "unknown", "stored unknown"),
        // A state this screen has no words for reads as the safest one, not as a pending app.
        refused(6, "later", "stored later"),
      ],
    }));
    renderScreen();
    await screen.findByText(range(1, 4));
    const [pending, revoked, unknown, later] = rows();
    expect(pending).toHaveTextContent(msg("activity-refused-credential", { state: "pending" }));
    expect(revoked).toHaveTextContent(msg("activity-refused-credential", { state: "revoked" }));
    expect(unknown).toHaveTextContent(msg("activity-refused-credential", { state: "unknown" }));
    expect(later).toHaveTextContent(msg("activity-refused-credential", { state: "unknown" }));
    expect(entries()).not.toHaveTextContent(/stored/);
  });

  it("falls back to the stored sentence for a topic it has no words for", async () => {
    vi.mocked(api.agentActivity).mockResolvedValue(page({
      items: [entry({ id: 9, summary: "Ran something new", subject: { topic: "later.topic" } })],
    }));
    renderScreen();
    await screen.findByText(range(1, 1));
    expect(rows()[0]).toHaveTextContent("Ran something new");
  });

  it("says what an assistant did to a next step, by what it did and to which role", async () => {
    const role = { title: "Design Lead", company: "contoso" };
    const step = (id: number, action: string) => entry({
      id, operation: `steps.${action}`, kind: "change", action_group: "tracking_progress",
      summary: "stored sentence", subject: { topic: "pursuit.step", ...role, action, step: "Send the portfolio" },
    });
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [step(4, "add"), step(3, "done"), step(2, "undo"), step(1, "edit")] }));
    renderScreen();
    await screen.findByText(range(1, 4));
    expect(rows().map((row) => row.textContent)).toEqual([
      expect.stringContaining(msg("activity-step-role", { ...role, action: "add" })),
      expect.stringContaining(msg("activity-step-role", { ...role, action: "done" })),
      expect.stringContaining(msg("activity-step-role", { ...role, action: "undo" })),
      expect.stringContaining(msg("activity-step-role", { ...role, action: "edit" })),
    ]);
    expect(within(entries()).queryByText("stored sentence")).toBeNull();
  });

  it("says when nothing matches the filters, and when there is nothing yet", async () => {
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [] }));
    renderScreen("/settings/intelligence/activity?kind=refused");
    expect(await screen.findByText(msg("activity-empty-body", { choice: "yes" }))).toBeInTheDocument();
  });
});

describe("ActivityScreen: the inspector", () => {
  it("shows the first entry until another is picked, the old value struck through", async () => {
    renderScreen();
    await screen.findByText(ASKED_OFFER);
    expect(rows()[0]).toHaveAttribute("aria-current", "true");
    expect(rows()[1]).not.toHaveAttribute("aria-current");

    const panel = inspector();
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent(MOVED_TEXT);
    const changed = within(panel).getByLabelText(msg("activity-what-changed"));
    expect(within(changed).getByText(msg("taxonomy-stage-applied")).closest("s")).not.toBeNull();
    expect(changed).toHaveTextContent(msg("taxonomy-stage-interviewing"));
    // A field the record did not have shows only its new value.
    expect(within(changed).getByText("Portfolio review").closest("s")).toBeNull();
    expect(within(panel).getByText("pursuits.patch").tagName).toBe("CODE");
    expect(panel).toHaveTextContent(msg("activity-category-progress-and-notes"));
    expect(panel).toHaveTextContent(msg("activity-category-postings"));
    expect(panel).toHaveTextContent(msg("activity-group-tracking-progress"));
  });

  /* A batch of duplicate verdicts names each pair and says its state in the
     reader's words. The stored status means different things on the two kinds
     of pair: `confirmed` is the same role on a lineage pair, related roles on a
     twin pair. */
  it("says a batch of duplicate verdicts, and each pair's state by its kind", async () => {
    const batch = entry({
      id: 21,
      operation: "duplicates.decide",
      kind: "change",
      action_group: "tuning_radar",
      summary: "stored sentence",
      subject: { topic: "duplicates.decided", decided: 2, left: 1 },
      changes: [
        { field: "lineage-12", before: "pending", after: "confirmed" },
        { field: "twin-4", before: "pending", after: "confirmed" },
        { field: "lineage-13", before: "pending", after: "left_for_you" },
      ],
    });
    const onlyLeft = entry({
      id: 20, operation: "duplicates.decide", kind: "change", action_group: "tuning_radar",
      summary: "stored sentence", subject: { topic: "duplicates.decided", decided: 0, left: 3 },
    });
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [batch, onlyLeft] }));
    renderScreen();
    await screen.findByText(range(1, 2));
    const [both, left] = rows();
    expect(both).toHaveTextContent(msg("activity-decided-and-left-duplicates", { decided: 2, left: 1 }));
    expect(left).toHaveTextContent(msg("activity-left-duplicates", { left: 3 }));
    expect(left).not.toHaveTextContent(msg("activity-decided-duplicates", { decided: 0 }));

    const changed = within(inspector()).getByLabelText(msg("activity-what-changed"));
    const pairRow = (id: string) => within(changed).getByText(msg("activity-field-pair", { id })).parentElement as HTMLElement;
    expect(pairRow("12")).toHaveTextContent(msg("activity-pair-same"));
    expect(pairRow("4")).toHaveTextContent(msg("activity-pair-related"));
    expect(pairRow("13")).toHaveTextContent(msg("activity-pair-left-for-you"));
    expect(within(pairRow("12")).getByText(msg("activity-pair-undecided")).closest("s")).not.toBeNull();
    expect(changed).not.toHaveTextContent("confirmed");
  });

  it("opens a link to an entry on an older page on that entry, not on the newest", async () => {
    const older = entry({
      id: 77, occurred_at: ago(72), operation: "recipes.draft.save", kind: "change",
      summary: "Drafted a recipe for careers-fabrikam",
      subject: { topic: "recipe.drafted", recipe: "careers-fabrikam" },
      changes: [{ field: "draft", before: null, after: 3 }],
    });
    vi.mocked(api.agentActivityEntry).mockResolvedValue(older);
    renderScreen("/settings/intelligence/activity?entry=77");

    // The panel is replaced once the entry arrives: read it afresh each time.
    await waitFor(() => expect(within(inspector()).getByRole("heading", { level: 2 }))
      .toHaveTextContent(msg("activity-drafted-recipe", { recipe: "careers-fabrikam" })));
    expect(inspector()).not.toHaveTextContent(MOVED_TEXT);
    expect(within(inspector()).getByLabelText(msg("activity-what-changed"))).toBeInTheDocument();
    expect(vi.mocked(api.agentActivityEntry).mock.calls[0][0]).toBe(77);
    // The list is still the newest page, and no row on it claims the entry.
    expect(rows()).toHaveLength(3);
    for (const row of rows()) expect(row).not.toHaveAttribute("aria-current");
  });

  it("words an assistant's follow itself and shows the agreement the person gave, as they were shown it", async () => {
    const agreement = "Follow Google DeepMind?\n\nIts careers site limits automated collection.";
    vi.mocked(api.agentActivityEntry).mockResolvedValue(entry({
      id: 78, occurred_at: ago(5), operation: "companies.follow", kind: "change",
      summary: "engine words, not the screen's",
      subject: { topic: "company.followed", company: "google-deepmind" },
      changes: [{ field: "agreement", before: null, after: agreement }],
    }));
    renderScreen("/settings/intelligence/activity?entry=78");

    // The panel is replaced once the entry arrives: read it afresh each time.
    await waitFor(() => expect(within(inspector()).getByRole("heading", { level: 2 }))
      .toHaveTextContent(msg("activity-followed-company", { company: companyName("google-deepmind") })));
    expect(inspector()).not.toHaveTextContent("engine words");
    const changed = within(inspector()).getByLabelText(msg("activity-what-changed"));
    const row = within(changed).getByText(msg("activity-field-agreement")).parentElement as HTMLElement;
    expect(row).toHaveTextContent("Its careers site limits automated collection.");
  });

  it("names a company the screen did not know of yet by the name the entry carries, not its slug", async () => {
    // Followed after the screen loaded its company names: they hold no name for it.
    expect(companyName("veterinary-practice-partners")).toBe("veterinary-practice-partners");
    vi.mocked(api.agentActivityEntry).mockResolvedValue(entry({
      id: 79, occurred_at: ago(5), operation: "companies.unfollow", kind: "change",
      summary: "engine words, not the screen's",
      subject: { topic: "company.unfollowed", company: "veterinary-practice-partners", name: "Veterinary Practice Partners" },
      changes: [],
    }));
    renderScreen("/settings/intelligence/activity?entry=79");

    await waitFor(() => expect(within(inspector()).getByRole("heading", { level: 2 }))
      .toHaveTextContent(msg("activity-unfollowed-company", { company: "Veterinary Practice Partners" })));
    expect(inspector()).not.toHaveTextContent("veterinary-practice-partners");
  });

  it("says so when a link names an entry the log does not hold, and shows no other", async () => {
    vi.mocked(api.agentActivityEntry).mockRejectedValue(new ApiError("gone", 404, "activity-entry-not-found"));
    renderScreen("/settings/intelligence/activity?entry=999");

    expect(await within(await shownInspector()).findByText(msg("activity-entry-missing"))).toBeInTheDocument();
    // The result is said in the live region that said it was loading.
    expect(within(inspector()).getByRole("status")).toHaveTextContent(msg("activity-entry-missing"));
    expect(within(inspector()).queryByRole("heading")).toBeNull();
    for (const row of rows()) expect(row).not.toHaveAttribute("aria-current");
  });

  it("shows a linked entry beside an empty list, and says so when there is none", async () => {
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: [] }));
    vi.mocked(api.agentActivityEntry).mockResolvedValue(READ);
    const first = renderScreen("/settings/intelligence/activity?entry=1");
    await waitFor(() => expect(within(inspector()).getByRole("heading", { level: 2 }))
      .toHaveTextContent(msg("activity-read-postings-count", { count: 42 })));
    // The list column still says it is empty.
    expect(screen.getByText(msg("activity-empty-title", { choice: "no" }))).toBeInTheDocument();
    first.unmount();

    vi.mocked(api.agentActivityEntry).mockRejectedValue(new ApiError("gone", 404, "activity-entry-not-found"));
    renderScreen("/settings/intelligence/activity?entry=999");
    expect(await within(await shownInspector()).findByText(msg("activity-entry-missing"))).toBeInTheDocument();
    expect(screen.getByText(msg("activity-empty-title", { choice: "no" }))).toBeInTheDocument();
  });

  it("reads nothing more for an entry on the loaded page", async () => {
    renderScreen("/settings/intelligence/activity?entry=2");
    expect(await within(await shownInspector()).findByRole("heading", { level: 2 })).toHaveTextContent(ASKED_OFFER);
    expect(rows()[1]).toHaveAttribute("aria-current", "true");
    expect(api.agentActivityEntry).not.toHaveBeenCalled();
  });

  it("follows the picked row, and says what a refusal asked for", async () => {
    const user = userEvent.setup();
    renderScreen();
    await screen.findByText(ASKED_OFFER);
    await user.click(rows()[1]);
    expect(rows()[1]).toHaveAttribute("aria-current", "true");
    expect(rows()[0]).not.toHaveAttribute("aria-current");
    const panel = inspector();
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent(ASKED_OFFER);
    expect(within(panel).queryByLabelText(msg("activity-what-changed"))).toBeNull();
    expect(within(panel).getByText(msg("activity-fact-asked-for"))).toBeInTheDocument();
    expect(within(panel).queryByText(msg("activity-fact-group"))).toBeNull();
  });
});

describe("ActivityScreen: filters and pages", () => {
  it("asks for the last 30 days by default, from the reader's midnight", async () => {
    renderScreen();
    await screen.findByText(ASKED_OFFER);
    const now = new Date();
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 29).toISOString();
    expect(lastParams()).toMatchObject({ kind: "all", category: null, since: midnight, cursor: null, q: null });
    expect(button(msg("activity-kind-all"))).toHaveAttribute("aria-pressed", "true");
  });

  it("moves the range on at the reader's midnight while the screen stays open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.setSystemTime(new Date(2026, 10, 16, 23, 59, 30));
      renderScreen("/settings/intelligence/activity?range=today");
      await screen.findByText(ASKED_OFFER);
      expect(lastParams()).toMatchObject({ since: new Date(2026, 10, 16).toISOString() });

      await vi.advanceTimersByTimeAsync(60_000);
      await waitFor(() => expect(lastParams()).toMatchObject({ since: new Date(2026, 10, 17).toISOString() }));
    } finally {
      vi.useRealTimers();
    }
  });

  it("moves the range on after a night the computer slept through, when no timer ran", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.setSystemTime(new Date(2026, 10, 16, 22));
      renderScreen("/settings/intelligence/activity?range=today");
      await screen.findByText(ASKED_OFFER);
      // What the screen still draws of itself after opening is over before the lid shuts.
      await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
      vi.setSystemTime(new Date(2026, 10, 17, 8));
      await vi.advanceTimersByTimeAsync(60_000);
      await waitFor(() => expect(lastParams()).toMatchObject({ since: new Date(2026, 10, 17).toISOString() }));
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks the server for one kind, one kind of data and a span of days", async () => {
    const user = userEvent.setup();
    renderScreen();
    await screen.findByText(ASKED_OFFER);

    await user.click(button(msg("activity-kind-refused")));
    expect(button(msg("activity-kind-refused"))).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(lastParams()).toMatchObject({ kind: "refused" }));

    await user.click(button(msg("activity-category-any")));
    await user.click(await screen.findByRole("radio", { name: msg("activity-category-offer") }));
    await waitFor(() => expect(lastParams()).toMatchObject({ kind: "refused", category: "offer" }));

    await user.click(button(msg("activity-range-month")));
    await user.click(await screen.findByRole("radio", { name: msg("activity-range-all") }));
    await waitFor(() => expect(lastParams()).toMatchObject({ category: "offer", since: null }));
  });

  it("opens on one app's entries when the address names it, and lets that go", async () => {
    const user = userEvent.setup();
    renderScreen("/settings/intelligence/activity?app=codex");
    await screen.findByText(ASKED_OFFER);
    expect(lastParams()).toMatchObject({ host: "codex" });
    // The button names the app it keeps, so the reader can see why the list is short.
    await user.click(button(msg("ai-assistants-card-app-codex-app")));
    await user.click(await screen.findByRole("radio", { name: msg("activity-app-any") }));
    await waitFor(() => expect(lastParams()).toMatchObject({ host: null }));
    await user.click(button(msg("activity-app-any")));
    await user.click(await screen.findByRole("radio", { name: msg("ai-assistants-card-app-other-app") }));
    await waitFor(() => expect(lastParams()).toMatchObject({ host: "other" }));
  });

  it("reads an app the address cannot name as any app", async () => {
    renderScreen("/settings/intelligence/activity?app=gemini");
    await screen.findByText(ASKED_OFFER);
    expect(lastParams()).toMatchObject({ host: null });
    expect(button(msg("activity-app-any"))).toBeInTheDocument();
  });

  /* The clock is faked only once the screen has loaded, and without
     shouldAdvanceTime: real time leaking into the fake clock would blur the
     one millisecond this test turns on. */
  it("searches on the server 250 ms after the last keystroke, and not per keystroke", async () => {
    renderScreen();
    await screen.findByText(ASKED_OFFER);
    const field = screen.getByRole("searchbox", { name: msg("activity-search") });
    const calls = () => vi.mocked(api.agentActivity).mock.calls.length;
    const before = calls();
    vi.useFakeTimers();
    try {
      fireEvent.change(field, { target: { value: "cont" } });
      act(() => vi.advanceTimersByTime(200));
      // A keystroke inside the wait starts it again.
      fireEvent.change(field, { target: { value: "contoso" } });
      act(() => vi.advanceTimersByTime(249));
      expect(calls()).toBe(before);

      act(() => vi.advanceTimersByTime(1));
      expect(calls()).toBe(before + 1);
      expect(lastParams()).toMatchObject({ q: "contoso", cursor: null });
    } finally {
      vi.useRealTimers();
    }
  });

  it("pages older by the cursor it was given, back newer, and starts over on a filter", async () => {
    const user = userEvent.setup();
    const full = Array.from({ length: 50 }, (_, n) => entry({ id: 100 - n, occurred_at: ago(n / 100) }));
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: full, next_cursor: "older-1" }));
    renderScreen();
    expect(await screen.findByText(range(1, 50))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: msg("activity-newer") })).toBeNull();

    await user.click(button(msg("activity-older")));
    await waitFor(() => expect(lastParams()).toMatchObject({ cursor: "older-1" }));
    expect(await screen.findByText(range(51, 100))).toBeInTheDocument();

    await user.click(button(msg("activity-newer")));
    await waitFor(() => expect(lastParams()).toMatchObject({ cursor: null }));
    expect(await screen.findByText(range(1, 50))).toBeInTheDocument();

    await user.click(button(msg("activity-older")));
    await waitFor(() => expect(lastParams()).toMatchObject({ cursor: "older-1" }));
    await user.click(button(msg("activity-kind-changes")));
    await waitFor(() => expect(lastParams()).toMatchObject({ kind: "change", cursor: null }));
  });

  it("starts at the newest again on a filter it has paged before", async () => {
    const user = userEvent.setup();
    const full = Array.from({ length: 50 }, (_, n) => entry({ id: 100 - n, occurred_at: ago(n / 100) }));
    vi.mocked(api.agentActivity).mockResolvedValue(page({ items: full, next_cursor: "older-1" }));
    renderScreen();
    await screen.findByText(range(1, 50));
    await user.click(button(msg("activity-older")));
    await screen.findByText(range(51, 100));

    await user.click(button(msg("activity-kind-changes")));
    await waitFor(() => expect(lastParams()).toMatchObject({ kind: "change", cursor: null }));
    await user.click(button(msg("activity-kind-all")));
    await waitFor(() => expect(lastParams()).toMatchObject({ kind: "all", cursor: null }));
    expect(await screen.findByText(range(1, 50))).toBeInTheDocument();
  });

  it("offers no Older on the last page", async () => {
    renderScreen();
    await screen.findByText(range(1, 3));
    expect(screen.queryByRole("button", { name: msg("activity-older") })).toBeNull();
  });
});

describe("activity days", () => {
  it("runs a page's entries into days, and names today and yesterday", () => {
    const now = new Date(2026, 10, 16, 14, 0);
    const at = (day: number, hour: number) => new Date(2026, 10, day, hour).toISOString();
    const days = byDay([
      entry({ id: 4, occurred_at: at(16, 9) }),
      entry({ id: 3, occurred_at: at(16, 0) }),
      entry({ id: 2, occurred_at: at(15, 23) }),
      entry({ id: 1, occurred_at: at(13, 9) }),
    ]);
    expect(days.map((day) => day.items.map((item) => item.id))).toEqual([[4, 3], [2], [1]]);
    expect(dayHeading(at(16, 9), now).name).toBe("Today");
    expect(dayHeading(at(15, 23), now).name).toBe("Yesterday");
    expect(dayHeading(at(13, 9), now)).toEqual({ name: "Friday", date: "November 13" });
    expect(dayHeading(new Date(2025, 10, 13).toISOString(), now).date).toBe("November 13, 2025");
  });
});

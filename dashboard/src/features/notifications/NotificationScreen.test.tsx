import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type Notification, type NotificationList } from "../../api";
import { ApiError } from "../../api/transport";
import { ToastProvider } from "../../ui/Toast";
import { NotificationScreen, PAGE_SIZE } from "./NotificationScreen";
import { msg } from "../../test/msg";

/* Behaviour contracts for the normalized center:
 * the screen verb's rank and its undo, search as a server query, the offset
 * pager, and the filters as one register. The api is mocked at the boundary;
 * every assertion is about what the user sees or what the server was asked. */

const withProviders = (ui: ReactElement, initial = "/notifications") => (
  <ToastProvider>
    <MemoryRouter initialEntries={[initial]}>{ui}</MemoryRouter>
  </ToastProvider>
);

function item(over: Partial<Notification> & { id: number }): Notification {
  return {
    created_at: "2026-07-13T00:00:00Z",
    priority: "normal",
    category: "new_match",
    title: `Notification ${over.id}`,
    body: null,
    job_id: null,
    company: null,
    run_id: null,
    source_type: "event",
    read_at: null,
    dismissed_at: null,
    meta: {},
    ...over,
  };
}

function list(over: Partial<NotificationList> = {}): NotificationList {
  return {
    total: 2,
    limit: PAGE_SIZE,
    offset: 0,
    unread_count: 2,
    high_unread_count: 1,
    category_counts: { new_match: 1, sync_failed: 1 },
    items: [
      item({ id: 1, priority: "high", category: "sync_failed", title: "Scan failed", run_id: 7, source_type: "run" }),
      item({ id: 2, title: "New match at OpenAI", job_id: 101, company: "openai" }),
    ],
    ...over,
  };
}


vi.mock("../../context/JobWorkspace", () => ({ useJobActions: () => ({ openJob: vi.fn() }) }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => ({ refreshStats: vi.fn() }) }));
vi.mock("../../context/SyncState", () => ({ useSyncEpoch: () => ({ notificationVersion: 0 }) }));

vi.mock("../../api", () => ({
  api: {
    notifications: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    markNotificationsUnread: vi.fn(),
    markNotificationRead: vi.fn(),
    dismissNotification: vi.fn(),
    restoreNotification: vi.fn(),
    findCompanyBoard: vi.fn(),
    moveCompanyBoard: vi.fn(),
  },
}));

/** The last request the center made. */
const lastParams = () => {
  const calls = vi.mocked(api.notifications).mock.calls;
  return calls[calls.length - 1]?.[0];
};

describe("NotificationScreen — the screen verb", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockImplementation(async () => list());
  });

  it("is a ghost at the toolbar end, never a gold fill, and needs something unread", async () => {
    render(withProviders(<NotificationScreen />));
    const verb = await screen.findByRole("button", { name: "Mark all read" });
    expect(verb.className).toContain("ui-btn-ghost");
    // The toolbar rank: the band's action, not one more label in it.
    expect(verb.className).toContain("ui-btn-strong");
    expect(verb.className).not.toContain("ui-btn-primary");
    expect(verb.closest(".notif-toolbar")).not.toBeNull();
    expect(verb.closest(".page-hero")).toBeNull();
    expect(verb).toBeEnabled();
  });

  it("is disabled when nothing is unread", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => list({ unread_count: 0, high_unread_count: 0 }));
    render(withProviders(<NotificationScreen />));
    expect(await screen.findByRole("button", { name: "Mark all read" })).toBeDisabled();
  });

  /* A disabled control names its reason where
     a reader can see it, and a screen reader hears it as the control's
     description. A disabled button takes no focus, so a hover `title` reaches
     neither a keyboard nor a touch reader. */
  it("says why it is disabled, on screen and as its description", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => list({ unread_count: 0, high_unread_count: 0 }));
    render(withProviders(<NotificationScreen />));
    const verb = await screen.findByRole("button", { name: "Mark all read" });
    expect(verb).toHaveAccessibleDescription("Nothing unread");
    expect(screen.getByText("Nothing unread")).toBeVisible();
  });

  it("carries no reason while there is something to mark", async () => {
    render(withProviders(<NotificationScreen />));
    const verb = await screen.findByRole("button", { name: "Mark all read" });
    expect(verb).toBeEnabled();
    expect(verb).toHaveAccessibleDescription("");
    expect(screen.queryByText("Nothing unread")).not.toBeInTheDocument();
  });

  it("offers Undo in a toast, and Undo posts the server's ids back", async () => {
    vi.mocked(api.markAllNotificationsRead).mockResolvedValue({ updated: 2, undoable: true, ids: [1, 2] });
    vi.mocked(api.markNotificationsUnread).mockResolvedValue({ updated: 2 });
    render(withProviders(<NotificationScreen />));

    await userEvent.click(await screen.findByRole("button", { name: "Mark all read" }));
    expect(api.markAllNotificationsRead).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Marked 2 notifications read")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(api.markNotificationsUnread).toHaveBeenCalledWith([1, 2]);
  });

  it("offers no Undo when the clear was too large for the server to restore", async () => {
    /* Above the bulk-unread bound the server returns no ids at all, because a
       partial restore reported as success is worse than no undo. The toast must
       then say what happened and stop there: an Undo button here would post an
       over-length body, which the server refuses with a 422. */
    vi.mocked(api.markAllNotificationsRead).mockResolvedValue({
      updated: 900,
      undoable: false,
      ids: [],
    });
    render(withProviders(<NotificationScreen />));

    await userEvent.click(await screen.findByRole("button", { name: "Mark all read" }));
    expect(await screen.findByText("Marked 900 notifications read")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
    expect(api.markNotificationsUnread).not.toHaveBeenCalled();
  });

  it("puts the header on the shared hero with the title only, and carries no count anywhere", async () => {
    render(withProviders(<NotificationScreen />));
    await screen.findByRole("button", { name: "Mark all read" });
    const hero = document.querySelector(".page-hero")!;
    expect(hero.querySelector("h1")?.textContent).toBe("Notifications");
    expect(hero.querySelector("button")).toBeNull();
    expect(hero.querySelector("p")).toBeNull();
    expect(document.querySelector(".notif-toolbar .results-count")).toBeNull();
    expect(screen.queryByText(/notifications ·/)).toBeNull();
    /* A COUNT, which is what this test forbids — not the bare word. Rows carry
       an sr-only "unread" for assistive tech, and a plain
       /unread/ here would forbid that too, which is a different claim than the
       one this test is named for. */
    expect(screen.queryByText(/\d+\s*unread/)).toBeNull();
    expect(screen.queryByText(/high priority/)).toBeNull();
  });
});

describe("NotificationScreen — search", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockImplementation(async () => list());
  });

  /* The clock is faked only once the screen has loaded, and without
     shouldAdvanceTime: real time leaking into the fake clock would blur the
     one millisecond this test turns on. */
  it("asks the server 250 ms after the last keystroke, from the first page, and not per keystroke", async () => {
    render(withProviders(<NotificationScreen />));
    await screen.findByRole("button", { name: "Mark all read" });
    const field = screen.getByRole("searchbox", { name: "Search notifications" });
    const calls = () => vi.mocked(api.notifications).mock.calls.length;
    const before = calls();
    vi.useFakeTimers();
    try {
      fireEvent.change(field, { target: { value: "go" } });
      act(() => vi.advanceTimersByTime(200));
      // A keystroke inside the wait starts it again.
      fireEvent.change(field, { target: { value: "goo" } });
      act(() => vi.advanceTimersByTime(249));
      expect(calls()).toBe(before);

      act(() => vi.advanceTimersByTime(1));
      expect(calls()).toBe(before + 1);
      expect(lastParams()).toMatchObject({ q: "goo", offset: 0 });
    } finally {
      vi.useRealTimers();
    }
  });
});

/** The page the pager marks as current. */
const currentPage = async () => {
  const pages = await screen.findByRole("navigation", { name: msg("shared-pager-label") });
  return pages.querySelector("[aria-current=page]")?.textContent;
};

describe("NotificationScreen — paging", () => {
  beforeEach(() => vi.clearAllMocks());

  it("pages by offset and shows the pager only past one page", async () => {
    vi.mocked(api.notifications).mockImplementation(async (p) =>
      list({ total: 45, offset: p?.offset ?? 0 }),
    );
    render(withProviders(<NotificationScreen />));
    expect(await currentPage()).toBe("1");
    expect(screen.getByRole("button", { name: msg("shared-pager-page", { page: 3 }) })).toBeInTheDocument();
    expect(lastParams()).toMatchObject({ limit: PAGE_SIZE, offset: 0 });

    await userEvent.click(screen.getByRole("button", { name: msg("shared-pager-page", { page: 2 }) }));
    await waitFor(async () => expect(await currentPage()).toBe("2"));
    expect(lastParams()).toMatchObject({ offset: PAGE_SIZE });
    expect(screen.getByRole("button", { name: msg("shared-pager-page", { page: 1 }) })).toBeEnabled();
  });

  it("hides the pager when everything fits on one page", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => list({ total: 2 }));
    render(withProviders(<NotificationScreen />));
    await screen.findByRole("button", { name: "Mark all read" });
    expect(screen.queryByRole("navigation", { name: msg("shared-pager-label") })).toBeNull();
  });

  it("starts over on the first page when a lens changes", async () => {
    vi.mocked(api.notifications).mockImplementation(async (p) =>
      list({ total: 45, offset: p?.offset ?? 0 }),
    );
    render(withProviders(<NotificationScreen />));
    await userEvent.click(await screen.findByRole("button", { name: msg("shared-pager-page", { page: 3 }) }));
    await waitFor(async () => expect(await currentPage()).toBe("3"));

    // jsdom has no matchMedia: the register is in its folded home.
    await userEvent.click(screen.getByRole("button", { name: "Filters" }));
    await userEvent.click(screen.getByRole("button", { name: "Unread" }));
    await waitFor(() => expect(lastParams()).toMatchObject({ status: "unread", offset: 0 }));
    await waitFor(async () => expect(await currentPage()).toBe("1"));
  });

  it("steps back when the last row of the last page is dismissed", async () => {
    let total = 21;
    vi.mocked(api.notifications).mockImplementation(async (p) => {
      const offset = p?.offset ?? 0;
      const count = Math.max(0, Math.min(PAGE_SIZE, total - offset));
      return list({
        total,
        offset,
        items: Array.from({ length: count }, (_, i) => item({ id: offset + i + 1 })),
      });
    });
    vi.mocked(api.dismissNotification).mockImplementation(async () => {
      total = 20;
      return item({ id: 21, dismissed_at: "2026-07-13T01:00:00Z" });
    });
    render(withProviders(<NotificationScreen />));
    await userEvent.click(await screen.findByRole("button", { name: msg("shared-pager-page", { page: 2 }) }));
    await waitFor(async () => expect(await currentPage()).toBe("2"));

    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(lastParams()).toMatchObject({ offset: 0 }));
    // One page is left, so there is no pager to mark a page 2.
    await waitFor(() => expect(screen.queryByRole("navigation", { name: msg("shared-pager-label") })).toBeNull());
  });

  it("keeps a failed dismissal visible, reports it and can retry successfully", async () => {
    const notification = item({ id: 21, title: "A role worth pursuing" });
    vi.mocked(api.notifications).mockResolvedValue(list({ total: 1, items: [notification] }));
    let reject!: (error: Error) => void;
    vi.mocked(api.dismissNotification).mockReturnValueOnce(new Promise((_, no) => { reject = no; }));
    render(withProviders(<NotificationScreen />));
    await screen.findByText(notification.title);

    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "Dismiss" }));
    expect(api.dismissNotification).toHaveBeenCalledWith(21);
    expect(screen.getByText(notification.title)).toBeInTheDocument();
    await act(async () => { reject(new Error("offline")); });
    expect(await screen.findByText("Couldn't dismiss that notification. Try again.")).toBeInTheDocument();
    expect(screen.getByText(notification.title)).toBeInTheDocument();
    await waitFor(() => expect(api.notifications).toHaveBeenCalledTimes(2));

    vi.mocked(api.dismissNotification).mockResolvedValueOnce({ ...notification, dismissed_at: "2026-09-08T12:00:00Z" });
    vi.mocked(api.notifications).mockResolvedValueOnce(list({ total: 0, items: [], unread_count: 0 }));
    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByText(notification.title)).toBeNull());
    expect(api.dismissNotification).toHaveBeenCalledTimes(2);
  });

});

describe("NotificationScreen — the row's destructive verb", () => {
  beforeEach(() => vi.clearAllMocks());

  it("names the notification it removed and puts it back on Undo", async () => {
    /* The row verb is as careful as the bulk one beside it ("Mark all read"
       toasts with Undo). The toast has to name the row, because by the time it
       is read the row is gone from the list. */
    const notification = item({ id: 21, title: "A role worth pursuing" });
    const populated = list({ total: 1, unread_count: 1, items: [notification] });
    const emptied = list({ total: 0, unread_count: 0, items: [] });
    vi.mocked(api.notifications).mockResolvedValue(populated);
    vi.mocked(api.dismissNotification).mockResolvedValue({ ...notification, dismissed_at: "2026-09-08T12:00:00Z" });
    vi.mocked(api.restoreNotification).mockResolvedValue(notification);
    render(withProviders(<NotificationScreen />));
    await screen.findByText(notification.title);

    vi.mocked(api.notifications).mockResolvedValue(emptied);
    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByText(notification.title)).toBeNull());
    expect(
      await screen.findByText("\u201cA role worth pursuing\u201d removed from your notifications"),
    ).toBeInTheDocument();

    vi.mocked(api.notifications).mockResolvedValue(populated);
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(api.restoreNotification).toHaveBeenCalledWith(21);
    expect(await screen.findByText(notification.title)).toBeInTheDocument();
  });

  it("offers no way back it cannot honour: a failed restore says so", async () => {
    const notification = item({ id: 21, title: "A role worth pursuing" });
    vi.mocked(api.notifications).mockResolvedValue(list({ total: 1, items: [notification] }));
    vi.mocked(api.dismissNotification).mockResolvedValue({ ...notification, dismissed_at: "2026-09-08T12:00:00Z" });
    vi.mocked(api.restoreNotification).mockRejectedValue(new Error("offline"));
    render(withProviders(<NotificationScreen />));
    await screen.findByText(notification.title);

    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "Dismiss" }));
    await userEvent.click(await screen.findByRole("button", { name: "Undo" }));

    expect(await screen.findByText("Couldn't undo that. Try again.")).toBeInTheDocument();
  });
});

describe("NotificationScreen — a failed action says why", () => {
  /* The toast's second sentence is the failure's own explanation when its
     code has one, and "Try again." only when nothing explains it. */
  const gone = item({
    id: 77,
    category: "coverage",
    title: "Hex Technologies's careers page is gone",
    source_type: "binding",
    meta: { company: "hex-technologies", display: "Hex Technologies", cause: "board_missing" },
  });
  const board = {
    adapter: "ashby", board_token: "hex", board_region: null, roles: 36, shared: 30, found_by: "name", company: null,
  } as const;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockResolvedValue(list({ total: 1, items: [gone] }));
    vi.mocked(api.findCompanyBoard).mockResolvedValue({ candidate: board });
  });

  const tryToMove = async () => {
    render(withProviders(<NotificationScreen />));
    await userEvent.click(await screen.findByRole("button", { name: "Find new careers page" }));
    await userEvent.click(await screen.findByRole("button", { name: "Use this careers page" }));
    expect(api.moveCompanyBoard).toHaveBeenCalledWith("hex-technologies", board);
  };

  it("names the reason a known error code gives", async () => {
    vi.mocked(api.moveCompanyBoard).mockRejectedValue(
      new ApiError("careers page unreachable", 422, "careers-page-unreachable"),
    );
    await tryToMove();
    expect(await screen.findByText(
      "Couldn't use that careers page. That page isn't loading. Check the link, or try another.",
    )).toBeInTheDocument();
    expect(screen.queryByText(/Try again\.$/)).not.toBeInTheDocument();
  });

  it("ends with Try again. when the failure explains nothing", async () => {
    vi.mocked(api.moveCompanyBoard).mockRejectedValue(new Error("socket hang up"));
    await tryToMove();
    expect(await screen.findByText("Couldn't use that careers page. Try again.")).toBeInTheDocument();
    expect(screen.queryByText(/socket hang up/)).not.toBeInTheDocument();
  });
});

describe("NotificationScreen — the register", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockImplementation(async () => list());
  });

  it("carries the URL's lenses into the request and the controls, one value or many", async () => {
    render(
      withProviders(<NotificationScreen />, "/notifications?status=unread&priority=high&category=sync_failed&category=closed"),
    );
    await screen.findByRole("button", { name: "Mark all read" });
    expect(lastParams()).toMatchObject({ status: "unread", priority: "high", category: ["sync_failed", "closed"] });

    await userEvent.click(screen.getByRole("button", { name: /Filters · 4/ }));
    expect(screen.getByRole("button", { name: "Unread" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "High" })).toHaveAttribute("aria-pressed", "true");
    // A group at rest shows its chosen rows and wears its count on the headline.
    expect(screen.getByRole("checkbox", { name: "Scan failed" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Closed" })).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: "Scanning" })).toBeNull();
    expect(screen.getByRole("button", { name: "Scans · 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Roles · 1" })).toBeInTheDocument();
  });

  it("shows each category's count from the server, and a category toggle keeps the other group", async () => {
    vi.mocked(api.notifications).mockImplementation(async () =>
      list({ category_counts: { sync_failed: 3, closed: 8 } }),
    );
    render(withProviders(<NotificationScreen />, "/notifications?category=closed"));
    await screen.findByRole("button", { name: "Mark all read" });
    await userEvent.click(screen.getByRole("button", { name: /Filters/ }));
    await userEvent.click(screen.getByRole("button", { name: "Scans" }));
    const failed = screen.getByRole("checkbox", { name: "Scan failed" });
    expect(failed.closest(".check-row")?.querySelector(".cnt")?.textContent).toBe("3");

    await userEvent.click(failed);
    await waitFor(() =>
      expect(lastParams()).toMatchObject({ category: expect.arrayContaining(["closed", "sync_failed"]) }),
    );
  });

  /* The undo sits in the toolbar band, not inside the panel, and its scope
     is the Board's: every filter and lens, never the query. Two screens must
     not use the same words for two different scopes. */
  it("Reset all stands in the toolbar and takes back every lens, leaving the query", async () => {
    render(withProviders(<NotificationScreen />, "/notifications?status=unread&category=closed"));
    await screen.findByRole("button", { name: "Mark all read" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search notifications" }), "x");
    await waitFor(() => expect(lastParams()).toMatchObject({ q: "x" }));

    const reset = screen.getByRole("button", { name: "Reset all" });
    expect(reset.closest(".notif-toolbar")).not.toBeNull();
    expect(reset.closest(".notif-filters")).toBeNull();

    await userEvent.click(reset);
    await waitFor(() => expect(lastParams()).toMatchObject({ status: "all", category: [], q: "x" }));
    expect(screen.getByRole("searchbox", { name: "Search notifications" })).toHaveValue("x");
    expect(screen.queryByRole("button", { name: "Reset all" })).toBeNull();
  });

  it("a query alone is not a filter: no undo, no count on the folded opener", async () => {
    render(withProviders(<NotificationScreen />));
    await screen.findByRole("button", { name: "Mark all read" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search notifications" }), "openai");
    await waitFor(() => expect(lastParams()).toMatchObject({ q: "openai" }));
    expect(screen.queryByRole("button", { name: "Reset all" })).toBeNull();
    expect(screen.getByRole("button", { name: "Filters" })).toBeInTheDocument();
  });

  it("a query that matches nothing still says so — narrowing is wider than the register", async () => {
    vi.mocked(api.notifications).mockImplementation(async (params) =>
      params?.q ? list({ total: 0, items: [], unread_count: 0, high_unread_count: 0 }) : list(),
    );
    render(withProviders(<NotificationScreen />));
    await screen.findByRole("button", { name: "Mark all read" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search notifications" }), "zzz");
    expect(await screen.findByText("Nothing matches")).toBeInTheDocument();
  });

  it("names the unread state in words, not only in colour", async () => {
    /* `.notif-row.unread` is a tint plus an inset bar, and that bar's HUE also
       carries priority/state — so colour alone would carry read/unread AND
       something else. The Board marks viewed roles with an sr-only word; this
       asserts the notification feed matches, and that a READ row stays silent, which is
       what stops the word becoming decoration on every row. */
    vi.mocked(api.notifications).mockImplementation(async () =>
      list({
        unread_count: 1,
        high_unread_count: 0,
        items: [
          item({ id: 1, title: "Still unread", read_at: null }),
          item({ id: 2, title: "Already read", read_at: "2026-07-13T01:00:00Z" }),
        ],
      }),
    );
    render(withProviders(<NotificationScreen />));

    const unread = (await screen.findByText("Still unread")).closest("article");
    const read = screen.getByText("Already read").closest("article");
    expect(unread).not.toBeNull();
    expect(read).not.toBeNull();
    expect(
      within(unread as HTMLElement).getByText("unread"),
      "an unread row signals its state by colour alone",
    ).toBeInTheDocument();
    expect(
      within(read as HTMLElement).queryByText("unread"),
      "a read row claims to be unread",
    ).toBeNull();
  });
});

describe("NotificationScreen, a live scan", () => {
  /** A scan still collecting: its row's progress moves on the server, so the page re-reads. */
  const liveScan = item({
    id: 3,
    category: "sync_started",
    title: "Scan started",
    run_id: 9,
    source_type: "run",
    meta: {
      sync_state: "running",
      progress: {
        phase: "collecting", percent: 25, companies_total: 8, companies_collected: 4, companies_recorded: 0,
        companies_scraping: 4, companies_failed: 0, opportunities_detected: 312, opportunities_recorded: 0,
        opportunities_pending: 312,
      },
    },
  });

  let visibility: DocumentVisibilityState = "visible";
  const show = (state: DocumentVisibilityState) =>
    act(() => {
      visibility = state;
      document.dispatchEvent(new Event("visibilitychange"));
    });
  const flush = () => act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
  const tick = async (ms: number) => {
    act(() => vi.advanceTimersByTime(ms));
    await flush();
  };
  const reads = () => vi.mocked(api.notifications).mock.calls.length;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    visibility = "visible";
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
  });
  afterEach(() => {
    vi.useRealTimers();
    Reflect.deleteProperty(document, "visibilityState");
  });

  it("re-reads the page every 15 seconds while the page is visible, never while it is hidden, and at once on return", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => list({ total: 3, items: [...list().items, liveScan] }));
    render(withProviders(<NotificationScreen />));
    await flush();
    expect(screen.getByText("Scan started")).toBeVisible();
    const loaded = reads();

    // Visible: the first refresh comes one interval after the load, not at once.
    await tick(14_999);
    expect(reads()).toBe(loaded);
    await tick(1);
    expect(reads()).toBe(loaded + 1);

    show("hidden");
    await tick(4 * 15_000);
    expect(reads(), "a hidden page kept re-reading the notifications").toBe(loaded + 1);

    show("visible");
    await flush();
    expect(reads()).toBe(loaded + 2);
    // The re-read keeps the rows on screen: no spinner in between.
    expect(screen.getByText("Scan started")).toBeVisible();
  });

  it("reads nothing more once no scan is live", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => list());
    render(withProviders(<NotificationScreen />));
    await flush();
    const loaded = reads();
    await tick(4 * 15_000);
    expect(reads()).toBe(loaded);
  });
});

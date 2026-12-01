/* Opening a role notification navigates first.
 *
 * Awaiting mark-read and the feed re-read before opening the role would let a
 * write or read that never answers leave the row inert, and one that answers
 * after the reader moved on navigate late. Marking read is incidental to
 * opening, so it runs after the navigation, in the background, and says so
 * when it fails. Real screen and controller; the api
 * is mocked at the boundary and `openJob` is the navigation seam. */
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, type Notification, type NotificationList } from "../../api";
import { ApiError } from "../../api/transport";
import { ToastProvider } from "../../ui/Toast";
import { NotificationScreen, PAGE_SIZE } from "./NotificationScreen";

const nav = vi.hoisted(() => ({ openJob: vi.fn() }));
vi.mock("../../context/JobWorkspace", () => ({ useJobActions: () => ({ openJob: nav.openJob }) }));
vi.mock("../../context/MissionState", () => ({ useMissionActions: () => ({ refreshStats: vi.fn() }) }));
vi.mock("../../context/SyncState", () => ({ useSyncEpoch: () => ({ notificationVersion: 0 }) }));
vi.mock("../../api", () => ({
  api: {
    notifications: vi.fn(),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    markNotificationsUnread: vi.fn(),
    dismissNotification: vi.fn(),
    restoreNotification: vi.fn(),
  },
}));

const never = <T,>() => new Promise<T>(() => {});

const row = (over: Partial<Notification> & { id: number }): Notification => ({
  created_at: "2026-07-13T00:00:00Z", priority: "high", category: "pursuit_due",
  title: `Notification ${over.id}`, body: null, job_id: null, company: null, run_id: null,
  source_type: "pursuit", read_at: null, dismissed_at: null, meta: {}, ...over,
});
const feed = (): NotificationList => ({
  total: 2, limit: PAGE_SIZE, offset: 0, unread_count: 1, high_unread_count: 1,
  category_counts: { pursuit_due: 2 },
  items: [
    row({ id: 1, title: "Follow up with OpenAI", job_id: 101, company: "openai" }),
    row({ id: 2, title: "Already read at Google", job_id: 202, company: "google", read_at: "2026-07-13T01:00:00Z" }),
  ],
});

const mount = () =>
  render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/notifications"]}>
        <NotificationScreen />
      </MemoryRouter>
    </ToastProvider>,
  );

describe("opening a role notification", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockImplementation(async () => feed());
  });

  it("opens the role at once while the read mark never answers", async () => {
    vi.mocked(api.markNotificationRead).mockImplementation(() => never());
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByText("Follow up with OpenAI"));
    expect(nav.openJob).toHaveBeenCalledWith(101, "openai");
    expect(api.markNotificationRead).toHaveBeenCalledWith(1, true);
  });

  it("opens the role at once while the feed re-read never answers", async () => {
    vi.mocked(api.markNotificationRead).mockImplementation(async (id) => row({ id, read_at: "2026-07-13T02:00:00Z" }));
    const user = userEvent.setup();
    mount();
    await screen.findByText("Follow up with OpenAI");
    vi.mocked(api.notifications).mockImplementation(() => never());
    await user.click(screen.getByText("Follow up with OpenAI"));
    expect(nav.openJob).toHaveBeenCalledWith(101, "openai");
  });

  it("still opens the role when the read mark fails, and says so", async () => {
    vi.mocked(api.markNotificationRead).mockRejectedValue(new ApiError("notification not found", 404));
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByText("Follow up with OpenAI"));
    expect(nav.openJob).toHaveBeenCalledWith(101, "openai");
    expect(await screen.findByText("Couldn't mark that notification read. Try again.")).toBeInTheDocument();
  });

  it("navigates once, never again when a slow read mark answers later", async () => {
    let resolve!: (v: Notification) => void;
    vi.mocked(api.markNotificationRead).mockImplementation(() => new Promise((r) => { resolve = r; }));
    const user = userEvent.setup();
    const view = mount();
    await user.click(await screen.findByText("Follow up with OpenAI"));
    expect(nav.openJob).toHaveBeenCalledTimes(1);
    view.unmount(); // the reader went elsewhere
    await act(async () => { resolve(row({ id: 1, read_at: "2026-07-13T02:00:00Z" })); });
    expect(nav.openJob).toHaveBeenCalledTimes(1);
  });

  it("opens a role already read with no write", async () => {
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByText("Already read at Google"));
    await waitFor(() => expect(nav.openJob).toHaveBeenCalledWith(202, "google"));
    expect(api.markNotificationRead).not.toHaveBeenCalled();
  });
});

/* A top pick opens its own posting in full, over Top picks, so closing it
 * lands where the pick's reasons are (the history is `openJob`'s, tested
 * there). A note that the checks fell behind names no posting and opens Top
 * picks itself, and so does a pick whose posting is gone. */
describe("opening a Top picks notification", () => {
  const picksFeed = (): NotificationList => ({
    total: 3, limit: PAGE_SIZE, offset: 0, unread_count: 3, high_unread_count: 2,
    category_counts: { top_pick: 1, picks_stalled: 1, pursuit_due: 1 },
    items: [
      row({ id: 7, category: "top_pick", source_type: "pick", title: "New top pick at Stripe", job_id: 303, company: "stripe" }),
      row({ id: 8, category: "picks_stalled", source_type: "picks", priority: "normal", title: "No top picks check has run yet" }),
      row({ id: 9, title: "Follow up with OpenAI", job_id: 101, company: "openai" }),
    ],
  });
  const mountWithScreens = () =>
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/notifications"]}>
          <Routes>
            <Route path="/notifications" element={<NotificationScreen />} />
            <Route path="/top-picks" element={<p>The Top picks screen</p>} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>,
    );

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.notifications).mockImplementation(async () => picksFeed());
    vi.mocked(api.markNotificationRead).mockImplementation(async (id) => row({ id, read_at: "2026-07-13T02:00:00Z" }));
  });

  it("opens the pick's own posting over Top picks, and marks it read", async () => {
    const user = userEvent.setup();
    mountWithScreens();
    await user.click(await screen.findByText("New top pick at Stripe"));
    expect(nav.openJob).toHaveBeenCalledTimes(1);
    expect(nav.openJob).toHaveBeenCalledWith(303, "stripe", { over: "/top-picks" });
    expect(api.markNotificationRead).toHaveBeenCalledWith(7, true);
  });

  it("opens Top picks itself for a pick whose posting is gone", async () => {
    vi.mocked(api.notifications).mockImplementation(async () => ({
      ...picksFeed(),
      items: [row({ id: 10, category: "top_pick", source_type: "pick", title: "New top pick at Acme", company: "acme" })],
    }));
    const user = userEvent.setup();
    mountWithScreens();
    await user.click(await screen.findByText("New top pick at Acme"));
    expect(await screen.findByText("The Top picks screen")).toBeInTheDocument();
    expect(nav.openJob).not.toHaveBeenCalled();
  });

  it("opens Top picks for checks that fell behind", async () => {
    const user = userEvent.setup();
    mountWithScreens();
    await user.click(await screen.findByText("No top picks check has run yet"));
    expect(await screen.findByText("The Top picks screen")).toBeInTheDocument();
    expect(api.markNotificationRead).toHaveBeenCalledWith(8, true);
  });

  it("still opens any other notification's role", async () => {
    const user = userEvent.setup();
    mountWithScreens();
    await user.click(await screen.findByText("Follow up with OpenAI"));
    expect(nav.openJob).toHaveBeenCalledWith(101, "openai");
    expect(screen.queryByText("The Top picks screen")).not.toBeInTheDocument();
    expect(nav.openJob.mock.calls[0], "over the page the reader is on, not Top picks").toHaveLength(2);
  });
});

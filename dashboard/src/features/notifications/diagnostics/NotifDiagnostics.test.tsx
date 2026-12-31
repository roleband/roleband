import { render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { NotifDiagnostics, notifDetailText, notifSummaryText, parseDiagnostics } from "./NotifDiagnostics";
import { NotificationScreen } from "../NotificationScreen";
import type { Notification, NotificationList } from "../../../api";
import { msg } from "../../../test/msg";

// The center reads its filters from the URL, so every render needs a router.
const render = (ui: ReactElement) => rtlRender(<MemoryRouter>{ui}</MemoryRouter>);

/** The run a person reads about: AMD timed out, GitHub's page links elsewhere,
 *  143 other companies scanned. As `run_diagnostics` writes it. */
const DIAGNOSTICS = {
  run_id: 492,
  run_status: "partial",
  started_at: "2026-12-21T06:01:43+00:00",
  finished_at: "2026-12-21T06:08:56+00:00",
  duration_seconds: 433,
  totals: { jobs_seen: 14, jobs_new: 2, jobs_closed: 0, sources_ok: 143, sources_total: 145 },
  companies: { read: 143, total: 145 },
  problems: [
    { source: "amd", name: "AMD", reason: "timeout", errors: ["ConnectTimeout (no detail)"], drift: [] },
    {
      source: "github",
      name: "GitHub",
      reason: "elsewhere",
      errors: ["BlockedDestination: URL is outside the tenant's host"],
      drift: [{ source: "sitemap:github", message: "listing stopped", context: { status: 302, req: "a1b2" } }],
    },
  ],
  sources: [
    { source: "amd", scanned: 0, kept: 0, new: 0, closed: 0, errors: ["ConnectTimeout (no detail)"], drift_count: 0, duration_seconds: 90 },
    { source: "assystem", scanned: 1001, kept: 2, new: 1, closed: 0, errors: [], drift_count: 0, duration_seconds: 104 },
  ],
  drift: [],
  errors: [],
  notes: "amd=failed, github=failed; 2269 demand slices",
};

const warningNotif: Notification = {
  id: 11,
  created_at: "2026-12-21T06:08:56Z",
  priority: "normal",
  category: "sync_warning",
  title: "Couldn't scan AMD and GitHub",
  body: "AMD didn't answer in time. GitHub's careers page links outside its own site. Their roles stay as last seen, and the next scan tries again.",
  job_id: null,
  company: null,
  run_id: 492,
  source_type: "run",
  read_at: null,
  dismissed_at: null,
  meta: { sync_state: "warning", diagnostics: DIAGNOSTICS },
};

/** A row an older build wrote: no `problems`, a per-source table instead. */
const LEGACY_DIAGNOSTICS = {
  run_id: 20,
  run_status: "ok",
  started_at: "2026-07-14T14:00:00+00:00",
  duration_seconds: 480,
  totals: { jobs_seen: 749, sources_ok: 1, sources_total: 2 },
  sources: [
    { source: "apple", scanned: 2442, kept: 389, errors: [], drift_count: 1 },
    { source: "google", scanned: 553, kept: 191, errors: [], drift_count: 0 },
  ],
  drift: [{ source: "apple:apple", message: "detail access blocked", context: { status: 401 } }],
  errors: [],
};

const plainNotif: Notification = {
  id: 1,
  created_at: "2026-07-14T00:00:00Z",
  priority: "high",
  category: "comp_up",
  title: "Comp up at OpenAI",
  body: "Staff PM",
  job_id: 7,
  company: "openai",
  run_id: 1,
  source_type: "event",
  read_at: null,
  dismissed_at: null,
  meta: {},
};

describe("parseDiagnostics", () => {
  it("returns null when the notification carries no diagnostics block", () => {
    expect(parseDiagnostics({})).toBeNull();
    expect(parseDiagnostics({ sync_state: "success" })).toBeNull();
    expect(parseDiagnostics(undefined)).toBeNull();
  });

  it("reads an older drift-only source that recorded no errors field", () => {
    const d = parseDiagnostics({ diagnostics: { sources: [{ source: "apple", drift_count: 1 }] } })!;
    expect(d.problems).toEqual([{ source: "apple", name: "apple", reason: null, errors: [], drift: [] }]);
  });

  it("survives malformed meta rather than crashing the notification list", () => {
    // meta is untyped JSONB; a malformed or partial row must not take the page down.
    expect(parseDiagnostics({ diagnostics: "nope" })).toBeNull();
    expect(parseDiagnostics({ diagnostics: [] })).toBeNull();

    const partial = parseDiagnostics({ diagnostics: { problems: [{ source: "apple", errors: [7, ""] }, null, 3] } });
    expect(partial).not.toBeNull();
    expect(partial!.run_id).toBeNull();
    expect(partial!.companies).toBeNull();
    expect(partial!.problems).toEqual([
      { source: "apple", name: "apple", reason: null, errors: [msg("notifications-notif-diagnostics-unknown-error"), msg("notifications-notif-diagnostics-unknown-error")], drift: [] },
    ]);
  });

  it("names only the companies the row names, each with its reason", () => {
    const d = parseDiagnostics(warningNotif.meta)!;
    expect(d.companies).toEqual({ read: 143, total: 145 });
    expect(d.problems.map((p) => [p.name, p.reason])).toEqual([["AMD", "timeout"], ["GitHub", "elsewhere"]]);
  });

  it("reads a row an older build wrote: its troubled sources by slug, without a reason", () => {
    const d = parseDiagnostics({ diagnostics: LEGACY_DIAGNOSTICS })!;
    // Its `sources_ok` counted a company skipped without an error as fine,
    // so it is no count of companies scanned.
    expect(d.companies).toBeNull();
    expect(d.problems).toEqual([
      {
        source: "apple",
        name: "apple",
        reason: null,
        errors: [],
        drift: [{ source: "apple:apple", message: "detail access blocked", context: { status: 401 } }],
      },
    ]);
  });
});

describe("copy text", () => {
  it("summary text is the short form: title, body, and provenance", () => {
    const text = notifSummaryText(warningNotif);
    expect(text).toContain("Couldn't scan AMD and GitHub");
    expect(text).toContain("AMD didn't answer in time.");
    expect(text).toContain("sync_warning");
    // The short form must NOT drag in the run's own error text.
    expect(text).not.toContain("ConnectTimeout");
  });

  it("detail text names each company with its reason and the run's own error text", () => {
    const text = notifDetailText(warningNotif);
    expect(text).toContain("Run #492 (partial)");
    expect(text).toContain(msg("notifications-notif-diagnostics-companies-read", { read: 143, total: 145 }));
    expect(text).toContain(`AMD (amd): ${msg("notifications-notif-diagnostics-reason", { reason: "timeout" })}\n  ConnectTimeout (no detail)`);
    expect(text).toContain(`GitHub (github): ${msg("notifications-notif-diagnostics-reason", { reason: "elsewhere" })}`);
    expect(text).toContain("  listing stopped (status=302 req=a1b2)");
  });

  it("detail text lists no company that scanned cleanly, and no run notes", () => {
    const text = notifDetailText(warningNotif);
    expect(text).not.toContain("assystem");
    expect(text).not.toContain("| scanned |");
    expect(text).not.toContain("demand slices");
  });

  it("detail text of an older row keeps the slug and its drift context", () => {
    const text = notifDetailText({ ...warningNotif, meta: { diagnostics: LEGACY_DIAGNOSTICS } });
    expect(text).not.toContain(msg("notifications-notif-diagnostics-companies-read", { read: 1, total: 2 }));
    expect(text).toContain("\napple\n  detail access blocked (status=401)");
    expect(text).not.toContain("google");
  });

  it("a step that failed after the scan is in the details, before any company", () => {
    const failed = {
      ...warningNotif,
      meta: { failure: "RuntimeError: embed", diagnostics: { ...DIAGNOSTICS, problems: [] } },
    };
    expect(parseDiagnostics(failed.meta)!.failure).toBe("RuntimeError: embed");
    const text = notifDetailText(failed);
    expect(text).toContain("Run #492 (partial)");
    expect(text.indexOf("RuntimeError: embed")).toBeLessThan(
      text.indexOf(msg("notifications-notif-diagnostics-companies-read", { read: 143, total: 145 })),
    );
    expect(text).not.toContain("demand slices");
  });

  it("the panel shows a failed step's error with no company listed", () => {
    const diag = parseDiagnostics({ failure: "RuntimeError: embed", diagnostics: { ...DIAGNOSTICS, problems: [] } })!;
    rtlRender(<NotifDiagnostics diag={diag} />);
    expect(screen.getByText("RuntimeError: embed")).toBeInTheDocument();
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("steps that keep failing are each named with their error, and no run is claimed", () => {
    const step = (name: string, error: string) => ({ source: name, name, reason: null, errors: [error], drift: [] });
    const failing: Notification = {
      ...warningNotif,
      category: "steps_failing",
      run_id: null,
      source_type: "steps",
      meta: { diagnostics: { problems: [step("place_sets", "KeyError: 'place'"), step("similarity", "RuntimeError: no index")] } },
    };
    expect(notifDetailText(failing)).toBe(
      `${notifSummaryText(failing)}\n\nplace_sets\n  KeyError: 'place'\n\nsimilarity\n  RuntimeError: no index`,
    );

    rtlRender(<NotifDiagnostics diag={parseDiagnostics(failing.meta)!} />);
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(within(rows[1]).getByText("similarity")).toBeInTheDocument();
    expect(within(rows[1]).getByText("RuntimeError: no index")).toBeInTheDocument();
  });

  it("detail text degrades to the summary when there are no diagnostics", () => {
    expect(notifDetailText(plainNotif)).toBe(notifSummaryText(plainNotif));
  });
});

const listFixture = (): NotificationList => ({
  total: 2,
  limit: 100,
  offset: 0,
  unread_count: 2,
  high_unread_count: 1, category_counts: {},
  items: [warningNotif, plainNotif],
});

const openJob = vi.fn();

vi.mock("../../../context/JobWorkspace", () => ({ useJobActions: () => ({ openJob }) }));
vi.mock("../../../context/MissionState", () => ({ useMissionActions: () => ({ refreshStats: vi.fn() }) }));
vi.mock("../../../context/SyncState", () => ({ useSyncEpoch: () => ({ notificationVersion: 0 }) }));

vi.mock("../../../api", () => ({
  api: {
    notifications: vi.fn(async () => listFixture()),
    markNotificationRead: vi.fn(async () => ({})),
    dismissNotification: vi.fn(async () => ({})),
    markAllNotificationsRead: vi.fn(async () => ({ updated: 0, undoable: true, ids: [] })),
  },
}));

describe("NotificationScreen diagnostics disclosure", () => {
  const writeText = vi.fn(async (_text: string) => {});

  /**
   * userEvent.setup() installs its own clipboard stub, so ours has to land after
   * it or it gets clobbered. jsdom also exposes navigator.clipboard as getter-only.
   */
  const setupUser = () => {
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
      writable: true,
    });
    return user;
  };

  /** jsdom does not implement document.execCommand at all, so define it rather than spy. */
  const stubExecCommand = (result: boolean) => {
    const exec = vi.fn(() => result);
    Object.defineProperty(document, "execCommand", { value: exec, configurable: true, writable: true });
    return exec;
  };

  beforeEach(() => {
    writeText.mockClear();
    openJob.mockClear();
  });

  it("hides diagnostics until the user asks for them", async () => {
    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");

    const toggle = screen.getByRole("button", { name: "Show details" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("ConnectTimeout (no detail)")).not.toBeInTheDocument();

    // A notification with nothing to expand gets no disclosure control.
    expect(screen.getAllByRole("button", { name: /Show details/ })).toHaveLength(1);
  });

  it("expands into the companies not scanned, by name, with why", async () => {
    const user = setupUser();
    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");

    await user.click(screen.getByRole("button", { name: "Show details" }));

    const panel = await screen.findByRole("region", { name: /Details for/ });
    expect(within(panel).getByText(msg("notifications-notif-diagnostics-companies-read", { read: 143, total: 145 }))).toBeInTheDocument();
    const items = within(panel).getAllByRole("listitem");
    expect(items.map((li) => within(li).getByText(/^(AMD|GitHub)$/).textContent)).toEqual(["AMD", "GitHub"]);
    expect(within(items[0]).getByText(msg("notifications-notif-diagnostics-reason", { reason: "timeout" }))).toBeInTheDocument();
    // A company's name is its own text, never translated.
    expect(within(items[0]).getByText("AMD")).toHaveAttribute("translate", "no");
    expect(within(items[0]).getByText("ConnectTimeout (no detail)")).toBeInTheDocument();
    expect(within(items[1]).getByText(msg("notifications-notif-diagnostics-reason", { reason: "elsewhere" }))).toBeInTheDocument();
    expect(within(items[1]).getByText("listing stopped (status=302 req=a1b2)")).toBeInTheDocument();
    // Companies that scanned cleanly are counted, never listed; no run table.
    expect(within(panel).queryByText("assystem")).not.toBeInTheDocument();
    expect(within(panel).queryByRole("table")).not.toBeInTheDocument();
    expect(within(panel).queryByText(/demand slices/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide details" })).toHaveAttribute("aria-expanded", "true");
  });

  it("copies the short text from the collapsed row", async () => {
    const user = setupUser();
    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");

    await user.click(screen.getAllByRole("button", { name: "Copy notification text" })[0]);

    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const copied = writeText.mock.calls[0][0];
    expect(copied).toContain("Couldn't scan AMD and GitHub");
    expect(copied).not.toContain("ConnectTimeout");
  });

  it("copies the full diagnostics from the expanded panel", async () => {
    const user = setupUser();
    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");

    await user.click(screen.getByRole("button", { name: "Show details" }));
    await user.click(screen.getByRole("button", { name: "Copy full details" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const copied = writeText.mock.calls[0][0];
    expect(copied).toContain(`AMD (amd): ${msg("notifications-notif-diagnostics-reason", { reason: "timeout" })}`);
    expect(copied).toContain("BlockedDestination: URL is outside the tenant's host");
  });

  it("says so when the browser blocks the clipboard instead of claiming success", async () => {
    const user = setupUser();
    // Chrome denies clipboard writes to non-user-activated / non-secure contexts,
    // and the execCommand fallback can be denied too. Claiming "Copied" over a
    // clipboard that never received the text is worse than admitting the failure.
    writeText.mockRejectedValueOnce(new Error("NotAllowedError"));
    const exec = stubExecCommand(false);

    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");
    await user.click(screen.getByRole("button", { name: "Show details" }));
    await user.click(screen.getByRole("button", { name: "Copy summary" }));

    expect(exec).toHaveBeenCalledWith("copy");
    expect(await screen.findByText("Copy blocked")).toBeInTheDocument();
    expect(screen.queryByText("Copied")).not.toBeInTheDocument();
  });

  it("falls back to execCommand when the async clipboard API is unavailable", async () => {
    const user = setupUser();
    writeText.mockRejectedValueOnce(new Error("NotAllowedError"));
    const exec = stubExecCommand(true);

    render(<NotificationScreen />);
    await screen.findByText("Couldn't scan AMD and GitHub");
    await user.click(screen.getByRole("button", { name: "Show details" }));
    await user.click(screen.getByRole("button", { name: "Copy full details" }));

    expect(exec).toHaveBeenCalledWith("copy");
    expect(await screen.findByText("Copied")).toBeInTheDocument();
  });

  it("clicking a run notification expands it instead of navigating nowhere", async () => {
    const user = setupUser();
    render(<NotificationScreen />);
    const row = await screen.findByText("Couldn't scan AMD and GitHub");

    await user.click(row);

    expect(await screen.findByText("ConnectTimeout (no detail)")).toBeInTheDocument();
    expect(openJob).not.toHaveBeenCalled();
  });

  it("clicking a job notification opens the job with its company for the URL", async () => {
    const user = setupUser();
    render(<NotificationScreen />);
    const row = await screen.findByText("Comp up at OpenAI");

    await user.click(row);

    // The company slug rides along so the click lands on the company-scoped
    // position URL (/company/openai/job/7).
    await waitFor(() => expect(openJob).toHaveBeenCalledWith(7, "openai"));
  });
});

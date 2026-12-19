import { msg } from "../test/msg";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FreshnessBadge } from "./FreshnessBadge";
import { AppProviders } from "../context/AppProviders";
import { api, type SystemStatus } from "../api";
import { launcherFixture, statusFixture } from "../test/fixtures";
import { companyName, formatWhen } from "../format";
import { timestamp } from "../copy/format";

function status(overrides: Partial<SystemStatus>): SystemStatus {
  return {
    ...statusFixture,
    db: "ok",
    last_success_at: "2026-07-12T06:00:00Z",
    last_success_age_hours: 2,
    last_scan_at: "2026-07-12T06:00:00Z",
    last_scan_age_hours: 2,
    last_run_status: "ok",
    last_run_started_at: "2026-07-12T05:00:00Z",
    last_run_finished_at: "2026-07-12T05:10:00Z",
    last_run_new: 3,
    last_run_seen: 40,
    running: false,
    manual_sync_running: false,
    manual_queued: [],
    manual_blocked: [],
    stuck_running: 0,
    stale: false,
    freshness_max_hours: 26,
    ...overrides,
  };
}

function renderBadge() {
  vi.spyOn(api, "stats").mockResolvedValue({
    open_total: 0, new_today: 0, reposted_today: 0, closed_today: 0, saved_total: 0, review_pending: 0, notif_unread: 0, notif_high_unread: 0, by_company: {},
  });
  return render(
    <MemoryRouter>
      <AppProviders>
        <FreshnessBadge />
      </AppProviders>
    </MemoryRouter>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("FreshnessBadge", () => {
  it("keeps a service hold visible when estimates are pending", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      launcher: launcherFixture({ hold: { kind: "attention", reason: "supervisor_stale" }, queued: "update" }),
      reference: { ...statusFixture.reference, target_fp: "waiting", pending_jobs: 12 },
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-aria", { state: msg("launcher-needs-attention") }) });
    expect(badge).toHaveClass("stale");
    expect(badge).toHaveAttribute("title", expect.stringContaining(msg("launcher-reason-supervisor")));
  });

  it.each([
    ["source", () => msg("shell-reason-setup-source"), () => msg("launcher-reason-setup")],
    ["app", () => msg("launcher-reason-setup"), () => msg("shell-reason-setup-source")],
  ] as const)("on a %s install, a half-installed update says how it finishes", async (install, says, never) => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      install,
      launcher: launcherFixture({ hold: { kind: "attention", reason: "schema_pending" } }),
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-aria", { state: msg("launcher-needs-attention") }) });
    expect(badge).toHaveAttribute("title", expect.stringContaining(says()));
    expect(badge.getAttribute("title")).not.toContain(never());
  });
  it("shows the last check time when idle with recent scan history", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({ last_success_age_hours: 2, stale: false }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-checked", { age: msg("format-age-hours", { count: 2 }) })));
    expect(badge).toHaveClass("fresh");
  });

  // The badge's words already start with "Last scan"; the spoken name wraps the
  // bare age, so a screen reader hears it once, not "Last scan: Last scan".
  it("says Last scan once to a screen reader", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({ last_success_age_hours: 2, last_scan_age_hours: 2, stale: false }));
    renderBadge();
    const age = msg("format-age-hours", { count: 2 });
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-aria", { state: age }) });
    const name = badge.getAttribute("aria-label") ?? "";
    const label = msg("shell-freshness-label");
    expect(name.split(label).length - 1).toBe(1);
    expect(name).not.toContain(msg("shell-freshness-checked", { age }));
  });

  it("shows only the wider market's progress, with the scan's words one hover away", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      wider_market: { checked: 6610, to_check: 12500, with_roles: 42, waiting_for_power: false },
    }));
    renderBadge();
    const marketTitle = msg("shell-freshness-market-title", {
      scan: "running", checked: 6610, total: 12500, hiring: 42,
    });
    const badge = await screen.findByRole("status", { name: (name) => name.startsWith(marketTitle) });
    await waitFor(() => expect(badge.querySelector("strong")?.textContent)
      .toBe(msg("shell-freshness-market", { scan: "running", percent: 52 })));
    expect(badge).toHaveClass("fresh");
    const scan = msg("shell-freshness-checked", { age: msg("format-age-hours", { count: 2 }) });
    const title = badge.getAttribute("title") ?? "";
    expect(title.startsWith(marketTitle)).toBe(true);
    expect(title).toContain(scan);
    expect(badge).toHaveAccessibleName(title);
  });

  it("says nothing about the wider market while the engine is held", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      launcher: launcherFixture({ hold: { kind: "attention", reason: "supervisor_stale" } }),
      wider_market: { checked: 6610, to_check: 12743, with_roles: 42, waiting_for_power: false },
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-aria", { state: msg("launcher-needs-attention") }) });
    expect(badge).not.toHaveTextContent(msg("shell-freshness-market", { scan: "running", percent: 51 }));
    expect(badge.getAttribute("title")).not.toContain(msg("shell-freshness-market-title", {
      scan: "running", checked: 6610, total: 12743, hiring: 42,
    }));
  });

  it("turns red when scans have stopped: the newest one is older than the window", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_age_hours: 40, last_scan_age_hours: 40, stale: true,
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-checked", { age: msg("format-age-days", { count: 2 }) })));
    expect(badge).toHaveClass("stale");
  });

  // A company whose page cannot be read stays behind for days while every
  // other company is scanned on time. It must not age the whole badge to
  // "8d ago" in red, nor empty it to "No data yet" over a full Board.
  it("dates the newest scan and names the companies behind in the tooltip", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_at: "2026-07-04T06:00:00Z",
      last_success_age_hours: 192,
      last_scan_age_hours: 0.25,
      stale: true,
      scheduler: {
        ...statusFixture.scheduler,
        last_complete_at: null,
        oldest_scan_at: "2026-07-04T06:00:00Z",
        overdue: [
          { company: "openai", reason: "authoritative_stale", last_reconcile_at: "2026-07-04T06:00:00Z" },
          { company: "anthropic", reason: "never_reconciled" },
          { company: "fortinet", reason: "authoritative_stale", last_reconcile_at: "2026-07-01T06:00:00Z" },
        ],
        unread: [
          { company: "openai", reason: "read_stale", last_read_at: "2026-07-04T06:00:00Z" },
          { company: "anthropic", reason: "never_read", last_read_at: null },
        ],
      },
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    // Amber, and the words are the newest scan's age alone: which companies
    // are behind is the tooltip's to say.
    await waitFor(() => expect(badge.querySelector("strong")?.textContent)
      .toBe(msg("shell-freshness-checked", { age: msg("format-age-minutes", { count: 15 }) })));
    expect(badge).toHaveClass("behind");
    expect(badge).not.toHaveClass("stale");
    expect(badge).not.toHaveTextContent(msg("format-age-days", { count: 8 }));
    expect(badge).not.toHaveTextContent(/not scanned|no data/i);
    expect(badge.getAttribute("title")).toContain(msg("shell-freshness-oldest", { when: formatWhen("2026-07-04T06:00:00Z") }));
    // Fortinet is overdue for closure but its board was read last night: the
    // tooltip names what makes the data stale, nothing else.
    expect(badge.getAttribute("title")?.endsWith(msg("shell-freshness-waiting", { companies: "OpenAI and Anthropic" }))).toBe(true);
    expect(badge.getAttribute("title")).not.toMatch(/Fortinet/);
  });

  // A board that lists one posting fewer than it declares makes every nightly
  // read `lossy`, and none may close. Read last night, it must not show
  // "Stale · 9d ago" over a full Board.
  it("stays fresh over a company read last night that cannot close", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_at: "2026-07-12T00:00:00Z",
      last_success_age_hours: 20,
      last_scan_age_hours: 20,
      stale: false,
      scheduler: {
        ...statusFixture.scheduler,
        last_complete_at: null,
        oldest_scan_at: "2026-07-12T00:00:00Z",
        overdue: [
          { company: "fortinet", reason: "authoritative_stale", last_reconcile_at: "2026-07-03T06:00:00Z" },
        ],
        unread: [],
      },
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-checked", { age: msg("format-age-hours", { count: 20 }) })));
    expect(badge).toHaveClass("fresh");
    expect(badge.getAttribute("title")).not.toMatch(/Fortinet|Waiting/);
    expect(badge.getAttribute("title")).toBe(msg("shell-freshness-oldest", { when: formatWhen("2026-07-12T00:00:00Z") }));
  });

  it("says nothing was scanned only when no company was ever read", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_at: null, last_success_age_hours: null, stale: true,
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-never")));
    expect(badge).toHaveClass("unknown");
  });

  it.each([null, 0, 50])("shows only scanning during any active scan, even with age %s", async (age) => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      running: true,
      last_success_at: age === null ? null : statusFixture.last_success_at,
      last_success_age_hours: age,
      stale: true,
      last_run_seen: 36815,
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge.querySelector("strong")).toHaveTextContent(msg("shell-scan-scanning")));
    expect(badge.querySelector("strong")?.textContent).toBe(msg("shell-scan-scanning"));
    expect(badge).not.toHaveClass("stale");
    expect(badge.getAttribute("title")).toContain(age === null
      ? msg("shell-freshness-never")
      : msg("shell-freshness-oldest", { when: formatWhen(statusFixture.last_success_at!) }));
  });

  it("does not claim a queued scan is running", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      running: false,
      last_success_at: null,
      last_success_age_hours: null,
      manual_queued: ["openai"],
      manual_blocked: [{ provider: "ashby", reason: "paused", until: null, companies: 1 }],
      stale: true,
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-never")));
    expect(badge).not.toHaveTextContent(msg("shell-scan-scanning"));
  });

  it("shows minutes after a scan without calling recently checked data stale", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_age_hours: 0.25, last_scan_age_hours: 0.25, stale: true,
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-checked", {
      age: msg("format-age-minutes", { count: 15 }),
    })));
    expect(badge).not.toHaveClass("stale");
  });

  /* Every careers site the companies use holds scans: the badge says what
     that does to scans, and its panel names each site once, with a count.
     The engine reports it in the scheduler, not as a launcher hold, so the
     badge reads it there. */
  const greenhouse = { provider: "greenhouse", reason: "policy_denied" as const, until: null, companies: 2392 };
  const ashby = { provider: "ashby", reason: "policy_denied" as const, until: null, companies: 1983 };
  const openPanel = async (state: string) => {
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-aria", { state }) });
    // The button is named by the same words, so it keeps a name where a
    // narrow bar hides its text.
    fireEvent.click(within(badge).getByRole("button", { name: msg("shell-freshness-aria", { state }) }));
    return { badge, panel: await screen.findByRole("dialog", { name: msg("scan-state-panel") }) };
  };

  it("says scans are off when every careers site is switched off, and lists each site once with its count", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      scheduler: { ...statusFixture.scheduler, held: [ashby, greenhouse], held_all: true },
    }));
    renderBadge();
    const { badge, panel } = await openPanel(msg("shell-freshness-off"));

    expect(badge).toHaveClass("stale");
    expect(badge).not.toHaveTextContent(msg("launcher-needs-attention"));
    expect(within(panel).getByRole("heading")).toHaveTextContent(msg("shell-freshness-off"));
    expect(panel).toHaveTextContent(msg("launcher-reason-provider-off"));
    expect(panel).not.toHaveTextContent(msg("launcher-reason-provider"));
    const rows = within(within(panel).getByRole("list", { name: msg("scan-state-held-sites") })).getAllByRole("listitem");
    // The site holding the most companies first.
    expect(rows.map((row) => row.textContent)).toEqual([
      `Greenhouse${msg("scan-state-off")}${msg("shared-count-company", { count: 2392 })}`,
      `Ashby${msg("scan-state-off")}${msg("shared-count-company", { count: 1983 })}`,
    ]);
  });

  it("says scans are held when every careers site is slowing down, and when each resumes", async () => {
    const until = "2026-07-12T09:20:00Z";
    vi.spyOn(api, "status").mockResolvedValue(status({
      scheduler: {
        ...statusFixture.scheduler,
        held: [{ provider: "smartrecruiters_api", reason: "backoff", until, companies: 12 }],
        held_all: true,
      },
    }));
    renderBadge();
    const { badge, panel } = await openPanel(msg("shell-freshness-held"));

    expect(badge).toHaveClass("unknown");
    expect(panel).toHaveTextContent(msg("launcher-reason-provider"));
    const time = timestamp(new Date(until), { hour: "2-digit", minute: "2-digit", hour12: false });
    expect(within(panel).getByRole("listitem")).toHaveTextContent(
      `Smartrecruiters api${msg("scan-state-resumes", { time })}${msg("shared-count-company", { count: 12 })}`,
    );
  });

  it("lets a launcher hold outrank every site holding scans", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      launcher: launcherFixture({ hold: { kind: "attention", reason: "supervisor_stale" } }),
      scheduler: { ...statusFixture.scheduler, held: [greenhouse], held_all: true },
    }));
    renderBadge();
    const { panel } = await openPanel(msg("launcher-needs-attention"));
    expect(panel).not.toHaveTextContent(msg("launcher-reason-provider-off"));
    expect(within(panel).getAllByRole("listitem")).toHaveLength(1);
  });

  it("keeps the scan's own words while some sites still scan, and lists the held ones in the panel", async () => {
    vi.spyOn(api, "status").mockResolvedValue(status({
      last_success_age_hours: 2,
      scheduler: { ...statusFixture.scheduler, held: [greenhouse], held_all: false },
    }));
    renderBadge();
    const checked = msg("shell-freshness-checked", { age: msg("format-age-hours", { count: 2 }) });
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(checked));
    expect(badge).not.toHaveTextContent(msg("shell-freshness-off"));
    fireEvent.click(within(badge).getByRole("button"));
    const panel = await screen.findByRole("dialog", { name: msg("scan-state-panel") });
    expect(within(panel).getAllByRole("listitem")).toHaveLength(1);
  });

  it("names five companies waiting for a full scan and counts the rest", async () => {
    const unread = Array.from({ length: 2000 }, (_, i) => ({
      company: `waiting-${String(i).padStart(4, "0")}`, reason: "never_read" as const, last_read_at: null,
    }));
    vi.spyOn(api, "status").mockResolvedValue(status({
      stale: true, scheduler: { ...statusFixture.scheduler, unread },
    }));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge.getAttribute("title")).toContain(msg("shell-freshness-more", { count: 1995 })));
    const title = badge.getAttribute("title") ?? "";
    expect(title).toContain(companyName("waiting-0004"));
    expect(title).not.toContain(companyName("waiting-0005"));
    expect(title.length).toBeLessThan(400);
  });

  it("claims no scan while the first status is still loading", async () => {
    vi.spyOn(api, "status").mockReturnValue(new Promise(() => {}));
    renderBadge();
    const badge = await screen.findByRole("status", { name: msg("shell-freshness-loading-aria") });
    expect(badge).not.toHaveTextContent(/Scanning/);
    // Nor that nothing was ever scanned: that is not known yet either.
    expect(badge).not.toHaveAttribute("title");
    expect(badge).toHaveClass("unknown");
  });

  it("degrades to an offline label when the status endpoint fails", async () => {
    vi.spyOn(api, "status").mockRejectedValue(new Error("network"));
    renderBadge();
    const badge = await screen.findByRole("status", { name: /Last scan/ });
    await waitFor(() => expect(badge).toHaveTextContent(msg("shell-freshness-offline")));
    expect(badge).toHaveClass("unknown");
  });
});

import { msg } from "../test/msg";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FreshnessBadge } from "./FreshnessBadge";
import { AppProviders } from "../context/AppProviders";
import { api } from "../api";
import { statusFixture } from "../test/fixtures";

/* The panel is a lazy chunk. One that fails to load, or to draw, must leave
   the badge in place: the badge sits outside the routes' error boundary, so an
   error that escaped it would unmount the whole shell. */
vi.mock("../features/sync/ScanStatePopover", () => ({
  ScanStatePopover: () => {
    throw new Error("chunk failed to load");
  },
}));

afterEach(() => vi.restoreAllMocks());

describe("FreshnessBadge panel failure", () => {
  it("keeps the badge and its words when the panel cannot be drawn", async () => {
    const reported = vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(api, "stats").mockResolvedValue({
      open_total: 0, new_today: 0, reposted_today: 0, closed_today: 0, saved_total: 0, review_pending: 0, notif_unread: 0, notif_high_unread: 0, by_company: {},
    });
    vi.spyOn(api, "status").mockResolvedValue({
      ...statusFixture,
      db: "ok",
      scheduler: {
        ...statusFixture.scheduler,
        held: [{ provider: "greenhouse", reason: "policy_denied", until: null, companies: 2392 }],
        held_all: true,
      },
    });
    render(
      <MemoryRouter>
        <AppProviders>
          <FreshnessBadge />
        </AppProviders>
      </MemoryRouter>,
    );
    const name = msg("shell-freshness-aria", { state: msg("shell-freshness-off") });
    const badge = await screen.findByRole("status", { name });
    fireEvent.click(within(badge).getByRole("button", { name }));
    // The lazy chunk resolves and its component throws before anything is judged.
    await waitFor(() => expect(reported).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(screen.getByRole("status", { name })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(screen.getByRole("status", { name })).getByRole("button", { name })).toBeEnabled();
  });
});

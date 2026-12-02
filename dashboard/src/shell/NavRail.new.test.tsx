import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { msg } from "../test/msg";
import { fakeViewChoiceServer } from "../test/viewChoicesServer";
import { forgetViewChoices } from "../hooks/viewChoices";
import { NavRail } from "./NavRail";
import { FeaturesScreen } from "../features/menu/FeaturesScreen";

/* No feature is new today, so the mark is tested on a fixture: Insights, as
 * if the version under test had added it. It starts off the side bar, so the
 * mark shows on Features and the page alone. A feature declares itself new in
 * the catalog and nothing else. */
vi.mock("../navigation", async (original) => {
  const real = await original<typeof import("../navigation")>();
  return { ...real, MENU: real.MENU.map((entry) => (entry.id === "insights" ? { ...entry, isNew: true } : entry)) };
});

vi.mock("../context/MissionState", () => ({ useMissionStats: () => ({ notif_unread: 0, review_pending: 0 }) }));

const features = msg("shell-nav-features");
const lit = msg("shell-rail-item-count", { label: features, badge: msg("shell-rail-features-new") });

const shell = (path: string, withPage: boolean) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <NavRail expanded={false} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
      {withPage && <FeaturesScreen />}
    </MemoryRouter>,
  );

const nav = () => within(screen.getByRole("navigation", { name: "Main" }));
const row = (name: string) => screen.getByRole("heading", { level: 3, name: new RegExp(`^${name}`) });

describe("the New mark", () => {
  it("lights a dot on Features until the page is opened, and the dot stays out after", async () => {
    const server = fakeViewChoiceServer({});
    const { unmount } = shell("/", false);
    expect(await nav().findByRole("link", { name: lit })).toHaveAttribute("data-tip", lit);
    expect(nav().getByRole("link", { name: lit }).querySelector(".rail-badge-dot")).not.toBeNull();
    unmount();

    shell("/features", true);
    await vi.waitFor(() => expect(server.saved()["sidebar.new-seen"]).toEqual(["insights"]));
    expect(nav().getByRole("link", { name: features })).toBeInTheDocument();
    expect(nav().getByRole("link", { name: features }).querySelector(".rail-badge")).toBeNull();
  });

  it("tags the new feature on the page, and only it, until the person switches it", async () => {
    const server = fakeViewChoiceServer({ "sidebar.new-seen": ["insights"] });
    const user = userEvent.setup();
    shell("/features", true);
    await vi.waitFor(() => expect(row("Insights")).toHaveTextContent(msg("features-new")));
    expect(screen.getAllByText(msg("features-new"))).toHaveLength(1);
    await user.click(screen.getByRole("checkbox", { name: msg("features-in-menu", { name: "Insights" }) }));
    expect(row("Insights")).not.toHaveTextContent(msg("features-new"));
    await vi.waitFor(() => expect(server.saved()["sidebar.new-opened"]).toEqual(["insights"]));
  });

  it("drops the tag once the person opens the new feature, from anywhere", async () => {
    const server = fakeViewChoiceServer({ "sidebar.new-seen": ["insights"], "sidebar.new-opened": [] });
    const { unmount } = shell("/statistics/overview", false);
    await vi.waitFor(() => expect(server.saved()["sidebar.new-opened"]).toEqual(["insights"]));
    unmount();
    forgetViewChoices();
    shell("/features", true);
    // The read brings back what the person met; then no row is tagged.
    await vi.waitFor(() => expect(screen.queryByText(msg("features-new"))).toBeNull());
    expect(row("Insights")).toBeInTheDocument();
  });
});

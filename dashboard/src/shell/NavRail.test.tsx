import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { NavRail } from "./NavRail";
import { forgetViewChoices, setViewChoice, viewChoicesRead } from "../hooks/viewChoices";
import { api } from "../api";
import { ToastProvider } from "../ui/Toast";
import { fakeViewChoiceServer } from "../test/viewChoicesServer";
import { msg } from "../test/msg";
import { FeaturesScreen } from "../features/menu/FeaturesScreen";
import { onArrangeSaveFailed, setArranging } from "../hooks/menuArrange";

vi.mock("../context/JobWorkspace", () => ({
  useJobWorkspace: () => ({ compareIds: new Set<number>() }),
}));

// Mutable so a test can put the rail in front of a real queue depth.
let stats: Record<string, number> = { notif_unread: 0, review_pending: 0 };
vi.mock("../context/MissionState", () => ({
  useMissionStats: () => stats,
}));

beforeEach(() => {
  stats = { notif_unread: 0, review_pending: 0 };
  localStorage.clear();
});

/** Insights and Companies, which a new install leaves off the side bar,
 *  listed: the entries these tests move, press and switch. */
const RESEARCH = { "sidebar.insights": true, "sidebar.companies": true };

const rail = (expanded = false) =>
  render(
    <MemoryRouter>
      <NavRail expanded={expanded} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
    </MemoryRouter>
  );

describe("NavRail", () => {
  it("starts as an icon rail and expands only from the rail toggle", async () => {
    const user = userEvent.setup();
    const onToggleExpanded = vi.fn();

    render(
      <MemoryRouter>
        <NavRail expanded={false} onToggleExpanded={onToggleExpanded} theme="dark" onToggleTheme={vi.fn()} />
      </MemoryRouter>
    );

    expect(screen.getByRole("navigation", { name: "Main" })).toHaveClass("collapsed");
    expect(screen.getByRole("button", { name: "Expand navigation" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("link", { name: "Radar" })).toHaveAttribute("data-tip", "Radar");

    await user.click(screen.getByRole("button", { name: "Expand navigation" }));
    expect(onToggleExpanded).toHaveBeenCalledTimes(1);
  });

  it("takes the Radar's lens off from the Radar entry, and from no other place", async () => {
    const user = userEvent.setup();
    const onRadar = vi.fn();
    forgetViewChoices(RESEARCH);
    render(
      <MemoryRouter initialEntries={["/"]}>
        <NavRail expanded={false} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} onRadar={onRadar} />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("link", { name: "Settings" }));
    await user.click(screen.getByRole("link", { name: "Insights" }));
    expect(onRadar).not.toHaveBeenCalled();
    await user.click(screen.getByRole("link", { name: "Radar" }));
    expect(onRadar).toHaveBeenCalledTimes(1);
  });

  it("marks the rail with the product mark, hidden from readers, not a letter", () => {
    const { container } = rail();
    const mark = container.querySelector(".rail-brand [data-brand-mark]");
    expect(mark).not.toBeNull();
    expect(mark).toHaveAttribute("aria-hidden", "true");
    expect(mark).toHaveTextContent(/^$/);
  });

  it("exposes a collapse control when expanded", () => {
    render(
      <MemoryRouter>
        <NavRail expanded onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
      </MemoryRouter>
    );

    expect(screen.getByRole("navigation", { name: "Main" })).toHaveClass("expanded");
    expect(screen.getByRole("button", { name: "Collapse navigation" })).toHaveAttribute("aria-expanded", "true");
  });

  const names = (group: string) =>
    Array.from(screen.getByRole("navigation", { name: "Main" }).querySelectorAll(`${group} .rail-item`)).map((item) =>
      item.getAttribute("aria-label"));

  it("lists the daily work at the top and the person and the app at the foot, Features last at the top, and no research or upkeep", () => {
    rail();
    expect(names(".rail-top")).toEqual(["Radar", "Top picks", "Pipeline", msg("shell-nav-features")]);
    expect(names(".rail-bottom")).toEqual(["Profile", "Settings", msg("shell-theme-aria")]);
    expect(screen.queryByRole("link", { name: /Insights|Companies|Duplicates|Notifications/ })).toBeNull();
  });

  it("lists Duplicates once the person turns it on, with no count however long its queue", () => {
    stats = { notif_unread: 7, review_pending: 342 };
    forgetViewChoices({ "sidebar.duplicates": true });
    rail();
    const review = screen.getByRole("link", { name: "Duplicates" });
    expect(review.querySelector(".rail-badge")).toBeNull();
    expect(names(".rail-top")).toEqual(["Radar", "Top picks", "Pipeline", "Duplicates", msg("shell-nav-features")]);
  });

  it("follows the switches of the Features page at once, and lists Notifications again when it is turned on", async () => {
    const server = fakeViewChoiceServer({});
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/features"]}>
        <NavRail expanded={false} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
        <FeaturesScreen />
      </MemoryRouter>,
    );
    const nav = within(screen.getByRole("navigation", { name: "Main" }));
    const page = within(screen.getByRole("main"));
    expect(nav.queryByRole("link", { name: "Notifications" })).toBeNull();
    await user.click(page.getByRole("checkbox", { name: msg("features-in-menu", { name: "Notifications" }) }));
    expect(nav.getByRole("link", { name: "Notifications" })).toBeInTheDocument();
    expect(nav.queryByRole("link", { name: "Insights" })).toBeNull();
    await user.click(page.getByRole("checkbox", { name: msg("features-in-menu", { name: "Insights" }) }));
    expect(nav.getByRole("link", { name: "Insights" })).toBeInTheDocument();
    await user.click(page.getByRole("checkbox", { name: msg("features-in-menu", { name: "Settings" }) }));
    expect(nav.queryByRole("link", { name: "Settings" })).toBeNull();
    await vi.waitFor(() => expect(server.saved()).toEqual({
      "sidebar.notifications": true,
      "sidebar.insights": true,
      "sidebar.settings": false,
    }));
  });

  it("leaves Features alone, with no rule above it, when every entry is off", () => {
    forgetViewChoices(Object.fromEntries(
      ["radar", "top-picks", "pipeline", "insights", "companies", "duplicates", "notifications", "profile", "settings", "theme"]
        .map((id) => [`sidebar.${id}`, false]),
    ));
    const { container } = rail();
    expect(names(".rail-top")).toEqual([msg("shell-nav-features")]);
    expect(names(".rail-bottom")).toEqual([]);
    expect(container.querySelector(".rail-sep")).toBeNull();
  });

  it("draws the person's order, an entry moved between the groups included", () => {
    forgetViewChoices({ ...RESEARCH, "sidebar.order": { top: ["settings", "radar", "top-picks", "pipeline", "insights", "companies"], foot: ["theme", "profile"] } });
    const { container } = rail();
    expect(names(".rail-top")).toEqual(["Settings", "Radar", "Top picks", "Pipeline", "Insights", "Companies", msg("shell-nav-features")]);
    expect(names(".rail-bottom")).toEqual([msg("shell-theme-aria"), "Profile"]);
    // The rule stands between the work and Features, wherever the work came from.
    expect(container.querySelector(".rail-top .rail-sep + .rail-item")).toHaveAttribute("aria-label", msg("shell-nav-features"));
  });

  it("takes a place off the moment the person turns it off elsewhere on the page", async () => {
    const server = fakeViewChoiceServer({ "sidebar.insights": true });
    rail();
    expect(await screen.findByRole("link", { name: "Insights" })).toBeInTheDocument();
    await act(() => setViewChoice("sidebar.insights", false));
    expect(screen.queryByRole("link", { name: "Insights" })).toBeNull();
    expect(server.saved()).toEqual({ "sidebar.insights": false });
  });
});

/* The Pipeline is a star. Collapsed, the star stands alone and the page's
 * tabs switch between the views; expanded, the views are named under it. How
 * they drop in is the stylesheet's (pinned in tests/ux/pipeline-rail.spec.ts). */
describe("the Pipeline in the rail", () => {
  function Where() {
    return <output data-testid="where">{useLocation().pathname}</output>;
  }
  const rail = (path: string, expanded = false) => (
    <MemoryRouter initialEntries={[path]}>
      <NavRail expanded={expanded} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
      <Where />
    </MemoryRouter>
  );
  const at = (path: string, expanded = false) => render(rail(path, expanded));
  const nav = () => within(screen.getByRole("navigation", { name: "Main" }));
  const star = () => nav().getByRole("link", { name: "Pipeline" });
  const views = () => ["Considering", "Board", "Up next"].filter((name) => nav().queryByRole("link", { name }) != null);

  it("collapsed, shows the star alone, inside the Pipeline and out", () => {
    const { unmount } = at("/");
    expect(star().querySelector("svg")).not.toBeNull();
    expect(views()).toEqual([]);
    unmount();
    at("/pipeline/board");
    expect(star()).toHaveAttribute("aria-current", "true");
    expect(views(), "the page's tabs name the view, not the rail").toEqual([]);
  });

  it("goes into the Pipeline at Considering when the star is pressed, and marks the star as the place", async () => {
    const user = userEvent.setup();
    at("/");
    expect(star()).not.toHaveAttribute("aria-current");
    await user.click(star());
    expect(screen.getByTestId("where")).toHaveTextContent("/pipeline/list");
    // The place is the Pipeline; the page is its view.
    expect(star()).toHaveAttribute("aria-current", "true");
  });

  it("expanded, names the star and its three views in order, outside the Pipeline too", () => {
    at("/", true);
    expect(star()).toHaveTextContent("Pipeline");
    expect(star()).not.toHaveAttribute("aria-current");
    expect(views()).toEqual(["Considering", "Board", "Up next"]);
    expect(nav().getByRole("link", { name: "Board" })).toHaveTextContent("Board");
    for (const name of views()) expect(nav().getByRole("link", { name })).not.toHaveAttribute("aria-current");
  });

  it("expanded in the Pipeline, marks the star and the view on screen, and only it", () => {
    at("/pipeline/board", true);
    expect(star()).toHaveAttribute("aria-current", "true");
    expect(nav().getByRole("link", { name: "Board" })).toHaveAttribute("aria-current", "page");
    expect(nav().getByRole("link", { name: "Considering" })).not.toHaveAttribute("aria-current");
    expect(nav().getByRole("link", { name: "Up next" })).not.toHaveAttribute("aria-current");
    expect(nav().getByRole("link", { name: "Radar" })).not.toHaveAttribute("aria-current");
  });

  it("drops the views when the rail widens and takes them away when it narrows", () => {
    const { rerender } = at("/pipeline/list");
    expect(views()).toEqual([]);
    rerender(rail("/pipeline/list", true));
    expect(views()).toEqual(["Considering", "Board", "Up next"]);
    rerender(rail("/pipeline/list", false));
    expect(views()).toEqual([]);
  });
});

/* Arranging: opened from the Features page, which is not rendered here; the
 * mode is the store it opens. A drag needs real layout, so it is pinned in
 * tests/ux/features.spec.ts; the arrow keys, the way that needs no drag, are
 * pinned here. */
describe("arranging the side bar", () => {
  function Where() {
    return <output data-testid="where">{useLocation().pathname}</output>;
  }
  const arranged = (expanded = false, onToggleTheme = vi.fn()) => {
    const view = render(
      <MemoryRouter initialEntries={["/features"]}>
        <NavRail expanded={expanded} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={onToggleTheme} />
        <Where />
      </MemoryRouter>,
    );
    act(() => setArranging(true));
    return view;
  };
  const nav = () => screen.getByRole("navigation", { name: "Main" });
  const names = (group: string) =>
    Array.from(nav().querySelectorAll(`${group} .rail-item`)).map((item) => item.getAttribute("aria-label"));
  const press = async (name: string, ...keys: string[]) => {
    const user = userEvent.setup();
    act(() => within(nav()).getByRole(name === msg("shell-theme-aria") ? "button" : "link", { name }).focus());
    for (const key of keys) await user.keyboard(key);
  };

  it("moves a focused entry with the arrow keys, across the groups and back, and keeps the order after a reload", async () => {
    const server = fakeViewChoiceServer(RESEARCH);
    const { unmount } = arranged();
    await within(nav()).findByRole("link", { name: "Companies" });
    await press("Companies", "{ArrowDown}");
    expect(names(".rail-bottom")).toEqual(["Companies", "Profile", "Settings", msg("shell-theme-aria")]);
    expect(document.activeElement).toHaveAttribute("aria-label", "Companies");
    await press("Companies", "{ArrowUp}", "{ArrowUp}");
    expect(names(".rail-top")).toEqual(["Radar", "Top picks", "Pipeline", "Companies", "Insights", msg("shell-nav-features")]);
    expect(within(nav()).getByRole("status")).toHaveTextContent(msg("shell-arrange-moved", { name: "Companies", index: 4, count: 8 }));
    await press(msg("shell-theme-aria"), "{ArrowUp}", "{ArrowUp}", "{ArrowUp}");
    expect(names(".rail-top").slice(-2)[0]).toBe(msg("shell-theme-aria"));
    await vi.waitFor(() => expect(server.saved()["sidebar.order"]).toEqual({
      top: ["radar", "top-picks", "pipeline", "companies", "insights", "duplicates", "notifications", "theme"],
      foot: ["profile", "settings"],
    }));

    unmount();
    forgetViewChoices();
    rail();
    await vi.waitFor(() => expect(names(".rail-top")).toEqual([
      "Radar", "Top picks", "Pipeline", "Companies", "Insights", msg("shell-theme-aria"), msg("shell-nav-features"),
    ]));
    expect(names(".rail-bottom")).toEqual(["Profile", "Settings"]);
  });

  it("never moves Features, by keyboard or by the mode's marks", async () => {
    const server = fakeViewChoiceServer({});
    arranged();
    const features = within(nav()).getByRole("link", { name: msg("shell-nav-features") });
    expect(features).not.toHaveClass("can-move");
    expect(features).not.toHaveAttribute("data-handle");
    expect(within(nav()).getByRole("link", { name: "Radar" })).toHaveClass("can-move");
    await press(msg("shell-nav-features"), "{ArrowUp}", "{ArrowDown}");
    expect(names(".rail-top").slice(-1)[0]).toBe(msg("shell-nav-features"));
    expect(server.saved()["sidebar.order"]).toBeUndefined();
  });

  it("goes nowhere at the ends: the first entry up, the last entry down", async () => {
    const server = fakeViewChoiceServer({});
    arranged();
    await press("Radar", "{ArrowUp}");
    await press(msg("shell-theme-aria"), "{ArrowDown}");
    expect(names(".rail-top")[0]).toBe("Radar");
    expect(names(".rail-bottom").slice(-1)[0]).toBe(msg("shell-theme-aria"));
    expect(server.saved()["sidebar.order"]).toBeUndefined();
  });

  it("takes a press on an entry as taking hold of it, not as opening it or switching the theme", async () => {
    fakeViewChoiceServer(RESEARCH);
    const onToggleTheme = vi.fn();
    const user = userEvent.setup();
    arranged(false, onToggleTheme);
    await within(nav()).findByRole("link", { name: "Insights" });
    await user.click(within(nav()).getByRole("link", { name: "Insights" }));
    await user.click(within(nav()).getByRole("button", { name: msg("shell-theme-aria") }));
    expect(screen.getByTestId("where")).toHaveTextContent("/features");
    expect(onToggleTheme).not.toHaveBeenCalled();

    act(() => setArranging(false));
    await user.click(within(nav()).getByRole("link", { name: "Insights" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/statistics");
  });

  it("moves the Pipeline with its views", async () => {
    fakeViewChoiceServer({});
    arranged(true);
    await press("Pipeline", "{ArrowDown}", "{ArrowDown}", "{ArrowDown}");
    const foot = nav().querySelector(".rail-bottom")!;
    expect(within(foot as HTMLElement).getByRole("link", { name: "Pipeline" })).toBeInTheDocument();
    expect(within(foot as HTMLElement).getByRole("link", { name: "Board" })).toBeInTheDocument();
    expect(nav().querySelector(".rail-top .rail-well")).toBeNull();
  });

  it("takes a press on one of the Pipeline's views as taking hold of the Pipeline, not as opening the view", async () => {
    fakeViewChoiceServer({});
    const user = userEvent.setup();
    arranged(true);
    const board = () => within(nav()).getByRole("link", { name: "Board" });
    await user.click(board());
    expect(screen.getByTestId("where")).toHaveTextContent("/features");
    // The star is the group's one stop for the keyboard, where the arrows move it.
    expect(board()).toHaveAttribute("tabindex", "-1");
    expect(within(nav()).getByRole("link", { name: "Pipeline" })).not.toHaveAttribute("tabindex");

    act(() => setArranging(false));
    expect(board()).not.toHaveAttribute("tabindex");
    await user.click(board());
    expect(screen.getByTestId("where")).toHaveTextContent("/pipeline/board");
  });

  it("opens no tab for a press with a key held or the middle button, on a page that opens its own new tabs", async () => {
    fakeViewChoiceServer({});
    // A page signed in to an engine that authenticates (api/localAuthentication).
    vi.resetModules();
    const { localFetch, openNewTabsSignedIn } = await import("../api/localAuthentication");
    sessionStorage.setItem("roleband.local-session", JSON.stringify({
      key_id: "b4".repeat(16), secret: "a7".repeat(32), origin: window.location.origin,
    }));
    // Refused before it is sent, once the page has taken up its key.
    await expect(localFetch("https://example.test/")).rejects.toThrow("invalid-engine-request-target");
    const open = vi.spyOn(window, "open").mockReturnValue({ opener: window } as unknown as Window);
    onTestFinished(openNewTabsSignedIn());
    onTestFinished(() => { open.mockRestore(); sessionStorage.clear(); });

    arranged(true);
    for (const name of ["Radar", "Pipeline", "Board"]) {
      const entry = within(nav()).getByRole("link", { name });
      fireEvent.click(entry, { ctrlKey: true });
      // Cancelled, so the browser opens none either.
      expect(fireEvent(entry, new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1 }))).toBe(false);
    }
    expect(open).not.toHaveBeenCalled();

    act(() => setArranging(false));
    fireEvent.click(within(nav()).getByRole("link", { name: "Board" }), { ctrlKey: true });
    expect(open).toHaveBeenCalledOnce();
  });

  it("says a move that was not saved on the Features page, and keeps the move for this visit", async () => {
    fakeViewChoiceServer(RESEARCH);
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <MemoryRouter initialEntries={["/features"]}>
          <NavRail expanded={false} onToggleExpanded={vi.fn()} theme="dark" onToggleTheme={vi.fn()} />
          <FeaturesScreen />
        </MemoryRouter>
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: msg("features-arrange") }));
    await vi.waitFor(() => expect(viewChoicesRead()).toBe(true));
    expect(screen.queryByText(msg("features-save-failed"))).toBeNull();
    vi.spyOn(api, "saveViewChoice").mockRejectedValue(new Error("down"));
    await press("Insights", "{ArrowUp}");
    expect(await screen.findByText(msg("features-save-failed"))).toBeInTheDocument();
    expect(names(".rail-top").slice(0, 4)).toEqual(["Radar", "Top picks", "Insights", "Pipeline"]);
  });

  it("makes no move before the saved order is read, so the default order never replaces the person's", async () => {
    const mine = {
      top: ["companies", "radar", "top-picks", "pipeline", "insights", "duplicates", "notifications"],
      foot: ["profile", "settings", "theme"],
    };
    const server = fakeViewChoiceServer({ ...RESEARCH, "sidebar.order": mine });
    let answer!: () => void;
    const slow = new Promise<void>((resolve) => { answer = resolve; });
    server.read.mockImplementation(async () => {
      await slow;
      return { choices: server.saved() as never };
    });
    const notSaved = vi.fn();
    const stop = onArrangeSaveFailed(notSaved);
    try {
      arranged();
      // The side bar draws the default menu while the read is on its way.
      expect(names(".rail-top").slice(0, 3)).toEqual(["Radar", "Top picks", "Pipeline"]);
      await press("Pipeline", "{ArrowUp}");
      expect(notSaved).toHaveBeenCalledTimes(1);
      expect(server.save).not.toHaveBeenCalled();
      expect(names(".rail-top").slice(0, 3)).toEqual(["Radar", "Top picks", "Pipeline"]);

      answer();
      await vi.waitFor(() => expect(names(".rail-top")[0]).toBe("Companies"));
      await press("Insights", "{ArrowUp}");
      await vi.waitFor(() => expect(server.saved()["sidebar.order"]).toEqual({
        top: ["companies", "radar", "top-picks", "insights", "pipeline", "duplicates", "notifications"],
        foot: ["profile", "settings", "theme"],
      }));
      expect(notSaved).toHaveBeenCalledTimes(1);
    } finally {
      stop();
    }
  });

  it("shakes the entries once as the mode opens, then rests", async () => {
    fakeViewChoiceServer({});
    arranged();
    expect(nav()).toHaveClass("arranging", "cue-settle");
    await vi.waitFor(() => expect(nav()).not.toHaveClass("cue-settle"), { timeout: 2000 });
    expect(nav()).toHaveClass("arranging");
  });

  it("does not shake under reduced motion", () => {
    const original = window.matchMedia;
    window.matchMedia = ((query: string) => ({ ...original(query), matches: query === "(prefers-reduced-motion: reduce)" })) as typeof window.matchMedia;
    try {
      fakeViewChoiceServer({});
      arranged();
      expect(nav()).toHaveClass("arranging");
      expect(nav()).not.toHaveClass("cue-settle");
    } finally {
      window.matchMedia = original;
    }
  });
});
